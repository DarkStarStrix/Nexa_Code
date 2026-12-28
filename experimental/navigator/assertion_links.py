"""Narrow test and implementation candidates using inspected assertions and inputs."""

import ast
import re
from collections import defaultdict
from pathlib import PurePosixPath

from nexa_code.retrieval import is_test_path

from .references import calls
from .related import imports
from .search import Location, words


def _owner(catalog, path, line):
    return min(
        (
            node
            for node in catalog.by_path.get(path, ())
            if node.start <= line <= node.end
        ),
        key=lambda node: node.end - node.start,
        default=None,
    )


def _test_inputs(session, origin, src, text, terms):
    """A test's input table and imported flags can live outside definition spans."""
    if not src.tree:
        return
    for node in src.tree.body:
        if (
            not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            or node.lineno != origin.start
        ):
            continue
        for decorator in node.decorator_list:
            if (
                isinstance(decorator, ast.Call)
                and isinstance(decorator.func, ast.Attribute)
                and decorator.func.attr == "parametrize"
                and decorator.end_lineno < origin.start
                and decorator.end_lineno - decorator.lineno < 12
                and any(t.isdecimal() for t in terms)
            ):
                yield Location(
                    origin.path,
                    origin.blob,
                    origin.name,
                    decorator.lineno,
                    decorator.end_lineno,
                )
    asserted = set(re.findall(r"\bassert\s+([A-Z][A-Z0-9_]+)\b", text))
    if not asserted:
        return
    for module, name in imports(src, origin):
        if name not in asserted or not words(name) & terms:
            continue
        paths = _paths(session, module)
        if len(paths) != 1:
            continue
        path = paths[0]
        catalog = session.catalog
        seed = next(iter(catalog.by_path.get(path, ())), catalog.modules_only.get(path))
        if not seed:
            continue
        tree = session._read(seed).tree
        if tree:
            values = [
                stmt
                for stmt in tree.body
                if isinstance(stmt, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == name for t in stmt.targets)
            ]
            if len(values) == 1 and values[0].lineno == values[0].end_lineno:
                yield Location(
                    path, seed.blob, name, values[0].lineno, values[0].end_lineno
                )


def _paths(session, module):
    prefix = session.scope + "/" if session.scope else ""
    paths = [
        p
        for key in (module, "src." + module)
        for p in session.catalog.modules.get(key, ())
        if p.startswith(prefix) and not is_test_path(p)
    ]
    return paths if len(paths) == 1 else []


def _related_paths(session, origin, src):
    # Test modules often exercise a factory through a fixture or an alias.
    paths = dict.fromkeys(
        path for module, _ in imports(src, origin) for path in _paths(session, module)
    )
    stem = PurePosixPath(origin.path).stem.removeprefix("test_")
    prefix = session.scope + "/" if session.scope else ""
    paired = [
        p
        for p in session.catalog.implementation_files.get(stem, ())
        if p.startswith(prefix)
    ]
    if len(paired) == 1:
        paths[paired[0]] = None
    return list(paths)[:6]


