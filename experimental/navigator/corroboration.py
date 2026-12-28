"""Find missing source windows corroborated by the current inspection."""

import ast
from collections import defaultdict
from enum import IntEnum
import re

from nexa_code.retrieval import is_test_path

from .references import calls as source_calls
from .search import Location, words

_CALL = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
_LITERAL = re.compile(r"""['"]([\w.-]{5,80})['"]|(?<!\w)(-\d{4,})\b""")
_CHECK = re.compile(r"\b(?:assert\b|assert[A-Z]|pytest\.raises\b)")


class Signal(IntEnum):
    """Prefer explicit source links over independent lexical matches."""

    GUARD = 1
    CALLER = 2
    LOCAL_HELPER = 3
    ASSERTION = 4
    MULTIPLE_CALLS = 5
    TEST_CALL = 6
    VALUE = 7
    CONTINUATION = 8


def _literals(text):
    return {a or b for a, b in _LITERAL.findall(text) if b or "_" in a}


def _signals(origins, rows, extra):
    """Index observed calls and literals by their original input, not file rank."""
    calls = defaultdict(dict)
    literals = {True: {}, False: {}}
    definitions = {}
    seen = defaultdict(set)
    reads = []
    for i, a, b, text, _ in rows:
        loc = origins[i][1]
        reads.append((i, loc.path, loc.name, a, b, text))
    reads.extend(
        (x["input"], x["path"], x["name"], x["start"], x["end"], x["text"])
        for x in extra["items"]
    )
    for i, path, name, a, b, text in reads:
        seen[path].update(range(a, b + 1))
        test = is_test_path(path)
        if not test:
            definitions.setdefault(name.split(".")[-1], i)
        for value in _literals(text):
            literals[test].setdefault(value, i)
        for line in text.splitlines():
            if line.lstrip().startswith(("def ", "async def ", "class ", "#")):
                continue
            for called in _CALL.findall(line):
                calls[called][i] = path
    return calls, literals, definitions, dict(seen)


