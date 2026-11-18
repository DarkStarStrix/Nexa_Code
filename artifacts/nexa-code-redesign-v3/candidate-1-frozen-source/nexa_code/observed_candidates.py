"""Bounded candidate spans derived from assertions and values supplied by shortlisted tests."""

import ast
import os
from pathlib import PurePosixPath
from .assertions import constructor_from_owner
from .guards import asserted_messages
from .mutation_candidates import expected_call
from .pairing import bindings, dotted, local_nodes, tokens
from .receivers import imported_class
from .owner_candidates import from_module


def dependency_span(fn, key, lines, topic):
    returns = [s.value for s in fn.body if isinstance(s, ast.Return)]
    if len(returns) != 1 or not isinstance(returns[0], ast.Dict):
        return None
    expressions = [
        v
        for k, v in zip(returns[0].keys, returns[0].values)
        if isinstance(k, ast.Constant) and k.value == key
    ]
    if len(expressions) != 1:
        return None
    stable = bindings(fn, PurePosixPath())[1]
    assignments = {
        s.targets[0].id: s
        for s in fn.body
        if isinstance(s, ast.Assign)
        and len(s.targets) == 1
        and isinstance(s.targets[0], ast.Name)
        and s.targets[0].id in stable
    }
    pending = expressions.copy()
    used = set()
    anchors = []
    while pending and len(used) < 24:
        value = pending.pop()
        for n in ast.walk(value):
            if isinstance(n, ast.Name) and n.id in assignments and n.id not in used:
                stmt = assignments[n.id]
                if stmt.end_lineno >= value.lineno:
                    continue
                used.add(n.id)
                anchors.append(stmt.lineno)
                pending.append(stmt.value)
    if pending or not anchors:
        return None
    candidates = []
    for start in anchors:
        inside = [i for i in anchors if start <= i < start + 12]
        end = max(inside)
        relevance = len(tokens(" ".join(lines[i - 1] for i in inside)) & topic)
        candidates.append((len(inside), relevance, start - end, start, end))
    _, _, _, start, end = max(candidates)
    return start, end


def compared_returns(sources, path, src, test, topic):
    stable = bindings(test, path)[1]
    assigned = {
        s.targets[0].id: s.value
        for s in test.body
        if isinstance(s, ast.Assign)
        and len(s.targets) == 1
        and isinstance(s.targets[0], ast.Name)
        and s.targets[0].id in stable
        and isinstance(s.value, ast.Call)
    }
    for check in test.body:
        if not isinstance(check, ast.Assert):
            continue
        subs = [
            n
            for n in ast.walk(check.test)
            if isinstance(n, ast.Subscript)
            and isinstance(n.value, ast.Name)
            and n.value.id in assigned
            and isinstance(n.slice, ast.Constant)
            and isinstance(n.slice.value, str)
        ]
        if (
            len(subs) != 2
            or subs[0].value.id == subs[1].value.id
            or subs[0].slice.value != subs[1].slice.value
        ):
            continue
        calls = [assigned[s.value.id] for s in subs]
        name = dotted(calls[0].func)
        if (
            name != dotted(calls[1].func)
            or name not in src[3]
            or name in bindings(test, path)[2]
        ):
            continue
        if max(c.end_lineno for c in calls) >= check.lineno:
            continue
        resolved = sources.resolve(src[3][name])
        if not resolved:
            continue
        ip, oid, body, fn = resolved
        span = dependency_span(fn, subs[0].slice.value, body, topic)
        if not span:
            continue
        start, end = span
        yield (
            (
                os.fsencode(path),
                src[0],
                "text",
                test.name,
                check.lineno,
                check.lineno,
                src[1][check.lineno - 1],
            ),
            (
                os.fsencode(ip),
                oid,
                "text",
                fn.name,
                start,
                end,
                "\n".join(body[start - 1 : end]),
            ),
        )


