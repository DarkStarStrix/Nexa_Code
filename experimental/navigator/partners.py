"""Find complementary definitions from inspected Python, without replacing earlier reads."""

import ast
import re
from collections import defaultdict
from pathlib import PurePosixPath

from nexa_code.retrieval import is_test_path

from .references import calls
from .related import imports
from .search import Location, QUESTION_FILLER, words
from .assertion_links import (
    _assertion_pair,
    _observations,
    _owner,
    _paired_files,
    _paths,
    _protected_update,
    _reverse_checks,
    _test_inputs,
)


def _window(loc, line, before=4, after=5):
    return max(loc.start, line - before), min(loc.end, line + after)


def _links(session, origin, src, terms):
    """Direct calls in either direction in the same file, plus imported functions."""
    catalog = session.catalog
    if not src.tree:
        return
    local = catalog.by_path.get(origin.path, ())
    owner, _, leaf = origin.name.rpartition(".")
    funcs = defaultdict(list)
    for node in local:
        funcs[node.name].append(node)
    if is_test_path(origin.path):
        for module, symbol in imports(src, origin):
            if symbol:
                for p in _paths(session, module):
                    for target in catalog.by_path.get(p, ()):
                        if target.name == symbol:
                            funcs[symbol].append(target)
    for call in calls(src, origin):
        f = call.func
        if isinstance(f, ast.Name):
            name = f.id
        elif (
            isinstance(f, ast.Attribute)
            and isinstance(f.value, ast.Name)
            and f.value.id == "self"
            and owner
        ):
            name = owner + "." + f.attr
        else:
            continue
        if len(funcs[name]) == 1:
            target = funcs[name][0]
            if (
                not is_test_path(target.path)
                and not target.name.split(".")[-1][:1].isupper()
                and words(target.name.split(".")[-1]) & terms
            ):
                yield target, None
    if is_test_path(origin.path):
        return
    whole = Location(origin.path, origin.blob, "", 1, len(src.lines))
    for call in calls(src, whole):
        f = call.func
        if isinstance(f, ast.Attribute) and f.attr == leaf:
            target = _owner(catalog, origin.path, call.lineno)
            if target and len(words(target.name.split(".")[-1]) & terms) >= 2:
                yield target, call.lineno


def _linked_window(session, loc, terms):
    lines = session._lines(loc)
    body = [
        line.decode("utf8", "replace")
        for line in lines[loc.start - 1 : min(loc.end, loc.start + 255)]
    ]
    # SQL transaction boundaries are expressed as statements in a string.
    if "transaction" in terms:
        for n, line in enumerate(body, loc.start):
            if re.search(r"\bBEGIN(?: IMMEDIATE| TRANSACTION)?\b", line):
                return _window(loc, n, 4, 3)
    # The ordinary tokenizer removes the last s from plurals such as patches.
    missing_roots = {w[:-1] for w in terms if w.endswith(("che", "she", "xe", "ze"))}
    for n, line in enumerate(body, loc.start):
        if missing_roots & words(line):
            return _window(loc, n, 5, 4)
    if not loc.name.rpartition(".")[0] or len(terms & words(" ".join(body))) < 4:
        return
    if len(body) < 4 or not any("return " in line and "(" in line for line in body):
        return
    if not (
        words(loc.name.split(".")[-1]) - {"build", "get", "set"} <= terms
    ) or not any("=" in line and "self." in line for line in body[1:]):
        return
    n = max(
        range(loc.start + 1, loc.start + len(body)),
        key=lambda n: len(words(body[n - loc.start]) & terms),
        default=loc.start,
    )
    return _window(loc, n, 2, 6)


def _writer(session, loc, n):
    src = session._read(loc)
    if not src.tree:
        return
    reads = {
        a.id
        for call in calls(src, loc)
        if call.lineno == n
        for arg in call.args
        for a in ast.walk(arg)
        if isinstance(a, ast.Name)
    }
    if not reads:
        return
    for node in ast.walk(src.tree):
        if (
            isinstance(node, ast.AugAssign)
            and loc.start <= node.lineno < n - 8
            and isinstance(node.target, ast.Name)
            and node.target.id in reads
        ):
            return node.lineno


