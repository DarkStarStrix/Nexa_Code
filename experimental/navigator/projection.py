"""Publish the lexical catalog separately from serving. No executable cache format."""

from collections import OrderedDict
from contextlib import ExitStack, closing
from hashlib import sha256
import json
import os
import sqlite3
import stat
import tempfile
from pathlib import Path

from experimental.local_storage import check_path, local_db
from nexa_code.index import CALL_INVENTORY_TABLE, db_path, identity
from nexa_code.retrieval import open_revision_index
from .corpus import build
from .statement_index import build_statements

VERSION = 4
# Only projections published by the managed lifecycle below may be retired.
MANAGED_CACHE_ID = 0x4E58434E


def path_for(rev):
    return path_for_pin(rev.config, identity(rev))


def path_for_pin(config, pin):
    base = db_path(config)
    root = os.environ.get("NEXA_CODE_NAVIGATION_ROOT")
    if root:
        if not Path(root).is_absolute():
            raise ValueError("Navigation root must be absolute")
        storage = check_path(Path(root), output=True)
        if storage != Path(root):
            raise ValueError("Redirected navigation root")
        base = storage / base.name
    key = sha256(repr(pin).encode()).hexdigest()
    return base.with_name(f"{base.name}.navigator-v{VERSION}-{key}.sqlite")


