"""Browse alternate definitions and module statements in committed Python source."""

import ast
from itertools import zip_longest

from .search import Location, words
from .references import calls

DEFS = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
IMPORTS = (ast.Import, ast.ImportFrom)


def trailing_end(lines, end):
    last = len(lines) - int(not lines[-1])
    right = end
    while right < min(end + 2, last) and not lines[right].strip():
        right += 1
    return right


def sections(src):
    """Include decorators and module setup that definition-only indexes omit."""
    if not src.tree:
        return
    body = src.tree.body
    i = 0
    while i < len(body):
        node = body[i]
        i += 1
        start, end = node.lineno, node.end_lineno
        if isinstance(node, DEFS):
            start = min((d.lineno for d in node.decorator_list), default=start)
            name = node.name
        else:
            importing = isinstance(node, IMPORTS)
            name = "<imports>" if importing else "<module>"
            # Bundle adjacent declarations only. Never group unrelated functions.
            while i < len(body):
                other = body[i]
                if isinstance(other, DEFS) or other.end_lineno - start >= 48:
                    break
                if isinstance(other, IMPORTS) != importing:
                    name = "<module setup>"
                end = other.end_lineno
                i += 1
        # Include the separators in an inspectable source range. Never cross
        # another statement, and keep the declaration coordinate for navigation.
        left = start
        while left > max(1, start - 2) and (
            src.lines[left - 2].strip().startswith(b"#")
            or not src.lines[left - 2].strip()
        ):
            left -= 1
        yield node, name, left, trailing_end(src.lines, end)


def local_helpers(src, origins):
    """Use bare calls for ordering only. Static proof still requires the resolver."""
    if not src.tree:
        return {}
    functions = {
        n.name: n
        for n in src.tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    frontier = origins
    distance = {}
    for depth in (1, 2):
        names = {
            call.func.id
            for node in frontier
            for call in calls(src, node)
            if isinstance(call.func, ast.Name)
        }
        frontier = []
        for name in names:
            if name in functions and name not in distance:
                distance[name] = depth
                n = functions[name]
                frontier.append(
                    Location(str(src.path), src.entry.oid, name, n.lineno, n.end_lineno)
                )
    return distance


def choices(session, path, origins):
    src = session._read(origins[0])
    selected = {(x.start, x.end) for x in origins}
    anchors = [x.start for x in origins]
    terms = set().union(
        *(session.terms.get(session._handle(x), set()) for x in origins)
    )
    candidates = []
    top = set()

    distance = local_helpers(src, origins)
    children = {}
    for loc in session.catalog.by_path.get(path, ()):
        owner, _, leaf = loc.name.partition(".")
        if leaf:
            children.setdefault(owner, set()).update(words(leaf))

    def add(loc, tier):
        lexical = len(terms & (words(loc.name) | children.get(loc.name, set())))
        nearby = min(abs(loc.start - n) for n in anchors)
        hops = distance.get(loc.name, 3)
        if tier == 2 and hops < 3 and lexical:
            tier = 1
        candidates.append(
            (
                (
                    tier,
                    hops,
                    -lexical,
                    loc.start if hops < 3 else nearby,
                    loc.start,
                    loc.end,
                ),
                loc,
            )
        )

    # Adjacent selected declarations can be read together as one contiguous
    # excerpt. Never bridge intervening code or combine large implementations.
    block = []

    def flush():
        if len(block) > 1:
            add(
                Location(
                    path,
                    src.entry.oid,
                    " + ".join(n.name for n in block),
                    block[0].lineno,
                    trailing_end(src.lines, block[-1].end_lineno),
                ),
                1,
            )
        block.clear()

    for node, name, start, end in sections(src):
        key = node.lineno, node.end_lineno
        top.add(key)
        if block and (
            key not in selected
            or node.end_lineno - block[0].lineno >= 64
            or node.lineno - block[-1].end_lineno > 3
            or any(
                line.strip()
                for line in src.lines[block[-1].end_lineno : node.lineno - 1]
            )
        ):
            flush()
        if isinstance(node, DEFS):
            if key in selected and not node.decorator_list:
                block.append(node)
                continue
            add(
                Location(path, src.entry.oid, name, start, end, key),
                0 if key in selected else 2,
            )
        else:
            add(Location(path, src.entry.oid, name, start, end), 1)
    flush()
    skip = selected | top
    for loc in session.catalog.by_path.get(path, ()):
        if (loc.start, loc.end) not in skip:
            add(loc, 3)
    return [loc for _, loc in sorted(candidates, key=lambda x: x[0])]


def outline(session, refs):
    if session.catalog is None:
        raise ValueError("Outline requires a prepared catalog")
    groups = {}
    sources = {}
    for ref in refs:
        loc = session._dereference(ref)
        sources.setdefault(loc.path, ref)
        groups.setdefault(loc.path, []).append(loc)
    known = set(refs)
    queues = [choices(session, path, origins) for path, origins in groups.items()]
    for row in zip_longest(*queues):
        for target in row:
            if target is None:
                continue
            ref = session._handle(target)
            if ref in known:
                continue
            session._read(target)
            known.add(ref)
            yield (
                dict(
                    ref=ref,
                    origin=sources[target.path],
                    path=target.path,
                    name=target.name,
                    span=[target.start, target.end],
                ),
                target,
            )
