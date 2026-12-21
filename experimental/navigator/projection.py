"""Publish the lexical catalog separately from serving. No executable cache format."""

from contextlib import closing
from hashlib import sha256
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from nexa_code.index import db_path, identity

VERSION = 2


def path_for(rev):
    base = db_path(rev.config)
    key = sha256(repr(identity(rev)).encode()).hexdigest()
    return base.with_name(f"{base.name}.navigator-{key}.sqlite")


def stamp(catalog):
    return repr((VERSION, catalog.key, catalog.generation))


def publish(catalog):
    """Only the explicit preparation command writes. Readers see an entire generation."""
    path = path_for(catalog._rev)
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        temp = Path(directory) / "index"
        with closing(sqlite3.connect(temp)) as db, db:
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
                    stamp(catalog),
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
        catalog.validate(catalog._rev)
        temp.chmod(0o600)
        os.replace(temp, path)
    return path


def encode(rows):
    return json.dumps(rows, separators=(",", ":")).encode()


class Prepared:
    """Read only postings needed by this request, bound to the exact source generation."""

    def __init__(self, path, key):
        self.uri = path.as_uri() + "?mode=ro&immutable=1"
        self.key = key

    def terms(self, keys):
        with closing(sqlite3.connect(self.uri, uri=True)) as db:
            if db.execute("SELECT stamp FROM meta").fetchone() != (self.key,):
                raise ValueError("Projection changed. Start a fresh discovery.")
            return {
                term: json.loads(data)
                for term in keys
                for (data,) in db.execute(
                    "SELECT hits FROM terms WHERE term=?", (term,)
                )
            }


def restore(catalog):
    path = path_for(catalog._rev)
    if not path.is_file():
        return None
    prepared = Prepared(path, stamp(catalog))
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