def discover_partners(session, origins, rows, extra):
    """Search with the inspected source as a second query. All results are leads."""
    if len(origins) < 3 or origins[0][0] not in session.alternatives:
        return
    pool = session.alternatives[origins[0][0]]
    if any(session.alternatives.get(ref) is not pool for ref, _ in origins):
        return
    seen = {(loc.path, loc.start, loc.end) for _, loc in origins}
    seen.update((x["path"], *x["span"]) for x in extra["items"])
    impls = [
        row[3] for (_, loc), row in zip(origins, rows) if not is_test_path(loc.path)
    ]
    for i, ((ref, origin), row) in enumerate(zip(origins[:4], rows)):
        if not origin.path.endswith(".py") or not origin.name:
            continue
        terms = (
            session.terms.get(ref, set()) - QUESTION_FILLER - {"test", "which", "check"}
        )
        if len(terms) < 2:
            continue
        session.check_time()
        if i > 0 and not (words(origin.name) & terms or "import " in row[3]):
            continue
        src = session._read(origin)
        if not src.tree:
            continue
        if i == 0 and is_test_path(origin.path):
            for loc in _test_inputs(session, origin, src, row[3], terms):
                yield i, "test_input", None, "", loc, loc.start, loc.end
            if impls:
                for loc, n in _reverse_checks(session, origin, impls, terms):
                    key = (loc.path, loc.start, loc.end)
                    if key not in seen:
                        seen.add(key)
                        yield i, "expected_error", None, "", loc, *_window(loc, n, 1, 4)
                        break
            for loc, n in _observations(session, origin, src, row[3], terms):
                key = (loc.path, loc.start, loc.end)
                if key not in seen and not any(
                    x["path"] == loc.path and x["start"] <= n <= x["end"]
                    for x in extra["items"]
                ):
                    seen.add(key)
                    yield i, "observation", None, "", loc, *_window(loc, n, 6, 3)
                    writer = _writer(session, loc, n)
                    if writer:
                        yield (
                            i,
                            "field_update",
                            None,
                            "",
                            loc,
                            *_window(loc, writer, 4, 2),
                        )
        for loc, n in _links(session, origin, src, terms):
            key = (loc.path, loc.start, loc.end)
            if key in seen or (n is not None and i > 0):
                continue
            bounds = (
                _linked_window(session, loc, terms) if n is None else _window(loc, n)
            )
            if bounds:
                seen.add(key)
                yield i, "companion", None, "", loc, *bounds
    ref = origins[0][0]
    yield from _unread(
        session, origins, rows, extra, session.terms.get(ref, set()) - QUESTION_FILLER
    )
    yield from _alternatives(session, origins, rows, seen, pool)


def _alternatives(session, origins, rows, seen, pool):
    """Revisit deferred candidates when a file or an owner connects both sides."""
    terms = session.terms[origins[0][0]] - QUESTION_FILLER - {"test", "check", "trace"}
    if len(terms) < 3:
        return
    missing = terms - words(" ".join(row[3] for row in rows))

    def unseen(loc):
        return (loc.path, loc.start, loc.end) not in seen

    tests = [loc for loc in pool if is_test_path(loc.path)]
    selected = {loc for _, loc in origins}
    if is_test_path(origins[0][1].path):
        for peers, defs in _paired_files(session, tests):
            session.check_time()
            active = next((i for i, (_, x) in enumerate(origins) if x in peers), None)
            if active is not None and terms & {
                "concurrent",
                "concurrency",
                "thread",
                "race",
            }:
                update = _protected_update(session, defs, seen)
                if update:
                    target, n = update
                    yield (
                        active,
                        "critical_section",
                        None,
                        "",
                        target,
                        *_window(target, n, 1, 5),
                    )
                    return
            if active is None and len(peers) >= 2:
                pair = _assertion_pair(session, peers, defs, terms, missing, seen)
                if pair:
                    test, n, fn = pair
                    yield 0, "assertion", None, "", test, *_window(test, n, 9, 2)
                    yield (
                        0,
                        "implementation",
                        None,
                        "",
                        fn,
                        fn.start,
                        min(fn.start + 11, fn.end),
                    )
                    return
    for loc in pool:
        if is_test_path(loc.path) or not unseen(loc):
            continue
        owner, _, name = loc.name.rpartition(".")
        if not owner or not words(owner) & missing or loc.end - loc.start > 10:
            continue
        for other in pool:
            if (
                other == loc
                or loc.path != other.path
                or other.name.rpartition(".")[0] != owner
                or not unseen(other)
            ):
                continue
            if not loc.end < other.start <= loc.end + 3 or other.end - loc.start > 11:
                continue
            lines = session._lines(loc)
            body = b"\n".join(lines[loc.start - 1 : other.end]).decode(
                "utf8", "replace"
            )
            if (
                "self." + name + "(" in body
                and "raise " in body
                and len(words(body) & terms) >= 3
            ):
                span = Location(loc.path, loc.blob, owner, loc.start, other.end)
                yield 0, "method_pair", None, "", span, span.start, span.end
                return
    # A definition sharing its module's name may be diluted by length.
    pairs = [
        (0, loc)
        for loc in pool
        if loc.name == PurePosixPath(loc.path).stem and words(loc.name) <= terms
    ]
    for peers, defs in _paired_files(session, [x for x in tests if x in selected]):
        pairs.extend(
            (next(i for i, (_, x) in enumerate(origins) if x in peers), loc)
            for loc in defs
            if loc.name == PurePosixPath(loc.path).stem
        )
    for i, loc in pairs:
        if not unseen(loc) or not words(loc.name) & terms or is_test_path(loc.path):
            continue
        lines = session._lines(loc)
        for n in range(loc.start, min(loc.start + 80, loc.end + 1)):
            line = lines[n - 1]
            if (
                not line.strip().startswith(b"#")
                or len(words(line.decode("utf8", "replace")) & terms) < 2
            ):
                continue
            if (
                len(
                    terms
                    & words(
                        b" ".join(lines[n - 1 : min(n + 20, loc.end)]).decode(
                            "utf8", "replace"
                        )
                    )
                )
                < 4
            ):
                continue
            yield i, "module_entry", None, "", loc, n, min(n + 11, loc.end)
            if n + 12 <= loc.end:
                yield i, "module_entry", None, "", loc, n + 12, min(n + 20, loc.end)
            return


