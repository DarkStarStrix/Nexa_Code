"""Find conditional exits in helpers called by a method exercised in a shortlisted test."""

import ast
import os
from pathlib import PurePosixPath

from .owner_candidates import from_module
from .pairing import bindings, dotted, local_nodes, tokens
from .receivers import constructed, assigned_value, replaced_method

_GENERIC = {
    "path",
    "file",
    "load",
    "open",
    "write",
    "read",
    "byte",
    "value",
    "exist",
    "append",
    "item",
    "get",
    "set",
    "assert",
    "call",
}


def assertion_span(test, check, lines):
    """Keep neighboring assertions in the same statement block, up to twelve lines."""

    def is_check(stmt):
        return isinstance(stmt, ast.Assert) or (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Call)
            and dotted(stmt.value.func).split(".")[-1].startswith("assert_")
        )

    for owner in ast.walk(test):
        for _, statements in ast.iter_fields(owner):
            if not isinstance(statements, list):
                continue
            for i, stmt in enumerate(statements):
                if not (stmt is check or isinstance(stmt, ast.Expr) and stmt.value is check):
                    continue
                lo = stmt.lineno
                hi = stmt.end_lineno
                for prev in reversed(statements[:i]):
                    if not is_check(prev) or hi - prev.lineno >= 12:
                        break
                    lo = prev.lineno
                for nxt in statements[i + 1 :]:
                    if not is_check(nxt) or nxt.end_lineno - lo >= 12:
                        break
                    hi = nxt.end_lineno
                return lo, hi, "\n".join(lines[lo - 1 : hi])
    return check.lineno, check.end_lineno, "\n".join(lines[check.lineno - 1 : check.end_lineno])


def helper_candidates(sources, rows, topic):
    choices = {}
    visited = set()
    for row in rows[:4]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if not path.name.startswith("test_") or not row[3].startswith("test_"):
            continue
        source = sources.load(path)
        if not source:
            continue
        key = (path, row[3])
        if key in visited:
            continue
        visited.add(key)
        test = next(
            (n for n in source[2].body if isinstance(n, ast.FunctionDef) and n.name == row[3]),
            None,
        )
        if not test or len(tokens(str(path) + " " + test.name) & topic) < 2:
            continue
        nodes = list(local_nodes(test))
        setup = set().union(*(tokens(n.attr) for n in nodes if isinstance(n, ast.Attribute))) - _GENERIC
        assertions = [n for n in nodes if isinstance(n, ast.Assert)]
        if not setup or not assertions:
            continue
        for stmt in test.body:
            call = getattr(stmt, "value", None)
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                continue
            receiver = dotted(call.func.value)
            name = call.func.attr
            expr = assigned_value(test, receiver, call.lineno, path)
            if (
                not receiver.isidentifier()
                or expr is None
                or replaced_method(test, name, call.lineno, receiver)
            ):
                continue
            owner = constructed(sources, expr, source, path, test)
            if not owner:
                continue
            ip, cls = owner
            methods = [m for m in cls.body if isinstance(m, ast.FunctionDef) and m.name == name]
            if len(methods) != 1 or methods[0].decorator_list:
                continue
            module = sources.load(ip)
            fn = methods[0]
            local = bindings(fn, ip)[2]
            helpers = list(
                dict.fromkeys(
                    n.func.id
                    for n in local_nodes(fn)
                    if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Name)
                    and n.func.id in module[3]
                    and n.func.id not in local
                )
            )
            for helper in helpers[:4]:
                dest = from_module(sources, module[3][helper])
                if not dest:
                    continue
                hp, src, function = dest
                for guard in local_nodes(function):
                    if not isinstance(guard, ast.If) or not any(
                        isinstance(n, (ast.Continue, ast.Raise, ast.Return)) for n in guard.body
                    ):
                        continue
                    attrs = set().union(
                        *(tokens(n.attr) for n in ast.walk(guard.test) if isinstance(n, ast.Attribute))
                    )
                    common = attrs & setup
                    if not common:
                        continue
                    following = [a for a in assertions if a.lineno > call.lineno]
                    if not following:
                        continue
                    check = max(
                        following,
                        key=lambda a: len(tokens(ast.unparse(a.test)) & topic),
                    )
                    score = (
                        len(common) * 4
                        + len(tokens(ast.unparse(guard.test)) & topic)
                        + len(tokens(test.name) & topic)
                    )
                    n = guard.lineno
                    hit = (
                        (
                            row[0],
                            source[0],
                            "text",
                            test.name,
                            *assertion_span(test, check, source[1]),
                        ),
                        (
                            os.fsencode(hp),
                            src[0],
                            "text",
                            function.name,
                            n,
                            n,
                            src[1][n - 1],
                        ),
                    )
                    choices[hit] = score
    ordered = sorted(choices, key=choices.get, reverse=True)
    if ordered and (len(ordered) == 1 or choices[ordered[0]] > choices[ordered[1]]):
        return list(ordered[0])
    return None