def exception_observations(sources, path, src, test, topic, lookup):
    if src[3].get("pytest") != "pytest" or "pytest" in bindings(test, path)[2]:
        return
    for call, exc, msg in asserted_messages(test, lines=src[1], quoted=True):
        name = dotted(call.func)
        if (
            name not in src[3]
            or name in bindings(test, path)[2]
            or not ("'" in msg or '"' in msg)
        ):
            continue
        owner = imported_class(sources, src[3][name])
        if owner:
            pair = constructor_from_owner(
                sources, path, owner[0], owner[1].name, topic, lookup
            )
            if pair:
                yield (pair[:2], pair[2])
    for ctx in test.body:
        if not isinstance(ctx, ast.With):
            continue
        candidate = expected_call(src, path, test, ctx, sources)
        if not candidate:
            continue
        (ip, data, fn), exc, msg = candidate
        if msg:
            continue
        call = ctx.body[0].value
        literals = {
            arg.value
            for arg in call.args
            if isinstance(arg, ast.Constant)
            and isinstance(arg.value, str)
            and len(arg.value) >= 4
            and tokens(arg.value) & topic
        }
        if not literals:
            continue
        for n in local_nodes(fn):
            if (
                not isinstance(n, ast.Raise)
                or not isinstance(n.exc, ast.Call)
                or dotted(n.exc.func) != exc
            ):
                continue
            if not any(
                v in lit.value
                for arg in n.exc.args
                for lit in ast.walk(arg)
                if isinstance(lit, ast.Constant) and isinstance(lit.value, str)
                for v in literals
            ):
                continue
            i = n.lineno
            yield (
                (
                    (
                        os.fsencode(path),
                        src[0],
                        "text",
                        test.name,
                        call.lineno,
                        call.lineno,
                        src[1][call.lineno - 1],
                    ),
                    (os.fsencode(ip), data[0], "text", fn.name, i, i, data[1][i - 1]),
                ),
                None,
            )


def observation_candidates(sources, rows, topic, lookup):
    found = {}
    # Search test scopes in the leading file. Admit a candidate only when the
    # assertion supplies a reproducible connection to a specific source value.
    for p in list(dict.fromkeys(PurePosixPath(os.fsdecode(r[0])) for r in rows[:3])):
        if not p.name.startswith("test_") or p.suffix != ".py":
            continue
        src = sources.load(p)
        if not src:
            continue
        for test in src[2].body:
            if not isinstance(test, ast.FunctionDef) or not test.name.startswith(
                "test_"
            ):
                continue
            shared = topic & tokens(str(p) + " " + test.name)
            if len(shared) < 2:
                continue
            for pair in selected_inputs(sources, p, src, test, topic):
                found[pair] = (len(shared), None)
            for pair in compared_returns(sources, p, src, test, topic):
                found[pair] = (len(shared), None)
            for pair, proof in exception_observations(
                sources, p, src, test, topic, lookup
            ):
                found[tuple(pair)] = (len(shared), proof)
    order = sorted(found, key=lambda p: found[p][0], reverse=True)
    if order and (len(order) == 1 or found[order[0]][0] > found[order[1]][0]):
        return order[0], found[order[0]][1]
    return None, None


