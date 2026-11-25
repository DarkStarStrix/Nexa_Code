"""Retrieve negative-test evidence through a named package and one declared import."""

import ast
import os
from pathlib import PurePosixPath
import re

from .pairing import bindings, dotted, local_nodes, tokens


def package_term(query):
    names = {
        n.lower()
        for n in re.findall(r"(?<!\w)[A-Z][a-z][A-Za-z0-9_]{2,}\b", query)
        if n.lower()
        not in {
            "where",
            "what",
            "which",
            "find",
            "loading",
            "python",
            "before",
            "after",
            "return",
            "given",
        }
    }
    return next(iter(names)) if len(names) == 1 else None


def from_module(sources, target):
    package, sep, name = target.rpartition(".")
    if not sep or not all(s.isidentifier() for s in target.split(".")):
        return None
    stem = PurePosixPath(*package.split("."))
    found = [
        (path, src) for path in (stem.with_suffix(".py"), stem / "__init__.py") if (src := sources.load(path))
    ]
    if len(found) != 1:
        return None
    path, src = found[0]
    funcs = [f for f in src[2].body if isinstance(f, ast.FunctionDef) and f.name == name]
    if len(funcs) == 1 and name in src[4] and not funcs[0].decorator_list:
        return path, src, funcs[0]
    return None


def local_import_targets(fn):
    nodes = list(local_nodes(fn))
    calls = {dotted(n.func) for n in nodes if isinstance(n, ast.Call)}
    for n in nodes:
        if isinstance(n, ast.ImportFrom) and n.module and not n.level:
            for alias in n.names:
                if (alias.asname or alias.name) in calls:
                    yield n.module + "." + alias.name


def negative_observations(path, src, owner):
    if src[3].get("pytest") != "pytest":
        return
    for test in src[2].body:
        if not isinstance(test, ast.FunctionDef) or not test.name.startswith("test_"):
            continue
        nodes = list(local_nodes(test))
        untouched = [
            n for n in nodes if isinstance(n, ast.Call) and dotted(n.func).endswith(".assert_not_called")
        ]
        if len(untouched) != 1:
            continue
        local = bindings(test, path)[2]
        check = untouched[0]
        mock = dotted(check.func).removesuffix(".assert_not_called")
        stable = bindings(test, path)[1]
        patches = []
        for node in nodes:
            if not isinstance(node, ast.With) or len(node.items) != 1:
                continue
            item = node.items[0]
            expr = item.context_expr
            if not (
                isinstance(expr, ast.Call)
                and len(expr.args) >= 2
                and dotted(item.optional_vars) == mock
                and mock in stable
                and node.lineno <= check.lineno <= node.end_lineno
            ):
                continue
            patcher, _, method = dotted(expr.func).partition(".")
            receiver = dotted(expr.args[0])
            if (
                method == "object"
                and src[3].get(patcher) == "unittest.mock.patch"
                and patcher not in local
                and receiver not in local
                and owner in tokens(src[3].get(receiver, ""))
            ):
                patches.append(node)
        if len(patches) != 1:
            continue
        patch = patches[0]
        for ctx in nodes:
            if (
                not isinstance(ctx, ast.With)
                or len(ctx.items) != 1
                or len(ctx.body) != 1
                or not patch.lineno < ctx.lineno < check.lineno
            ):
                continue
            expected = ctx.items[0].context_expr
            call = getattr(ctx.body[0], "value", None)
            if not (
                isinstance(expected, ast.Call)
                and dotted(expected.func) == "pytest.raises"
                and len(expected.args) == 1
                and isinstance(call, ast.Call)
                and "pytest" not in local
            ):
                continue
            head, sep, tail = dotted(call.func).partition(".")
            if head in src[3] and head not in local:
                yield (
                    test.name,
                    untouched[0].lineno,
                    src[3][head] + sep + tail,
                    dotted(expected.args[0]),
                )


def owner_guard_candidates(sources, query, lookup):
    owner = package_term(query)
    if not owner or not re.search(r"\b(?:before|never|without|launcher|backend|workload)\b", query, re.I):
        return None
    candidates = lookup(f'path : tests AND path : "{owner}" AND body : "assert_not_called"')
    matches = set()
    for path in {PurePosixPath(os.fsdecode(r[0])) for r in candidates}:
        src = sources.load(path)
        if not src:
            continue
        for name, assertion, wrapper, exception in negative_observations(path, src, owner):
            entry = from_module(sources, wrapper)
            if not entry:
                continue
            for target in set(local_import_targets(entry[2])):
                if owner not in tokens(target):
                    continue
                impl = from_module(sources, target)
                if not impl:
                    continue
                ip, data, fn = impl
                for node in local_nodes(fn):
                    if not (
                        isinstance(node, ast.Raise)
                        and isinstance(node.exc, ast.Call)
                        and dotted(node.exc.func) == exception
                    ):
                        continue
                    if not any(
                        isinstance(l, ast.Constant) and isinstance(l.value, str) and owner in tokens(l.value)
                        for arg in node.exc.args
                        for l in ast.walk(arg)
                    ):
                        continue
                    n = node.lineno
                    matches.add(
                        (
                            (
                                os.fsencode(path),
                                src[0],
                                "text",
                                name,
                                assertion,
                                assertion,
                                src[1][assertion - 1],
                            ),
                            (
                                os.fsencode(ip),
                                data[0],
                                "text",
                                fn.name,
                                n,
                                n,
                                data[1][n - 1],
                            ),
                        )
                    )
    return list(next(iter(matches))) if len(matches) == 1 else None