def parameterized_candidates(sources, rows, question):
    """A named method in a parametrized getattr is a candidate, not static dispatch."""
    from .receivers import imported_class

    topic = tokens(question) - {
        "and",
        "the",
        "but",
        "for",
        "find",
        "that",
        "with",
        "from",
    }
    if not topic & {
        "parity",
        "compare",
        "comparison",
        "equal",
        "reference",
        "match",
        "matched",
    }:
        return None
    topic |= {word[:-1] + "e" for word in topic if word.endswith("bly")}
    choices = {}
    seen = set()
    for row in rows[:12]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if not path.name.startswith("test_") or (path, row[3]) in seen:
            continue
        seen.add((path, row[3]))
        src = sources.load(path)
        if not src or src[3].get("pytest") != "pytest":
            continue
        test = next(
            (f for f in src[2].body if isinstance(f, ast.FunctionDef) and f.name == row[3]),
            None,
        )
        if not test:
            continue
        parameter_names = {a.arg for a in test.args.args}
        _, stable, local = bindings(test, path)
        nodes = list(local_nodes(test))
        for dec in test.decorator_list:
            if (
                not isinstance(dec, ast.Call)
                or dotted(dec.func) != "pytest.mark.parametrize"
                or len(dec.args) < 2
            ):
                continue
            param, values = dec.args[:2]
            if (
                not isinstance(param, ast.Constant)
                or param.value not in parameter_names & stable
                or not isinstance(values, (ast.List, ast.Tuple))
            ):
                continue
            methods = [v.value for v in values.elts if isinstance(v, ast.Constant) and isinstance(v.value, str)]
            for call in nodes:
                if (
                    not isinstance(call, ast.Call)
                    or dotted(call.func) != "getattr"
                    or "getattr" in local
                    or len(call.args) != 2
                ):
                    continue
                cls_name, argument = map(dotted, call.args)
                if cls_name not in src[3] or cls_name in local or argument != param.value:
                    continue
                dest = imported_class(sources, src[3][cls_name])
                if not dest:
                    continue
                ip, cls = dest
                subject = tokens(str(path) + " " + test.name + " " + cls.name)
                if len(subject & topic) < 2:
                    continue
                checks = [
                    n
                    for n in nodes
                    if isinstance(n, ast.Call)
                    and n.lineno > call.lineno
                    and dotted(n.func).split(".")[-1] in {"assert_close", "assert_equal", "assert_allclose"}
                ]
                if not checks:
                    continue
                check = max(checks, key=lambda c: len(tokens(ast.unparse(c)) & topic))
                data = sources.load(ip)
                for fn in cls.body:
                    if not isinstance(fn, ast.FunctionDef) or fn.name not in methods or fn.decorator_list:
                        continue
                    leaf = fn.name
                    candidate = (os.fsencode(ip), data[0], "text", cls.name + "." + leaf,
                                 fn.lineno + 1, fn.end_lineno, "\n".join(data[1][fn.lineno:fn.end_lineno]))
                    lines = candidate[6].splitlines()
                    fn = next(f for f in cls.body if isinstance(f, ast.FunctionDef) and f.name == leaf)
                    method_lines = sources.load(ip)[1][fn.lineno - 1 : fn.end_lineno]
                    weights = {
                        word: 1 / sum(word in tokens(text) for text in method_lines)
                        for word in topic
                        if any(word in tokens(text) for text in method_lines)
                    }

                    def relevance(line):
                        return sum(weights.get(w, 0) for w in sorted(tokens(line) & topic))

                    best = max(range(len(lines)), key=lambda i: relevance(lines[i]))
                    n = candidate[4] + best
                    pair = (
                        (
                            row[0],
                            src[0],
                            "text",
                            test.name,
                            *assertion_span(test, check, src[1]),
                        ),
                        (*candidate[:4], n, n, lines[best]),
                    )
                    choices[pair] = (
                        relevance(lines[best]) + len(tokens(test.name) & topic),
                        -methods.index(leaf),
                    )
    order = sorted(choices, key=choices.get, reverse=True)
    if not order:
        return None
    tied = [pair for pair in order if choices[pair] == choices[order[0]]]
    if len({(pair[1][0], pair[1][4]) for pair in tied}) == 1:
        return list(min(tied, key=lambda pair: (pair[0][0], pair[0][4])))

