"""Transactional, rebuildable snapshot and extraction cache for code retrieval."""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shlex
import sqlite3
import sys

from .extract import extract, module_name
from .repository import Revision

VERSION = f"3-py{sys.version_info.major}.{sys.version_info.minor}"
TOKENIZER = "porter unicode61"
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY, repo TEXT, root BLOB, sha TEXT,
 policy TEXT, excluded INTEGER DEFAULT 0, UNIQUE(repo,root,sha,policy));
CREATE TABLE IF NOT EXISTS blobs(key TEXT PRIMARY KEY, state TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS spans(id INTEGER PRIMARY KEY, key TEXT, kind TEXT, name TEXT,
 start INTEGER, end INTEGER, doc TEXT, body TEXT);
CREATE INDEX IF NOT EXISTS spans_key ON spans(key);
CREATE TABLE IF NOT EXISTS variants(id INTEGER PRIMARY KEY, path BLOB, key TEXT, oid TEXT,
 module TEXT, UNIQUE(path,key));
CREATE TABLE IF NOT EXISTS members(snapshot INTEGER, variant INTEGER, PRIMARY KEY(snapshot,variant));
CREATE VIRTUAL TABLE IF NOT EXISTS ranked USING fts5(path, name, doc, body, variant UNINDEXED, span UNINDEXED, tokenize='{TOKENIZER}');
"""


def db_path(config):
    override = os.environ.get("NEXA_CODE_INDEX_PATH")
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise ValueError("NEXA_CODE_INDEX_PATH must be an absolute path")
    elif config.code_index_path is not None:
        path = config.code_index_path.expanduser()
        if not path.is_absolute():
            raise ValueError("code_index_path must be an absolute path")
    else:
        path = config.db_path.parent / "nexa-code-index" / "v1.sqlite"
    if path.resolve() == config.db_path.resolve() or (
        path.exists() and config.db_path.exists() and path.samefile(config.db_path)
    ):
        raise ValueError("Code cache path conflicts with document store")
    return path


def identity(revision):
    c = revision.config
    policy = [
        VERSION,
        c.max_file_bytes,
        sorted(c.ignore_dirs),
        sorted(c.ignore_exts),
        sorted(c.ignore_names),
    ]
    return (
        revision.repo,
        os.fsencode(revision.root),
        revision.sha,
        hashlib.sha256(json.dumps(policy).encode()).hexdigest(),
    )


def missing(repo, sha):
    return ValueError(
        f"No index for this snapshot and policy. Run: {shlex.join(['nexa-code', 'index', repo, sha])}"
    )


def cache_variant(db, entry, key):
    path = os.fsencode(entry.path)
    cached = db.execute(
        "SELECT id FROM variants WHERE path=? AND key=?", (path, key)
    ).fetchone()
    if cached:
        return cached[0]
    module = module_name(entry.path) if entry.path.endswith((".py", ".pyi")) else ""
    # SQLite TEXT cannot encode surrogate escapes. BLOB retains the authoritative filename.
    module = module.encode("utf-8", "replace").decode()
    variant = db.execute(
        "INSERT INTO variants(path,key,oid,module) VALUES(?,?,?,?)",
        (path, key, entry.oid, module),
    ).lastrowid
    db.execute(
        """INSERT INTO ranked(path,name,doc,body,variant,span)
                  SELECT ?,name,doc,body,?,id FROM spans WHERE key=?""",
        (path.decode("utf-8", "replace"), variant, key),
    )
    return variant


def index_entries(db, rev, snapshot, entries):
    parsed = reused = binary = 0
    with rev.reader() as read:
        for entry in entries:
            language = "python" if entry.path.endswith((".py", ".pyi")) else "text"
            key = f"{VERSION}:{language}:{entry.oid}"
            row = db.execute("SELECT state FROM blobs WHERE key=?", (key,)).fetchone()
            if row:
                state = row[0]
                reused += 1
            else:
                spans, state, error = extract(read(entry), language)
                parsed += 1
                db.execute("INSERT INTO blobs VALUES(?,?,?)", (key, state, error))
                db.executemany(
                    "INSERT INTO spans(key,kind,name,start,end,doc,body) VALUES(?,?,?,?,?,?,?)",
                    ((key, s.kind, s.name, s.start, s.end, s.doc, s.body) for s in spans),
                )
            if state == "binary":
                binary += 1
                continue
            variant = cache_variant(db, entry, key)
            db.execute("INSERT INTO members VALUES(?,?)", (snapshot, variant))
    return parsed, reused, binary


def update_snapshot(db, rev, snapshot, base_sha, base):
    base_id, excluded = base
    paths = rev.changed_paths(base_sha)
    db.execute("CREATE TEMP TABLE changed_paths(path BLOB PRIMARY KEY) WITHOUT ROWID")
    db.executemany("INSERT INTO changed_paths VALUES(?)", ((os.fsencode(p),) for p in paths))
    copied = db.execute(
        """INSERT INTO members SELECT ?,m.variant FROM members m
           JOIN variants v ON v.id=m.variant
           WHERE m.snapshot=? AND NOT EXISTS (SELECT 1 FROM changed_paths c WHERE c.path=v.path)""",
        (snapshot, base_id),
    ).rowcount
    old_members = db.execute("SELECT count(*) FROM members WHERE snapshot=?", (base_id,)).fetchone()[0]
    # Bound argv for large changes. Exact matching avoids double-counting
    # descendants when a tracked file becomes a directory or vice versa.
    old_changed = new_excluded = parsed = reused = 0
    for offset in range(0, len(paths), 64):
        batch = paths[offset:offset + 64]
        old_changed += sum(1 for _ in rev.tree_entries(base_sha, *batch, exact=True))
        changed = list(rev.tree_entries(rev.sha, *batch, exact=True))
        new_excluded += sum(entry is None for _, entry in changed)
        if any(entry is not None for _, entry in changed):
            new_parsed, new_reused, binary = index_entries(
                db, rev, snapshot, (entry for _, entry in changed if entry is not None)
            )
            parsed += new_parsed
            reused += new_reused
            new_excluded += binary
    old_excluded = old_changed - (old_members - copied)
    return parsed, copied + reused, excluded - old_excluded + new_excluded, len(paths)


def build_index(config, repo, sha):
    rev = Revision(config, repo, sha)
    path = db_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        ident = identity(rev)
        row = db.execute(
            "SELECT id,excluded FROM snapshots WHERE (repo,root,sha,policy)=(?,?,?,?)",
            ident,
        ).fetchone()
        parsed = reused = changed = 0
        mode = "cached"
        base_sha = None
        if row:
            snapshot, excluded = row
            reused = db.execute(
                "SELECT count(*) FROM members WHERE snapshot=?", (snapshot,)
            ).fetchone()[0]
        else:
            snapshot = db.execute(
                "INSERT INTO snapshots(repo,root,sha,policy) VALUES(?,?,?,?)", ident
            ).lastrowid
            parent = rev.first_parent()
            base = db.execute(
                "SELECT id,excluded FROM snapshots WHERE (repo,root,sha,policy)=(?,?,?,?)",
                (ident[0], ident[1], parent, ident[3]),
            ).fetchone() if parent else None
            if base:
                mode, base_sha = "incremental", parent
                parsed, reused, excluded, changed = update_snapshot(db, rev, snapshot, parent, base)
            else:
                mode = "full"
                parsed, reused, binary = index_entries(db, rev, snapshot, rev.entries())
                excluded = rev.excluded + binary
            db.execute(
                "UPDATE snapshots SET excluded=? WHERE id=?", (excluded, snapshot)
            )
        files = db.execute(
            "SELECT count(*) FROM members WHERE snapshot=?", (snapshot,)
        ).fetchone()[0]
        failures = db.execute(
            """SELECT v.path,b.error FROM members m JOIN variants v ON v.id=m.variant
                                 JOIN blobs b ON b.key=v.key WHERE m.snapshot=? AND b.state='parse_error'
                                 ORDER BY v.path""",
            (snapshot,),
        )
        return {
            "repo": repo,
            "sha": rev.sha,
            "indexed_files": files,
            "update_mode": mode,
            "base_sha": base_sha,
            "changed_paths": changed if mode != "full" else None,
            "extracted_blobs": parsed,
            "reused_entries": reused,
            "excluded_entries": excluded,
            "parse_failures": [
                {"path": os.fsdecode(p), "error": e} for p, e in failures
            ],
        }