def _observations(session, origin, src, text, terms):
    """Match a concrete field or an expected diagnostic against implementation source."""
    fields = set(
        re.findall(r"""['"]([a-z]\w*_\w+)['"]|\b([a-z]\w*_\w+)\s*=(?!=)""", text)
    )
    tokens = {
        a or b
        for a, b in fields
        if words(a or b) & terms
        and (len(words(a or b) & terms) >= 2 or len(a or b) >= 10)
    }
    messages = set(re.findall(r"""\bmatch\s*=\s*['"]([\w -]{4,})['"]""", text))
    if len(words(text) & terms) < 3:
        messages = {msg for msg in messages if words(msg) & terms}
    if not tokens and not messages:
        return
    matches = []
    paths = _related_paths(session, origin, src)
    session.q.locate(*paths)
    needles = tuple(v.encode() for v in tokens | messages)
    for path in paths:
        session.check_time()
        nodes = session.catalog.by_path.get(path)
        if not nodes:
            continue
        lines = session._lines(nodes[0])
        for n, raw in enumerate(lines, 1):
            if raw.lstrip().startswith(b"#") or not any(v in raw for v in needles):
                continue
            line = raw.decode("utf8", "replace")
            hits = len(words(line) & terms)
            diagnostic = any(
                msg in line for msg in messages
            ) and b"raise " in b" ".join(lines[max(0, n - 4) : n])
            if diagnostic:
                if not hits:
                    continue
            else:
                # Single-use labels without a second topic match are weak signals.
                if not tokens.intersection(re.findall(r"\w+", line)):
                    continue
                if hits < 2 and "yield " not in line:
                    continue
                if re.match(r"""^\s*['"]\w+['"]\s*:""", line) and not any(
                    len(words(token) & terms) >= 2 for token in tokens if token in line
                ):
                    continue
                if re.match(r"""^\s*\w+\s*=\s*['"]""", line):
                    continue
            loc = _owner(session.catalog, path, n)
            if loc and not loc.name.split(".")[-1][:1].isupper():
                matches.append((int(diagnostic), hits, loc, n))
    if matches:
        best = max(matches, key=lambda m: m[:2])
        _, _, target, n = best
        if len({m[2] for m in matches if m[:2] == best[:2]}) == 1:
            yield target, n


def _expected_error(text, terms):
    for match in re.finditer(r"""match\s*=\s*['"]([\w -]{5,})['"]""", text):
        if len(terms & words(match[1])) >= 2:
            yield match[1]


def _reverse_checks(session, origin, impls, terms):
    lines = session._lines(origin)
    for n, line in enumerate(lines, 1):
        if b"match" not in line:
            continue
        for msg in _expected_error(line.decode("utf8", "replace"), terms):
            if any(msg in text and "raise " in text for text in impls):
                target = _owner(session.catalog, origin.path, n)
                if target and target.name.split(".")[-1].startswith("test_"):
                    yield target, n


def _paired_files(session, tests):
    prefix = session.scope + "/" if session.scope else ""
    by_stem = defaultdict(list)
    for test in tests:
        stem = PurePosixPath(test.path).stem.removeprefix("test_")
        by_stem[stem].append(test)
    for stem, peers in by_stem.items():
        paths = [
            p
            for p in session.catalog.implementation_files.get(stem, ())
            if p.startswith(prefix)
        ]
        if len(paths) == 1:
            yield peers, session.catalog.by_path[paths[0]]


def _protected_update(session, defs, seen):
    tree = session._read(defs[0]).tree
    if not tree:
        return
    for node in ast.walk(tree):
        if not isinstance(node, ast.With) or not any(
            isinstance(stmt, ast.AugAssign) for stmt in node.body
        ):
            continue
        loc = _owner(session.catalog, defs[0].path, node.lineno)
        if loc and (loc.path, loc.start, loc.end) not in seen:
            return loc, node.lineno


def _assertion_pair(session, peers, defs, terms, missing, seen):
    """Require the test call and implementation to share an asserted attribute."""
    for loc in peers:
        if (
            loc.end - loc.start > 64
            or (loc.path, loc.start, loc.end) in seen
            or not words(loc.name.split(".")[-1]) & terms
        ):
            continue
        session.check_time()
        lines = session._lines(loc)
        for n in range(loc.start, loc.end + 1):
            line = lines[n - 1].decode("utf8", "replace")
            if "assert" not in line or line.lstrip().startswith("#"):
                continue
            attrs = missing.intersection(re.findall(r"\.(\w+)", line))
            if not attrs:
                continue
            names = {
                c.func.attr
                for c in calls(session._read(loc), loc)
                if isinstance(c.func, ast.Attribute)
            }
            choices = []
            for fn in defs:
                if fn.name.split(".")[-1] not in names or fn.end - fn.start > 32:
                    continue
                source = session._lines(fn)
                body = b"\n".join(source[fn.start - 1 : fn.end]).decode(
                    "utf8", "replace"
                )
                if attrs.intersection(re.findall(r"\.(\w+)", body)):
                    choices.append(fn)
            if len(choices) == 1:
                fn = choices[0]
                if (fn.path, fn.start, fn.end) not in seen:
                    return loc, n, fn