def source_device(path, info, *, register=False):
    """Keep the v4 device component stable for this file across macOS remounts.

    Only the managed writer registers the original device under its maintenance
    lock. The inode and creation time must still agree. Never infer identity
    from a matching filename, mtime or device number alone.
    """
    birth = getattr(info, "st_birthtime", None)
    if birth is None:
        return info.st_dev
    record = path.with_suffix(path.suffix + ".origin")
    try:
        if check_path(record, output=register) != record:
            raise OSError("Redirected database origin")
        fd = os.open(record, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        if register:
            with tempfile.TemporaryDirectory(dir=record.parent) as tmp:
                staged = Path(tmp) / "origin"
                staged.write_text(json.dumps([info.st_dev, info.st_ino, birth]))
                staged.chmod(0o600)
                os.replace(staged, record)
        return info.st_dev
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(fd)
        if (
            not stat.S_ISREG(meta.st_mode)
            or meta.st_size > 128
            or meta.st_uid != os.getuid()
            or meta.st_mode & 0o077
        ):
            raise ValueError("Invalid managed database origin")
        data = json.loads(stream.read(129))
    if (
        not isinstance(data, list)
        or len(data) != 3
        or type(data[0]) is not int
        or type(data[1]) is not int
        or type(data[2]) not in (int, float)
    ):
        raise ValueError("Invalid managed database origin")
    if data[1:] != [info.st_ino, birth]:
        # A replaced database belongs to a different generation, even on inode reuse.
        return ("replacement", birth)
    return data[0]


def stamp(rev, db, snapshot):
    return _stamp(db_path(rev.config), identity(rev), db, snapshot)


def _stamp(source, pin, db, snapshot):
    # Variants, spans and memberships are immutable after publication. Backfill
    # can still populate definition facts for an existing blob with no call inventory.
    base = source.stat()
    digest = sha256(
        repr(
            (VERSION, pin, source_device(source, base), base.st_ino, snapshot)
        ).encode()
    )
    for row in db.execute(
        f"""SELECT m.variant,v.key,v.path,c.key IS NOT NULL
        FROM members m JOIN variants v ON v.id=m.variant
        LEFT JOIN {CALL_INVENTORY_TABLE} c ON c.key=v.key
        WHERE m.snapshot=? ORDER BY m.variant""",
        (snapshot,),
    ):
        digest.update(repr(row).encode())
    return digest.hexdigest()


def prepared_for(rev, db, snapshot):
    path = local_db(path_for(rev))
    if not path.is_file():
        return None
    prepared = Prepared(path, stamp(rev, db, snapshot))
    with closing(sqlite3.connect(prepared.uri, uri=True)) as cache:
        if cache.execute("SELECT stamp FROM meta").fetchone() == (prepared.key,):
            return prepared
    return None


def _previous(rev, db, snapshot, handles):
    """Find one validated donor. The global ranking corpus is never shared."""
    repo, root, _, policy = identity(rev)
    for sid, sha in db.execute(
        """SELECT id,sha FROM src.snapshots
        WHERE repo=? AND root=? AND policy=? AND id<>? ORDER BY id DESC LIMIT 4""",
        (repo, root, policy, snapshot),
    ):
        pin = (repo, root, sha, policy)
        try:
            path = local_db(path_for_pin(rev.config, pin))
            if not path.is_file():
                continue
            key = _stamp(db_path(rev.config), pin, db, sid)
            old = handles.enter_context(
                closing(
                    sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
                )
            )
            if old.execute("SELECT stamp FROM meta").fetchone() != (key,):
                continue
            old.execute("SELECT oid,owner,facts FROM statements LIMIT 0")
            return old
        except (OSError, sqlite3.Error, ValueError):
            # An optional donor must never make a clean build depend on it.
            continue
    return None


def publish(catalog):
    """Publish after indexing or on explicit preparation. Readers see an entire generation."""
    catalog.validate(catalog._rev)
    if catalog.prepared:
        raise ValueError("Publication requires complete postings")
    path = path_for(catalog._rev)
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        temp = Path(directory) / "index"
        with closing(sqlite3.connect(temp, uri=True)) as db, db:
            rev = catalog._rev
            db.execute(
                "ATTACH DATABASE ? AS src", (db_path(rev.config).as_uri() + "?mode=ro",)
            )
            db.execute(f"PRAGMA main.application_id={MANAGED_CACHE_ID}")
            db.execute("BEGIN")
            (snapshot,) = db.execute(
                "SELECT id FROM src.snapshots WHERE (repo,root,sha,policy)=(?,?,?,?)",
                catalog.key,
            ).fetchone()
            key = stamp(rev, db, snapshot)
            catalog.validate(rev)
            build(db, snapshot, background=True)
            with ExitStack() as handles:
                previous = _previous(rev, db, snapshot, handles)
                catalog.statement_counts = build_statements(db, snapshot, previous)
            db.execute("CREATE TABLE meta (stamp TEXT, nodes BLOB)")
            db.execute(
                "CREATE TABLE terms (term TEXT PRIMARY KEY, hits BLOB) WITHOUT ROWID"
            )
            groups = [
                [path, nodes[0].blob, [[n.name, n.start, n.end] for n in nodes]]
                for path, nodes in catalog.by_path.items()
            ]
            db.execute(
                "INSERT INTO meta VALUES (?,?)",
                (
                    key,
                    encode(
                        [
                            groups,
                            [
                                [n.path, n.blob, n.start, n.end]
                                for n in catalog.modules_only.values()
                            ],
                        ]
                    ),
                ),
            )
            db.executemany(
                "INSERT INTO terms VALUES (?,?)",
                ((k, encode(v)) for k, v in sorted(catalog.postings.items())),
            )
        # A worker may have indexed a different worktree during the build.
        # Only changes to this pin make the outgoing projection stale.
        if not catalog.current(rev):
            with open_revision_index(rev, ranking=False) as (source, current):
                if key != stamp(rev, source, current):
                    raise ValueError("Snapshot changed during preparation")
        temp.chmod(0o600)
        os.replace(temp, path)
    return path


def encode(rows):
    return json.dumps(rows, separators=(",", ":")).encode()


class Prepared:
    """Read only postings needed by this request, bound to the exact source generation."""

    MAX_HITS = 65536
    MAX_TERMS = 256

    def __init__(self, path, key):
        self.uri = path.as_uri() + "?mode=ro&immutable=1"
        self.key = key
        self._postings = OrderedDict()
        self._hits = 0

    def terms(self, keys):
        # Repeatedly decoding common terms creates thousands of tracked
        # objects per query. Keep only this validated projection's hot rows.
        result = {}
        with closing(sqlite3.connect(self.uri, uri=True)) as db:
            if db.execute("SELECT stamp FROM meta").fetchone() != (self.key,):
                raise ValueError("Projection changed. Start a fresh discovery.")
            for term in sorted(keys):
                if term in self._postings:
                    self._postings.move_to_end(term)
                    result[term] = self._postings[term]
                    continue
                row = db.execute(
                    "SELECT hits FROM terms WHERE term=?", (term,)
                ).fetchone()
                if row is None:
                    continue
                hits = json.loads(row[0])
                result[term] = hits
                if len(hits) > self.MAX_HITS:
                    continue
                self._postings[term] = hits
                self._hits += len(hits)
                while (
                    self._hits > self.MAX_HITS or len(self._postings) > self.MAX_TERMS
                ):
                    self._hits -= len(self._postings.popitem(last=False)[1])
        return result


def restore(catalog):
    with open_revision_index(catalog._rev, ranking=False) as (source, snapshot):
        prepared = prepared_for(catalog._rev, source, snapshot)
    if prepared is None:
        return None
    with closing(sqlite3.connect(prepared.uri, uri=True)) as db:
        row = db.execute(
            "SELECT nodes FROM meta WHERE stamp=?", (prepared.key,)
        ).fetchone()
        if row is None:
            return None
        groups, modules = json.loads(row[0])
    for args in modules:
        catalog.add_module(*args)
    for path, oid, nodes in groups:
        for name, start, end in nodes:
            catalog.add(path, oid, name, start, end)
    return prepared
