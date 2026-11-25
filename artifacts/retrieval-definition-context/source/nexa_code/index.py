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
from .repository import Revision, blob_matches

VERSION = f"6-py{sys.version_info.major}.{sys.version_info.minor}"
TOKENIZER = "porter unicode61"
SOURCE_FACTS_TABLE = "source_definition_facts_v1"
CALL_SITES_TABLE = "source_call_sites_v2"
CALL_INVENTORY_TABLE = "source_call_inventory_v2"
STRUCTURE_FACTS_TABLE = "source_structure_facts_v1"
STRUCTURE_INVENTORY_TABLE = "source_structure_inventory_v1"
SOURCE_LINKS_TABLE = "source_links_v1"
LINK_INVENTORY_TABLE = "source_link_inventory_v1"
RANKED_CORPUS_TABLE = "ranked_corpus_count_v1"
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY, repo TEXT, root BLOB, sha TEXT,
 policy TEXT, excluded INTEGER DEFAULT 0, UNIQUE(repo,root,sha,policy));
CREATE TABLE IF NOT EXISTS blobs(key TEXT PRIMARY KEY, state TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS spans(id INTEGER PRIMARY KEY, key TEXT, kind TEXT, name TEXT,
 start INTEGER, end INTEGER, doc TEXT, body TEXT);
CREATE INDEX IF NOT EXISTS spans_key ON spans(key);
CREATE INDEX IF NOT EXISTS spans_title ON spans(key,kind,name,start,end);
CREATE TABLE IF NOT EXISTS statement_features(
 key TEXT, start INTEGER, end INTEGER, features TEXT NOT NULL,
 PRIMARY KEY(key,start,end)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS definition_tokens(
 key TEXT, name TEXT, tokens TEXT NOT NULL, PRIMARY KEY(key,name)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS {SOURCE_FACTS_TABLE}(
 key TEXT, name TEXT, facts TEXT NOT NULL, PRIMARY KEY(key,name)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS {CALL_SITES_TABLE}(
 target TEXT, key TEXT, caller TEXT, PRIMARY KEY(target,key,caller)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS {CALL_INVENTORY_TABLE}(key TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS {STRUCTURE_FACTS_TABLE}(
 kind TEXT, offset INTEGER, key TEXT, name TEXT, operand TEXT, shape TEXT,
 PRIMARY KEY(kind,offset,key,name)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS {STRUCTURE_INVENTORY_TABLE}(key TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS {SOURCE_LINKS_TABLE}(
 key TEXT, source TEXT, kind TEXT, binding TEXT, target TEXT,
 PRIMARY KEY(key,source,kind,binding,target)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS source_links_target_v1 ON {SOURCE_LINKS_TABLE}(binding,target,key,source);
CREATE TABLE IF NOT EXISTS {LINK_INVENTORY_TABLE}(key TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS variants(id INTEGER PRIMARY KEY, path BLOB, key TEXT, oid TEXT,
 module TEXT, UNIQUE(path,key));
CREATE INDEX IF NOT EXISTS variants_by_blob_v1 ON variants(key);
CREATE TABLE IF NOT EXISTS symbol_names(
 name TEXT, variant INTEGER, span INTEGER, PRIMARY KEY(name,variant,span)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS members(snapshot INTEGER, variant INTEGER, PRIMARY KEY(snapshot,variant));
CREATE TABLE IF NOT EXISTS {RANKED_CORPUS_TABLE}(
 singleton INTEGER PRIMARY KEY CHECK(singleton=1), last_rowid INTEGER, documents INTEGER NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS ranked USING fts5(path, name, doc, body, variant UNINDEXED, span UNINDEXED, tokenize='{TOKENIZER}');
"""



def publish_ranked_document_count(db):
    """Publish the exact count in the transaction that appends ranked rows."""
    last_rowid, = db.execute("SELECT max(id) FROM ranked_docsize").fetchone()
    recorded = db.execute(f"SELECT last_rowid FROM {RANKED_CORPUS_TABLE} WHERE singleton=1").fetchone()
    if recorded == (last_rowid,):
        return
    documents, = db.execute("SELECT count(*) FROM ranked_docsize").fetchone()
    db.execute(
        f"""INSERT INTO {RANKED_CORPUS_TABLE}(singleton,last_rowid,documents) VALUES(1,?,?)
            ON CONFLICT(singleton) DO UPDATE SET last_rowid=excluded.last_rowid,documents=excluded.documents""",
        (last_rowid, documents),
    )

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


class MissingIndex(ValueError):
    """The requested committed snapshot has no index for the current policy."""


def missing(repo, sha):
    return MissingIndex(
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
    definitions = db.execute(
        "SELECT id,name FROM spans WHERE key=? AND kind='definition'", (key,)
    )
    aliases = []
    for span, local in definitions:
        parts = local.split(".")
        names = {".".join(parts[i:]) for i in range(len(parts))}
        names.add((module + "." + local).strip("."))
        aliases.extend((name, variant, span) for name in sorted(names))
    db.executemany("INSERT INTO symbol_names VALUES(?,?,?)", aliases)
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
                statement_rows = {}
                term_rows = {} if language == "python" and entry.size > 64 * 1024 else None
                facts = {} if entry.path.endswith(".py") else None
                call_sites = set() if facts is not None else None
                structures = [] if facts is not None else None
                links = set() if facts is not None else None
                data = read(entry)
                if facts is not None and not blob_matches(entry, data):
                    raise ValueError("Invalid Git source blob")
                spans, state, error = extract(
                    data, language, statement_rows, term_rows, source_facts=facts, call_sites=call_sites,
                    structures=structures, links=links,
                )
                if call_sites is not None and state == "ok":
                    store_python_features(db, key, facts, call_sites)
                    store_structures(db, key, structures)
                    store_source_links(db, key, links)
                if term_rows is not None:
                    db.executemany(
                        "INSERT INTO definition_tokens VALUES(?,?,?)",
                        ((key, name, json.dumps(tokens)) for name, tokens in term_rows.items()),
                    )
                db.executemany(
                    "INSERT INTO statement_features VALUES(?,?,?,?)",
                    ((key, start, end, json.dumps(features))
                     for (start, end), features in statement_rows.items()),
                )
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


def store_source_facts(db, key, facts):
    db.executemany(
        f"INSERT INTO {SOURCE_FACTS_TABLE} VALUES(?,?,?)"
        " ON CONFLICT(key,name) DO UPDATE SET facts=excluded.facts",
        ((key, name, json.dumps(value, separators=(",", ":"))) for name, value in facts.items()),
    )


def store_python_features(db, key, facts, call_sites):
    store_source_facts(db, key, facts)
    db.executemany(
        f"INSERT INTO {CALL_SITES_TABLE} VALUES(?,?,?)",
        ((target, key, name) for name, target in sorted(call_sites)),
    )
    db.execute(f"INSERT INTO {CALL_INVENTORY_TABLE} VALUES(?)", (key,))


def store_structures(db, key, structures):
    db.executemany(
        f"INSERT INTO {STRUCTURE_FACTS_TABLE} VALUES(?,?,?,?,?,?)",
        ((kind, offset, key, name, operand, shape)
         for name, kind, operand, offset, shape in structures),
    )
    db.execute(f"INSERT INTO {STRUCTURE_INVENTORY_TABLE} VALUES(?)", (key,))


def store_source_links(db, key, links):
    db.executemany(f"INSERT INTO {SOURCE_LINKS_TABLE} VALUES(?,?,?,?,?)",
                   ((key, *link) for link in sorted(links)))
    db.execute(f"INSERT INTO {LINK_INVENTORY_TABLE} VALUES(?)", (key,))


def enrich_index(config, repo, sha, limit):
    """Backfill optional Python discovery data for an existing snapshot."""
    if type(limit) is not int or not 1 <= limit <= 64:
        raise ValueError("Enrichment limit must be between 1 and 64")
    rev = Revision(config, repo, sha)
    path = db_path(config).resolve()
    if not path.is_file():
        raise missing(repo, rev.sha)
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=30)) as db, db:
        has_snapshot_table = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='snapshots'"
        ).fetchone()
        if not has_snapshot_table:
            raise missing(repo, rev.sha)
        snapshot = db.execute(
            "SELECT id FROM snapshots WHERE (repo,root,sha,policy)=(?,?,?,?)", identity(rev),
        ).fetchone()
        if not snapshot:
            raise missing(repo, rev.sha)
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        eligible = f"""
            FROM members m JOIN variants v ON v.id=m.variant JOIN blobs b ON b.key=v.key
            LEFT JOIN {CALL_INVENTORY_TABLE} c ON c.key=v.key
            LEFT JOIN {STRUCTURE_INVENTORY_TABLE} shape ON shape.key=v.key
            LEFT JOIN {LINK_INVENTORY_TABLE} link ON link.key=v.key
            WHERE m.snapshot=? AND substr(v.path,-3)=x'2e7079' AND b.state='ok'
            AND (c.key IS NULL OR shape.key IS NULL OR link.key IS NULL)
        """
        rows = db.execute(
            "SELECT min(v.path),v.key,v.oid,c.key IS NULL,shape.key IS NULL,link.key IS NULL " + eligible +
            " GROUP BY v.key,v.oid ORDER BY min(v.path) LIMIT ?",
            (*snapshot, limit),
        ).fetchall()
        if rows:
            entries = dict(rev.tree_entries(rev.sha, *(os.fsdecode(r[0]) for r in rows), exact=True))
            with rev.reader() as read:
                for raw_path, key, oid, needs_calls, needs_shapes, needs_links in rows:
                    entry = entries.get(os.fsdecode(raw_path))
                    if entry is None or entry.oid != oid or key != f"{VERSION}:python:{oid}":
                        raise ValueError("Indexed Python blob disagrees with the eligible Git tree")
                    data = read(entry)
                    if not blob_matches(entry, data):
                        raise ValueError("Invalid Git source blob")
                    facts = {} if needs_calls else None
                    calls = set() if needs_calls else None
                    structures = [] if needs_shapes else None
                    links = set() if needs_links else None
                    _, state, _ = extract(data, "python", source_facts=facts,
                                          call_sites=calls, structures=structures, links=links)
                    if state != "ok":
                        raise ValueError("Could not extract discovery data from a verified Python blob")
                    if needs_calls:
                        store_python_features(db, key, facts, calls)
                    if needs_shapes:
                        store_structures(db, key, structures)
                    if needs_links:
                        store_source_links(db, key, links)
        remaining, = db.execute("SELECT count(DISTINCT v.key) " + eligible, snapshot).fetchone()
        return dict(repo=repo, sha=rev.sha, enriched_blobs=len(rows), remaining_blobs=remaining)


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
        publish_ranked_document_count(db)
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
