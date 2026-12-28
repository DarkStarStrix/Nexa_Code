"""Find additional files from imported names, ranked definitions and full-text hits."""

import ast
from collections import defaultdict
from itertools import zip_longest
import os
import re

from nexa_code.retrieval import ranked_candidates, revision_snapshot, selective_match
from .search import Location, words


def imports(src, loc, *, used_only=True):
    """Source spelling nominates a module. It is never a resolved call claim."""
    if not src.tree:
        return
    used = (
        set(
            re.findall(
                r"\b[A-Za-z_]\w*\b",
                b"\n".join(src.lines[loc.start - 1 : loc.end]).decode(
                    "utf8", "replace"
                ),
            )
        )
        if used_only
        else set()
    )
    for node in ast.walk(src.tree) if used_only else src.tree.body:
        if not isinstance(node, (ast.ImportFrom, ast.Import)):
            continue
        if not loc.start <= node.lineno <= loc.end and node not in src.tree.body:
            continue
        if isinstance(node, ast.ImportFrom):
            parent = src.path.parent.parts
            if node.level > len(parent):
                continue
            base = list(parent[: len(parent) - node.level + 1]) if node.level else []
            if node.module:
                base.append(node.module)
            module = ".".join(base)
            for alias in node.names:
                if not used_only or (alias.asname or alias.name) in used:
                    yield module, alias.name
                    yield ".".join(filter(None, (module, alias.name))), ""
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if (alias.asname or alias.name.split(".")[0]) in used:
                    yield alias.name, ""


def cross_file(session, refs):
    if not session.catalog:
        raise ValueError("Related search requires a catalog")
    catalog = session.catalog
    origins = [session._dereference(ref) for ref in refs]
    terms = set().union(*(session.terms.get(r, set()) for r in refs))
    if not terms:
        terms = set().union(*(words(x.name) for x in origins))
    terms = terms - set(
        "if that then this with for after before be by do has will an".split()
    )
    prefix = session.scope + "/" if session.scope else ""
    seen = {x.path for x in origins}
    nominated = defaultdict(set)
    for loc in origins:
        for module, symbol in imports(session._read(loc), loc):
            for path in catalog.modules.get(module, ()):
                if path.startswith(prefix) and path not in seen:
                    nominated[path].add(symbol)
    ranked = catalog.match(session.rev, session.scope, terms, 256)
    leaders = {}
    positions = {}
    for i, node in enumerate(ranked):
        leaders.setdefault(node.path, node)
        positions.setdefault(node, i)
    linked = []
    for path, names in nominated.items():

        def priority(node):
            return (
                node.name not in names,
                positions.get(node, len(ranked)),
                node.start,
            )

        options = catalog.by_path.get(path)
        if options:
            target = min(options, key=priority)
            linked.append((priority(target), path, target))
        elif path in catalog.modules_only:
            target = catalog.modules_only[path]
            linked.append(((False, len(ranked), target.start), path, target))
    lexical = []
    if terms:
        query_terms = sorted(terms)[:32]
        with revision_snapshot(
            session.rev, session.scope, 64, include_failures=False
        ) as (db, params, _):
            match = selective_match(
                db, query_terms, " OR ".join(f'"{w}"' for w in query_terms)
            )
            for raw, oid, kind, name, a, b, _ in ranked_candidates(
                db, params, match, 64, include_body=False
            ):
                path = os.fsdecode(raw)
                if path in seen:
                    continue
                owner = min(
                    (x for x in catalog.by_path.get(path, ()) if x.start <= a <= x.end),
                    key=lambda x: x.end - x.start,
                    default=None,
                )
                lexical.append(owner or Location(path, oid, name, a, b))

    # Each channel gets space. Multiple definitions in one file cannot crowd out alternatives.
    def distinct(nodes):
        for node in nodes:
            if node.path not in seen:
                seen.add(node.path)
                yield node

    streams = [
        distinct(x[2] for x in sorted(linked)),
        distinct(leaders.values()),
        distinct(lexical),
    ]
    targets = []
    for group in zip_longest(*streams):
        for reason, node in zip(("import", "definition", "text"), group):
            if node:
                targets.append((reason, node))
        if len(targets) >= 32:
            break
    session.q.locate(*(loc.path for _, loc in targets[:32]))
    for reason, loc in targets[:32]:
        entry = session.q.entries.get(loc.path)
        if not entry or entry.oid != loc.blob:
            raise ValueError("Candidate does not match the pinned tree")
        yield (
            dict(
                ref=session._handle(loc),
                path=loc.path,
                name=loc.name,
                span=[loc.start, loc.end],
                match=reason,
            ),
            loc,
        )