def _unread(session, origins, rows, extra, terms):
    """Look for an asserted outcome or a pair of known operations beyond a clipped read."""
    asserted = set()
    for (_, loc), row in zip(origins, rows):
        if is_test_path(loc.path):
            for line in row[3].splitlines():
                if "assert" in line and "==" in line:
                    asserted.update(
                        re.findall(r"""['"]([a-z]+_\w+)['"]""", line.split("==", 1)[-1])
                    )
    methods = {
        loc.name.rsplit(".", 1)[-1]
        for _, loc in origins
        if not is_test_path(loc.path)
        and "." in loc.name
        and words(loc.name.rsplit(".", 1)[-1]) & terms
    }
    for i, ((ref, loc), row) in enumerate(zip(origins[:4], rows)):
        if is_test_path(loc.path) or not loc.path.endswith(".py"):
            continue
        if (row[1], row[2]) == (loc.start, loc.end):
            continue
        session.check_time()
        covered = [(row[1], row[2])] + [
            (x["start"], x["end"]) for x in extra["items"] if x["path"] == loc.path
        ]

        def visible(n):
            return any(a <= n <= b for a, b in covered)

        lines = session._lines(loc)
        if asserted:
            for n in range(loc.start, min(loc.end + 1, loc.start + 400)):
                if visible(n):
                    continue
                text = lines[n - 1].decode("utf8", "replace")
                if "=" in text and any(
                    '"' + a + '"' in text or "'" + a + "'" in text for a in asserted
                ):
                    yield i, "asserted_value", None, "", loc, *_window(loc, n, 3, 2)
                    break
        for a, b in covered:
            if (
                loc.start <= b < loc.end
                and lines[b].lstrip().startswith(b"return ")
                and loc.end - b <= 8
                and b < loc.end - 2
            ):
                if not visible(b + 1) and lines[loc.end - 1].strip() == b")":
                    yield i, "return", None, "", loc, b + 1, loc.end
        if len(methods) >= 2 and loc.name.count(".") == 1:
            sites = [
                (n.func.attr, n.lineno)
                for n in calls(session._read(loc), loc)
                if isinstance(n.func, ast.Attribute)
                and n.func.attr in methods
                and not visible(n.lineno)
            ]
            for (name, a), (other, b) in zip(sites, sites[1:]):
                if name != other and 1 <= b - a <= 20:
                    for start in range(a, b + 1, 12):
                        yield (
                            i,
                            "operation_pair",
                            None,
                            "",
                            loc,
                            start,
                            min(start + 11, b + 1, loc.end),
                        )
                    break
        if (
            is_test_path(origins[0][1].path)
            and PurePosixPath(origins[0][1].path).stem
            == "test_" + PurePosixPath(loc.path).stem
        ):
            for n in range(row[2] + 1, min(row[2] + 65, loc.end + 1)):
                if (
                    not visible(n)
                    and lines[n - 1].lstrip().startswith(b"yield ")
                    and len(
                        terms
                        & words(
                            b" ".join(lines[max(loc.start - 1, n - 7) : n]).decode(
                                "utf8", "replace"
                            )
                        )
                    )
                    >= 3
                ):
                    yield i, "yield", None, "", loc, *_window(loc, n, 9, 0)
                    break
