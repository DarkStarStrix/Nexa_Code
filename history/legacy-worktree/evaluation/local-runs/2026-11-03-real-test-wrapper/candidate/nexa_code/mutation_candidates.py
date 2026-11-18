"""Find fixture mutations and the matching diagnostic in the called repository code."""

import ast
import os
from pathlib import PurePosixPath
import re

from .pairing import bindings, dotted, local_nodes, tokens
from .owner_candidates import from_module
from .receivers import receiver_class


def owner_terms(paths, question):
    words = tokens(question)
    dirs = set()
    names = set()
    for r in paths:
        path = PurePosixPath(os.fsdecode(r[0]))
        parts = path.parts
        if len(parts) > 1:
            owner = parts[1] if parts[0] == "tests" else parts[0]
            dirs.update(tokens(owner))
        names.update(tokens(path.stem))
    ignore = {
        "test",
        "core",
        "repo",
        "nexa",
        "project",
        "docs",
        "value",
        "input",
        "output",
        "file",
        "entry",
        "check",
    }

    def shared(values):
        return sorted(
            v
            for v in values - ignore
            if len(v) >= 4 and any(w.startswith(v) for w in words)
        )

    return shared(dirs)[:2] or shared(names)[:2]


def expected_call(source, path, test, ctx, sources):
    if len(ctx.items) != 1 or len(ctx.body) != 1:
        return
    spec = ctx.items[0].context_expr
    call = getattr(ctx.body[0], "value", None)
    if not (
        isinstance(spec, ast.Call)
        and dotted(spec.func) == "pytest.raises"
        and len(spec.args) == 1
        and source[3].get("pytest") == "pytest"
        and isinstance(call, ast.Call)
    ):
        return
    local = bindings(test, path)[2]
    if "pytest" in local:
        return
    head, sep, tail = dotted(call.func).partition(".")
    if head in source[3] and head not in local:
        dest = from_module(sources, source[3][head] + sep + tail)
    elif sep and isinstance(call.func, ast.Attribute):
        owner = receiver_class(sources, call.func.value, test, call.lineno, path, tail)
        if not owner:
            return
        ip, cls = owner
        fns = [f for f in cls.body if isinstance(f, ast.FunctionDef) and f.name == tail]
        dest = (
            (ip, sources.load(ip), fns[0])
            if len(fns) == 1 and not fns[0].decorator_list
            else None
        )
    else:
        return
    if dest:
        msg = next(
            (
                k.value.value
                for k in spec.keywords
                if k.arg == "match"
                and isinstance(k.value, ast.Constant)
                and isinstance(k.value.value, str)
            ),
            None,
        )
        return dest, dotted(spec.args[0]), msg


def fixture_operations(test, question):
    methods = {"write_bytes", "write_text", "touch", "unlink", "symlink_to"}
    nodes = list(local_nodes(test))
    for n in nodes:
        if (
            not isinstance(n, ast.Call)
            or not isinstance(n.func, ast.Attribute)
            or n.func.attr not in methods
        ):
            continue
        literals = {
            (
                value.decode("utf-8", errors="replace")
                if isinstance(value, bytes)
                else value
            ).lower()
            for node in ast.walk(n)
            if isinstance(node, ast.Constant)
            for value in [node.value]
            if isinstance(value, (str, bytes))
        }
        controls = {
            l.value.lower()
            for b in nodes
            if isinstance(b, ast.If)
            and any(s.lineno <= n.lineno <= s.end_lineno for s in b.body)
            for l in ast.walk(b.test)
            if isinstance(l, ast.Constant) and isinstance(l.value, str)
        }
        terms = tokens(" ".join(literals | controls)) | tokens(n.func.attr)
        if question & terms:
            yield n, terms, literals