def _probe(loc, lines, variants, module, signals):
    calls, literals, definitions, seen = signals
    test = is_test_path(loc.path)
    owner, _, leaf = loc.name.rpartition(".")
    name = owner if leaf == "__init__" else leaf
    linked = calls.get(name, {})
    covered = seen.get(loc.path, ())
    topic = words(name) & variants
    # Rank evidence by what connects it to the read, independent of candidate rank.
    anchors = []
    invoked = {}
    checks = []
    failure = False
    effect = False
    outcomes = []
    hits = []
    for n in range(loc.start, min(loc.start + 256, loc.end + 1)):
        if n in covered:
            continue
        line = lines[n - 1][:512].decode("utf8", "replace").strip()
        if not line or line.startswith("#"):
            continue
        if n == loc.start and line.startswith("class "):
            return
        if test and line.startswith(("with pytest.raises", "with self.assertRaises")):
            failure = True
        if (
            line.startswith(("return ", "raise "))
            or line.startswith(name + "(")
            or re.search(r"\.\w+\[.*\]\.\w+\(", line)
        ):
            effect = True
        check = test and _CHECK.search(line)
        if check or not test:
            for value in sorted(_literals(line)):
                i = literals[not test].get(value)
                if (
                    i is not None
                    and (topic if test else linked)
                    and (value.startswith("-") or words(value) & variants)
                ):
                    anchors.append((Signal.VALUE, n, i))
        if line.startswith(("def ", "async def ")):
            continue
        for fn in _CALL.findall(line):
            if fn in definitions and fn != leaf and "_" in fn.strip("_"):
                invoked.setdefault(fn, n)
        if check or linked or module:
            found = words(line) & variants
            if found:
                hits.append((len(found), n))
                if check:
                    checks.append((found, n))
                    quoted = set(re.findall(r"""['"](\w+)['"]""", line))
                    if found - topic:
                        # Prefer the asserted result to a fixture or exception name.
                        if quoted & found or len(found - topic) >= 2:
                            outcomes.append((Signal.ASSERTION, n, 0))
                        elif "(" in line and not line.startswith("with "):
                            outcomes.append((Signal.GUARD, n, 0))
    if test:
        if invoked and checks and len(topic) >= 2 and failure:
            fn = next(iter(invoked))
            anchors.append((Signal.TEST_CALL, invoked[fn], definitions[fn]))
        if topic and checks:
            # A clipped test may contain a later assertion about the same call.
            if loc.start in covered:
                anchors.append((Signal.CONTINUATION, checks[-1][1], 0))
            elif failure and outcomes:
                # Keep the first causal transition when the test subsequently
                # checks a second transition on the same object.
                anchors.append(max(outcomes, key=lambda x: x[0]))
    else:
        strength, line = max(hits, default=(0, loc.start))
        if (
            len(invoked) >= 2
            and max(invoked.values()) - min(invoked.values()) < 12
            and all(words(fn) & variants for fn in invoked)
        ):
            fn = max(invoked, key=invoked.get)
            anchors.append((Signal.CALLER, invoked[fn], definitions[fn]))
        elif invoked:
            fn = next(iter(invoked))
            if (
                linked
                and words(fn) & variants
                and len(
                    words(lines[invoked[fn] - 1].decode("utf8", "replace")) & variants
                )
                >= 2
            ):
                anchors.append((Signal.CALLER, invoked[fn], definitions[fn]))
        if linked:
            index = min(linked)
            caller = next((i for i in sorted(linked) if linked[i] == loc.path), None)
            if len(linked) >= 2 and topic and (len(topic) >= 2 or module):
                anchors.append((Signal.MULTIPLE_CALLS, line, index))
            elif (
                caller is not None
                and effect
                and loc.end - loc.start < 12
                and (
                    name.startswith("_")
                    and strength >= 2
                    or topic
                    and words(name) - variants <= {"is", "has"}
                )
            ):
                anchors.append((Signal.LOCAL_HELPER, line, caller))
            elif (
                leaf == "__init__"
                and topic
                and covered
                and b"=" in lines[loc.start - 1]
            ):
                anchors.append((Signal.LOCAL_HELPER, loc.start, index))
        if module and strength >= 2 and not covered and len(hits) >= 2:
            anchors.append((Signal.MULTIPLE_CALLS, line, 0))
    if not anchors:
        return
    best, line, index = max(anchors)
    start = max(loc.start, min(line - 5, loc.end - 11))
    end = min(start + 11, loc.end)
    while start < line and start in covered:
        start += 1
    if any(n in covered for n in range(start, end + 1)):
        return
    return (
        (
            best,
            bool(covered) and len(checks) > 1,
            -(loc.end - loc.start) if best == Signal.ASSERTION else len(topic),
            len(hits),
        ),
        index,
        start,
        end,
    )


def _inputs(session, origins, seen, variants):
    """Test tables can own expected outcomes outside the function span."""
    for i, (_, loc) in enumerate(origins):
        if not is_test_path(loc.path) or not loc.path.endswith(".py"):
            continue
        tree = session._read(loc).tree
        if not tree:
            continue
        for node in tree.body:
            if (
                not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                or node.lineno != loc.start
            ):
                continue
            for deco in node.decorator_list:
                if (
                    not isinstance(deco, ast.Call)
                    or not isinstance(deco.func, ast.Attribute)
                    or deco.func.attr != "parametrize"
                ):
                    continue
                if (
                    len(deco.args) < 2
                    or deco.end_lineno - deco.lineno >= 12
                    or deco.lineno in seen[loc.path]
                ):
                    continue
                values = {
                    v.value
                    for v in ast.walk(deco.args[1])
                    if isinstance(v, ast.Constant) and isinstance(v.value, str)
                }
                if len(values & variants) >= 2:
                    table = Location(
                        loc.path, loc.blob, loc.name, deco.lineno, deco.end_lineno
                    )
                    return i, "test_input", None, "", table, table.start, table.end


def _constant(session, loc, start, end, variants):
    """Only expose a uniquely assigned local constant directly used by the helper."""
    if end - start >= 12 or start != loc.start or end != loc.end:
        return
    src = session._read(loc)
    if not src.tree:
        return
    names = {
        n.id
        for n in ast.walk(src.tree)
        if isinstance(n, ast.Name)
        and isinstance(n.ctx, ast.Load)
        and start <= n.lineno <= end
        and n.id.isupper()
        and words(n.id) & variants
    }
    matches = [
        n
        for n in src.tree.body
        if isinstance(n, ast.Assign)
        and len(n.targets) == 1
        and isinstance(n.targets[0], ast.Name)
        and n.targets[0].id in names
    ]
    if len(matches) == 1 and matches[0].lineno == matches[0].end_lineno:
        item = matches[0]
        return Location(
            loc.path, loc.blob, item.targets[0].id, item.lineno, item.end_lineno
        )


