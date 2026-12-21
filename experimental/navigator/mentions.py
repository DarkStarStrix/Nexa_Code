"""Find literal identifier uses in eligible committed spans, without inferring bindings."""

import os
import re

from nexa_code.retrieval import ranked_candidates, revision_snapshot

from .search import Location


def mentions(session, origin, loc, identifier):
    if not identifier:
        identifier = loc.name.rsplit(".", 1)[-1]
    if (
        not identifier.isidentifier()
        or len(identifier) > 256
        or not identifier.strip("_")
    ):
        raise ValueError("Select a source identifier")
    pattern = re.compile(r"(?<!\w)" + re.escape(identifier) + r"(?!\w)")
    src = session._read(loc)
    if not any(
        pattern.search(line.decode("utf8", "replace"))
        for line in src.lines[loc.start - 1 : loc.end]
    ):
        raise ValueError("Identifier is absent from the selected source")
    with revision_snapshot(session.rev, session.scope, 100, include_failures=False) as (
        db,
        params,
        _,
    ):
        rows = ranked_candidates(
            db, params, f'body : "{identifier}"', 100, include_body=False
        )
    # Prefer narrow spans for the same occurrence in an enclosing class and method.
    ordered = sorted(
        enumerate(rows),
        key=lambda item: (item[1][5] - item[1][4], item[1][0], item[1][4], item[0]),
    )
    seen = set()
    session.q.locate(*(os.fsdecode(row[0]) for row in rows))
    for _, (raw, oid, _, name, a, b, _) in ordered:
        session.check_time()
        path = os.fsdecode(raw)
        target = Location(path, oid, name, a, b)
        src = session._read(target)
        for i in range(a, b + 1):
            if (path, i) in seen or (path == loc.path and loc.start <= i <= loc.end):
                continue
            line = src.lines[i - 1].decode("utf8", "replace")
            if pattern.search(line):
                seen.add((path, i))
                yield (
                    dict(
                        origin=origin,
                        relation="mention",
                        status="lexical",
                        path=path,
                        name=name,
                        line=i,
                        preview=line[:144],
                        span=[a, b],
                        ref=session._handle(target),
                    ),
                    target,
                )