def mutation_candidates(sources, rows, question, match, lookup):
    if not re.search(
        r"\b(file|input|director\w*|artifact|receipt|manifest)\b", question, re.I
    ) or not re.search(
        r"\b(modif\w*|replac\w*|chang\w*|adds?|extra|unexpected|tamper\w*|alter\w*|stray|undeclared)\b",
        question,
        re.I,
    ):
        return
    topic = tokens(question)
    owners = owner_terms(rows, question)
    owner_query = " OR ".join(f'"{word}"' for word in owners)
    predicate = f'body : ("write bytes" OR "write text" OR touch OR unlink OR "symlink to") AND ({match})'
    targeted = (
        lookup(f"path : tests AND path : ({owner_query}) AND {predicate}")
        if owners
        else []
    )
    hits = list(
        dict.fromkeys([*targeted[:8], *lookup(f"path : tests AND {predicate}")[:8]])
    )
    choices = {}
    seen = set()
    for row in hits:
        path = PurePosixPath(os.fsdecode(row[0]))
        if path.suffix != ".py" or (path, row[3]) in seen:
            continue
        seen.add((path, row[3]))
        src = sources.load(path)
        if not src:
            continue
        test = next(
            (
                f
                for f in src[2].body
                if isinstance(f, ast.FunctionDef) and f.name == row[3]
            ),
            None,
        )
        if not test:
            continue
        operations = list(fixture_operations(test, topic))
        for operation, terms, literals in operations:
            for ctx in test.body:
                if not isinstance(ctx, ast.With) or ctx.lineno <= operation.lineno:
                    continue
                receiver = ast.dump(operation.func.value)
                if any(
                    operation.lineno < other.lineno < ctx.lineno
                    and ast.dump(other.func.value) == receiver
                    for other, _, _ in operations
                ):
                    continue
                repeated = any(
                    other.lineno < operation.lineno
                    and ast.dump(other.func.value) == receiver
                    for other, _, _ in operations
                )
                callee = expected_call(src, path, test, ctx, sources)
                if not callee:
                    continue
                (ip, data, fn), exc, msg = callee
                nodes = list(local_nodes(fn))
                calls = {
                    dotted(node.func) for node in nodes if isinstance(node, ast.Call)
                }
                local = bindings(fn, ip)[2]
                helpers = [
                    helper
                    for helper in data[2].body
                    if isinstance(helper, ast.FunctionDef)
                    and helper.name in calls & data[4]
                    and helper.name not in local
                    and not helper.decorator_list
                ]
                for helper in helpers[:6]:
                    nodes.extend(local_nodes(helper))
                for n in nodes:
                    if (
                        not isinstance(n, ast.Raise)
                        or not isinstance(n.exc, ast.Call)
                        or dotted(n.exc.func) != exc
                    ):
                        continue
                    texts = [
                        l.value.lower()
                        for a in n.exc.args
                        for l in ast.walk(a)
                        if isinstance(l, ast.Constant) and isinstance(l.value, str)
                    ]
                    if msg and not any(msg.lower() in t for t in texts):
                        continue
                    context = tokens(" ".join(texts) + " " + fn.name)
                    literal_match = any(
                        lit and len(lit) > 3 and lit in text
                        for lit in literals
                        for text in texts
                    )
                    if not msg and not literal_match:
                        specific = (context & topic) - {
                            "test",
                            "file",
                            "input",
                            "output",
                            "value",
                            "the",
                            "and",
                            "which",
                        }
                        if len(specific) < 3:
                            continue
                    if len(context & topic) < (2 if msg else 1):
                        continue
                    score = (
                        len(context & topic)
                        + len(terms & topic)
                        + len(tokens(test.name) & topic)
                        + repeated
                    )
                    start = n.lineno
                    for branch in nodes:
                        if isinstance(branch, ast.If) and n in branch.body:
                            start = max(branch.lineno, n.lineno - 8)
                    anchor = max(
                        range(start, n.lineno + 1),
                        key=lambda line: len(tokens(data[1][line - 1]) & topic),
                    )
                    index = ctx.lineno if msg else operation.lineno
                    hit = (
                        (*row[:4], index, index, src[1][index - 1]),
                        (
                            os.fsencode(ip),
                            data[0],
                            "text",
                            fn.name,
                            anchor,
                            anchor,
                            data[1][anchor - 1],
                        ),
                    )
                    choices[hit] = (bool(msg), literal_match, row in targeted, score)
    order = sorted(choices, key=choices.get, reverse=True)
    if order and (len(order) == 1 or choices[order[0]] > choices[order[1]]):
        return list(order[0])


def reported_diagnostics(sources, rows, question, match, lookup):
    """Use a literal asserted on the return value to find the emitting function."""
    from .assertions import asserted_results

    if not re.search(
        r"\b(?:diagnostic|validator|validation|report(?:s|ed)?)\b", question, re.I
    ):
        return None
    owners = owner_terms(rows, question)
    if not owners:
        return None
    topic = tokens(question) - {
        "and",
        "the",
        "but",
        "for",
        "find",
        "that",
        "not",
        "does",
    }
    query_owner = " OR ".join(f'"{w}"' for w in owners)
    hits = lookup(
        f'path : tests AND path : ({query_owner}) AND body : "assert any" AND ({match})'
    )
    choices = {}
    for r in hits:
        path = PurePosixPath(os.fsdecode(r[0]))
        src = sources.load(path)
        if not src:
            continue
        test = next(
            (
                f
                for f in src[2].body
                if isinstance(f, ast.FunctionDef) and f.name == r[3]
            ),
            None,
        )
        if not test:
            continue
        _, stable, local = bindings(test, path)
        for stmt in test.body:
            if not (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
                and stmt.targets[0].id in stable
                and isinstance(stmt.value, ast.Call)
            ):
                continue
            name = dotted(stmt.value.func)
            if name not in src[3] or name in local:
                continue
            dest = from_module(sources, src[3][name])
            if not dest:
                continue
            ip, data, fn = dest
            returns = {
                dotted(node.value)
                for node in local_nodes(fn)
                if isinstance(node, ast.Return)
            }
            if len(returns) != 1:
                continue
            collection = next(iter(returns))
            if not collection.isidentifier() or collection not in bindings(fn, ip)[1]:
                continue
            for n, msg in asserted_results(test, stmt.targets[0].id):
                shared = (tokens(msg) & topic) - {
                    "the",
                    "and",
                    "with",
                    "for",
                    "has",
                    "not",
                }
                if not shared or len(tokens(msg)) < 2:
                    continue
                for op in local_nodes(fn):
                    if (
                        not isinstance(op, ast.Call)
                        or dotted(op.func) != collection + ".append"
                        or len(op.args) != 1
                    ):
                        continue
                    if not any(
                        isinstance(v, ast.Constant)
                        and isinstance(v.value, str)
                        and msg in v.value
                        for v in ast.walk(op.args[0])
                    ):
                        continue
                    anchor = op.lineno
                    pair = (
                        (r[0], src[0], "text", test.name, n, n, src[1][n - 1]),
                        (
                            os.fsencode(ip),
                            data[0],
                            "text",
                            fn.name,
                            anchor,
                            anchor,
                            data[1][anchor - 1],
                        ),
                    )
                    owner_words = tokens(str(ip) + " " + str(path))
                    choices[pair] = (
                        2 * len(shared - owner_words)
                        + len(shared)
                        + len(owner_words & topic)
                    )
    order = sorted(choices, key=choices.get, reverse=True)
    if order and (len(order) == 1 or choices[order[0]] > choices[order[1]]):
        return list(order[0])