def literal_result_candidates(sources, rows, topic):
    """Match an asserted string to a return in its imported function or regex callback."""
    found = {}
    seen = set()
    for row in rows[:6]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if path.suffix != ".py" or not path.name.startswith("test_"):
            continue
        src = sources.load(path)
        if not src:
            continue
        for test in src[2].body:
            if not isinstance(test, ast.FunctionDef) or not test.name.startswith(
                "test_"
            ):
                continue
            key = (path, test.lineno)
            if key in seen or not test.lineno <= row[4] <= test.end_lineno:
                continue
            seen.add(key)
            shared = tokens(test.name + " " + str(path)) & topic
            if len(shared) < 2:
                continue
            local = bindings(test, path)[2]
            for stmt in test.body:
                if not (
                    isinstance(stmt, ast.Assert)
                    and isinstance(stmt.test, ast.Compare)
                    and len(stmt.test.ops) == 1
                    and isinstance(stmt.test.ops[0], ast.Eq)
                ):
                    continue
                call, expected = stmt.test.left, stmt.test.comparators[0]
                if not (
                    isinstance(call, ast.Call)
                    and isinstance(expected, ast.Constant)
                    and isinstance(expected.value, str)
                    and len(expected.value) >= 4
                ):
                    continue
                name = dotted(call.func)
                if name not in src[3] or name in local:
                    continue
                target = from_module(sources, src[3][name])
                if not target:
                    continue
                ip, data, fn = target
                nodes = list(local_nodes(fn))
                stable = bindings(fn, ip)[1]
                callbacks = set()
                for node in nodes:
                    if not isinstance(node, ast.Call):
                        continue
                    name = dotted(node.func)
                    if name in stable:
                        callbacks.add(name)
                    head, _, attr = name.partition(".")
                    if (
                        data[3].get(head) == "re"
                        and attr == "sub"
                        and head not in bindings(fn, ip)[2]
                        and len(node.args) >= 2
                    ):
                        callbacks.add(dotted(node.args[1]))
                for helper in fn.body:
                    if (
                        isinstance(helper, ast.FunctionDef)
                        and helper.name in callbacks & stable
                        and not helper.decorator_list
                    ):
                        nodes.extend(local_nodes(helper))
                for node in nodes:
                    if not (
                        isinstance(node, ast.Return)
                        and isinstance(node.value, ast.Constant)
                        and isinstance(node.value.value, str)
                        and len(node.value.value) >= 4
                        and node.value.value in expected.value
                    ):
                        continue
                    pair = (
                        (
                            row[0],
                            src[0],
                            "text",
                            test.name,
                            stmt.lineno,
                            stmt.end_lineno,
                            src[1][stmt.lineno - 1],
                        ),
                        (
                            os.fsencode(ip),
                            data[0],
                            "text",
                            fn.name,
                            node.lineno,
                            node.lineno,
                            data[1][node.lineno - 1],
                        ),
                    )
                    found[pair] = len(shared)
    order = sorted(found, key=found.get, reverse=True)
    if order and (len(order) == 1 or found[order[0]] > found[order[1]]):
        return list(order[0])


def selected_inputs(sources, path, src, test, topic):
    """Locate the input-key read named by a test's asserted source metadata."""
    stable = bindings(test, path)[1]
    assigned = {
        stmt.targets[0].id: stmt.value
        for stmt in test.body
        if isinstance(stmt, ast.Assign)
        and len(stmt.targets) == 1
        and isinstance(stmt.targets[0], ast.Name)
        and stmt.targets[0].id in stable
        and isinstance(stmt.value, ast.Call)
    }
    for check in test.body:
        if not (
            isinstance(check, ast.Assert)
            and isinstance(check.test, ast.Compare)
            and len(check.test.ops) == 1
            and isinstance(check.test.ops[0], ast.Eq)
        ):
            continue
        value, expected = check.test.left, check.test.comparators[0]
        if not (
            isinstance(value, ast.Subscript)
            and isinstance(expected, ast.Constant)
            and isinstance(expected.value, str)
            and len(tokens(expected.value) & topic) >= 2
        ):
            continue
        while isinstance(value, ast.Subscript):
            value = value.value
        if not isinstance(value, ast.Name) or value.id not in assigned:
            continue
        call = assigned[value.id]
        name = dotted(call.func)
        if (
            call.end_lineno >= check.lineno
            or name not in src[3]
            or name in bindings(test, path)[2]
        ):
            continue
        target = from_module(sources, src[3][name])
        if not target:
            continue
        ip, data, fn = target
        inputs = {arg.arg for arg in fn.args.args} & bindings(fn, ip)[1]
        reads = [
            node
            for node in local_nodes(fn)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and dotted(node.func.value) in inputs
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == expected.value
        ]
        if len(reads) != 1:
            continue
        line = reads[0].lineno
        yield (
            (
                os.fsencode(path),
                src[0],
                "text",
                test.name,
                check.lineno,
                check.end_lineno,
                src[1][check.lineno - 1],
            ),
            (os.fsencode(ip), data[0], "text", fn.name, line, line, data[1][line - 1]),
        )
