"""Statement addresses and lexical relationships in one pinned projection."""

import ast
from contextlib import closing
import json
import sqlite3
import time
from typing import NamedTuple
import zlib

from nexa_code.extract import words
from nexa_code.pairing import dotted


class Statement(NamedTuple):
    start: int
    end: int
    kind: str
    parent: int
    calls: list[str]
    reads: list[str]
    writes: list[str]
    terms: list[str]


_DEFS = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def _parts(stmt):
    """Stop at suite boundaries. A branch cannot inherit a call from its body."""
    stack = [stmt]
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, ast.Lambda):
            continue
        for child in ast.iter_child_nodes(node):
            if not isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case)):
                stack.append(child)


def _fact(stmt, parent, lines):
    if isinstance(stmt, (ast.Import, ast.ImportFrom, ast.Pass)):
        return
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
        return
    calls, reads, writes = set(), set(), set()
    end = stmt.lineno
    for part in _parts(stmt):
        if part is not stmt:
            end = max(end, getattr(part, "end_lineno", None) or end)
        if isinstance(part, ast.Call):
            name = dotted(part.func)
            if name:
                calls.add(name.rsplit(".", 1)[-1])
        if isinstance(part, (ast.Name, ast.Attribute)):
            name = part.id if isinstance(part, ast.Name) else part.attr
            (writes if isinstance(part.ctx, ast.Store) else reads).add(name)
    if not hasattr(stmt, "body"):
        end = stmt.end_lineno
    if isinstance(stmt, ast.Assert) or any(
        c == "raises" or c.startswith("assert") for c in calls
    ):
        kind = "assert"
    elif isinstance(stmt, (ast.If, ast.While, ast.For, ast.AsyncFor)):
        kind = "guard"
    elif isinstance(stmt, ast.Raise):
        kind = "raise"
    elif isinstance(stmt, ast.Return):
        kind = "return"
    elif writes:
        kind = "bind"
    elif calls:
        kind = "call"
    else:
        return
    terms = set(words(" ".join(lines[stmt.lineno - 1 : end])[:4096]))
    return Statement(
        stmt.lineno,
        end,
        kind,
        parent,
        sorted(calls),
        sorted(reads),
        sorted(writes),
        sorted(terms),
    )


def extract(lines):
    """Group facts by lexical owner. Zero is the module scope."""
    tree = ast.parse("\n".join(lines))
    groups = {}
    stack = [(tree, 0, 0)]
    while stack:
        node, owner, parent = stack.pop()
        if isinstance(node, _DEFS):
            owner, parent = node.lineno, 0
        elif isinstance(node, ast.stmt):
            fact = _fact(node, parent, lines)
            if fact and (
                owner or (fact.writes and any(w.isupper() for w in fact.writes))
            ):
                groups.setdefault(owner, []).append(fact)
            if hasattr(node, "body"):
                parent = node.lineno
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case)):
                stack.append((child, owner, parent))
    return {k: sorted(v) for k, v in groups.items()}


def _usable(rows):
    """A damaged optional cache must not poison another revision."""
    try:
        for owner, payload in rows:
            if type(owner) is not int or owner < 0:
                return False
            group = json.loads(zlib.decompress(payload))
            if not isinstance(group, list) or not group:
                return False
            for row in group:
                fact = Statement(*row)
                if not (
                    0 < fact.start <= fact.end
                    and fact.parent >= 0
                    and isinstance(fact.kind, str)
                ):
                    return False
                if not all(
                    isinstance(xs, list) and all(isinstance(x, str) for x in xs)
                    for xs in fact[4:]
                ):
                    return False
    except (ValueError, TypeError, zlib.error, RecursionError):
        return False
    return True


def build_statements(db, snapshot, previous=None):
    """Only an identical Git blob can supply prior, path-independent AST facts."""
    db.execute("""CREATE TABLE statements(
        oid TEXT, owner INTEGER, facts BLOB NOT NULL,
        PRIMARY KEY(oid,owner)) WITHOUT ROWID""")
    blobs = db.execute(
        """SELECT DISTINCT v.oid,v.key FROM src.members m
        JOIN src.variants v ON v.id=m.variant JOIN src.blobs b ON b.key=v.key
        WHERE m.snapshot=? AND b.state='ok' AND CAST(v.path AS TEXT) GLOB '*.py'
        ORDER BY v.oid""",
        (snapshot,),
    )
    started = time.monotonic()
    reused = extracted = 0
    for oid, key in blobs:
        prior = None
        if previous is not None:
            try:
                prior = previous.execute(
                    "SELECT owner,facts FROM statements WHERE oid=?", (oid,)
                ).fetchall()
            except sqlite3.Error:
                previous = None
        if prior and _usable(prior):
            db.executemany(
                "INSERT INTO statements VALUES (?,?,?)",
                ((oid, owner, facts) for owner, facts in prior),
            )
            reused += 1
        else:
            extracted += 1
            _insert(db, key, oid)
        elapsed = time.monotonic() - started
        if elapsed > 0.05:
            time.sleep(2 * elapsed)
            started = time.monotonic()
    return dict(statement_blobs_reused=reused, statement_blobs_extracted=extracted)


def _insert(db, key, oid):
    lines = []
    for a, b, body in db.execute(
        """SELECT start,end,body FROM src.spans
            WHERE key=? AND kind='text' ORDER BY start""",
        (key,),
    ):
        if a != len(lines) + 1:
            raise ValueError("Missing indexed source range")
        lines.extend(body.split("\n"))
        if b != len(lines):
            raise ValueError("Invalid indexed source range")
    groups = extract(lines)
    db.executemany(
        "INSERT INTO statements VALUES (?,?,?)",
        (
            (
                oid,
                owner,
                zlib.compress(json.dumps(rows, separators=(",", ":")).encode(), 1),
            )
            for owner, rows in groups.items()
        ),
    )


def lookup(prepared, nodes):
    """Only decode facts for the bounded shortlist, including its module constants."""
    keys = {(n.blob, i) for n in nodes for i in (0, n.start)}
    result = {}
    with closing(sqlite3.connect(prepared.uri, uri=True)) as db:
        if db.execute("SELECT stamp FROM meta").fetchone() != (prepared.key,):
            raise ValueError("Projection changed. Start a fresh discovery.")
        for key in sorted(keys):
            row = db.execute(
                "SELECT facts FROM statements WHERE oid=? AND owner=?", key
            ).fetchone()
            if row:
                result[key] = [
                    Statement(*x) for x in json.loads(zlib.decompress(row[0]))
                ]
    return result
