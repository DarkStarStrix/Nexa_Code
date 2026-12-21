"""Index-backed reverse discovery. Call names nominate sites, Git confirms bindings."""

import ast
from collections import defaultdict
import os

from nexa_code.index import CALL_INVENTORY_TABLE, CALL_SITES_TABLE
from nexa_code.navigation import Stop, target_for_call
from nexa_code.pairing import dotted


class References:
    def __init__(self, db, snapshot, nodes):
        self.sources = defaultdict(list)
        self.aliases = defaultdict(set)
        self.incomplete = set()
        by_name = defaultdict(list)
        for node in nodes:
            by_name[node.path, node.name].append(node)
        members = """FROM members m JOIN variants v ON m.variant=v.id"""
        for (raw,) in db.execute(
            f"""SELECT v.path {members}
                JOIN blobs b ON b.key=v.key
                LEFT JOIN {CALL_INVENTORY_TABLE} c ON c.key=v.key
                WHERE m.snapshot=? AND CAST(v.path AS TEXT) GLOB '*.py'
                AND (c.key IS NULL OR b.state!='ok')""",
            (snapshot,),
        ):
            self.incomplete.add(os.fsdecode(raw))
        # Imported aliases need the original name for reverse discovery. A blob
        # may be shared, but every binding is evaluated at the actual path.
        for raw, body in db.execute(
            f"""SELECT v.path,s.body {members}
                JOIN spans s ON s.key=v.key AND s.kind='import'
                WHERE m.snapshot=? AND instr(s.body,' as ')>0""",
            (snapshot,),
        ):
            path = os.fsdecode(raw)
            try:
                tree = ast.parse(body.strip())
            except (SyntaxError, ValueError, RecursionError):
                self.incomplete.add(path)
                continue
            for statement in tree.body:
                if isinstance(statement, ast.ImportFrom):
                    for alias in statement.names:
                        if alias.asname:
                            self.aliases[alias.name].add((path, alias.asname))
        # The durable call table is keyed by target, not by blob. Force one
        # traversal followed by indexed path and snapshot membership checks.
        for raw, source, target in db.execute(
            f"""SELECT v.path,c.caller,c.target FROM {CALL_SITES_TABLE} c
                CROSS JOIN variants v ON v.key=c.key
                CROSS JOIN members m ON m.variant=v.id WHERE m.snapshot=?""",
            (snapshot,),
        ):
            path = os.fsdecode(raw)
            matches = by_name.get((path, source), ())
            if len(matches) != 1:
                self.incomplete.add(path)
            self.sources[target].extend(matches)

    def candidates(self, loc, scope):
        leaf = loc.name.rsplit(".", 1)[-1]
        prefix = scope + "/" if scope else ""
        callers = {n for n in self.sources.get(leaf, ()) if n.path.startswith(prefix)}
        names = defaultdict(set)
        for path, alias in self.aliases.get(leaf, ()):
            if path.startswith(prefix):
                names[path].add(alias)
                callers.update(n for n in self.sources.get(alias, ()) if n.path == path)
        for n in sorted(callers, key=lambda x: (x.path, x.start, x.end, x.name)):
            yield n, names[n.path] | {leaf}


def reverse(session, ref, loc):
    """Emit only calls that actually resolve to the requested definition."""
    if session.catalog is None:
        raise ValueError("Caller search requires a prepared catalog")
    refs = session.catalog.references
    if not loc.name:
        raise ValueError("Caller search requires a definition")
    for caller, names in refs.candidates(loc, session.scope):
        session.check_time()
        src = session._read(caller)
        if not src.tree:
            continue
        for node in calls(src, caller):
            if dotted(node.func).rsplit(".", 1)[-1] not in names:
                continue
            try:
                dest, fn = target_for_call(session.q, src, node, cite_bindings=False)
            except Stop:
                continue
            if str(dest.path) != loc.path or (fn.lineno, fn.end_lineno) != (
                loc.definition or (loc.start, loc.end)
            ):
                continue
            yield (
                dict(
                    origin=ref,
                    status="static",
                    relation="caller",
                    line=node.lineno,
                    call=ast.unparse(node.func)[:80],
                    name=caller.name,
                    path=caller.path,
                    span=[caller.start, caller.end],
                    ref=session._handle(caller),
                ),
                caller,
            )


def calls(src, loc):
    if not src.tree:
        return []
    # Parsed files are immutable and evicted with the bounded 0.5.7 source cache.
    # Index calls once instead of walking the entire tree for every preview.
    if not hasattr(src, "_navigation_calls"):
        src._navigation_calls = sorted(
            (n for n in ast.walk(src.tree) if isinstance(n, ast.Call)),
            key=lambda n: (n.lineno, n.col_offset, n.end_lineno, n.end_col_offset),
        )
    return [n for n in src._navigation_calls if loc.start <= n.lineno <= loc.end]