def _receiver_pair(session, origins, candidates, seen, terms):
    """A named class can be visible while both sides of a method call are deferred."""
    for i, (_, origin) in enumerate(origins):
        owner, _, _ = origin.name.partition(".")
        if not owner[:1].isupper():
            continue
        if is_test_path(origin.path) or not words(owner) & terms:
            continue
        local = [
            n for n in candidates if n.path == origin.path and n.end - n.start < 128
        ]
        methods = {n.name: n for n in local if n.name.startswith(owner + ".")}
        if not methods:
            continue
        src = session._read(origin)
        for caller in local:
            if caller.name.startswith(owner + "."):
                continue
            for call in source_calls(src, caller):
                f = call.func
                if not isinstance(f, ast.Attribute) or not isinstance(
                    f.value, ast.Name
                ):
                    continue
                if f.value.id.replace("_", "").casefold() != owner.casefold():
                    continue
                method = methods.get(owner + "." + f.attr)
                if not method:
                    continue
                # Lexical receiver only. Require a second topic inside the method.
                hits = [
                    (
                        len(
                            words(src.lines[n - 1][:512].decode("utf8", "replace"))
                            & (terms - words(owner))
                        ),
                        n,
                    )
                    for n in range(method.start + 1, method.end + 1)
                ]
                count, n = max(hits, default=(0, 0))
                if count < 2:
                    continue
                for node, line in [(caller, call.lineno), (method, n)]:
                    a = max(node.start, min(line - 5, node.end - 11))
                    b = min(node.end, a + 11)
                    if seen[node.path].isdisjoint(range(a, b + 1)):
                        yield i, "global_implementation", None, "", node, a, b
                return


def corroborated(session, discovery, origins, rows, extra, variants, queue, tests):
    signals = _signals(origins, rows, extra)
    calls, _, _, seen = signals
    pool = dict.fromkeys((*queue, *session.alternatives.get(origins[0][0], ())))
    modules = discovery.module_matches(pool)
    if tests:
        table = _inputs(session, origins, seen, variants)
        if table:
            yield table
            return
    candidates = []
    paths = {}
    for loc in sorted(
        pool,
        key=lambda x: (
            x.path not in modules,
            x.name.split(".")[-1] not in calls,
            x.path not in seen,
        ),
    ):
        if not loc.path.endswith(".py") or loc.end <= loc.start:
            continue
        if is_test_path(loc.path) and (
            not tests or not loc.name.split(".")[-1].startswith("test")
        ):
            continue
        covered = seen.get(loc.path, ())
        if loc.start in covered and (not is_test_path(loc.path) or loc.end in covered):
            continue
        if loc.path not in paths and len(paths) >= 16:
            continue
        paths.setdefault(loc.path, None)
        candidates.append(loc)
    session.q.locate(*paths)
    choices = []
    for loc in candidates:
        session.check_time()
        if paths[loc.path] is None:
            paths[loc.path] = session._lines(loc)
        if session.q.entries[
            loc.path
        ].oid != loc.blob or not 1 <= loc.start <= loc.end <= len(paths[loc.path]):
            raise ValueError("Candidate does not match pinned source")
        proposal = _probe(loc, paths[loc.path], variants, loc.path in modules, signals)
        if proposal:
            score, i, start, end = proposal
            choices.append((score, i, loc, start, end))
    if not choices:
        yield from _receiver_pair(session, origins, candidates, seen, discovery.terms)
        return
    roles = set()
    for score, i, loc, start, end in sorted(choices, key=lambda x: x[0], reverse=True):
        test = is_test_path(loc.path)
        if test in roles:
            continue
        kind = "global_test" if test else "global_implementation"
        yield i, kind, None, "", loc, start, end
        if any(x["path"] == loc.path and x["start"] == start for x in extra["items"]):
            roles.add(test)
            if score[0] == Signal.LOCAL_HELPER:
                const = _constant(session, loc, start, end, variants)
                if const and const.start not in seen.get(loc.path, ()):
                    yield i, kind, None, "", const, const.start, const.end
