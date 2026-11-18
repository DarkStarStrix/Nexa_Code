"""Find a single evidence-backed forwarding hop in an already ranked Python shortlist."""

import ast
import os
from pathlib import PurePosixPath

from .pairing import test_functions
from .pairing import (
    bindings,
    dotted,
    local_nodes,
    pair_candidates,
    select_pair,
    tokens,
)


def first_forward(sources, path, definition):
    wrapper = sources.load(path)
    fn = next(
        (
            n
            for n in wrapper[2].body
            if isinstance(n, ast.FunctionDef) and n.lineno == definition
        ),
        None,
    )
    if not fn or fn.decorator_list:
        return None
    first = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
    if not first or not isinstance(first[0], (ast.Return, ast.Assign, ast.AnnAssign)):
        return None
    call = first[0].value
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
        return None
    name = call.func.id
    target = wrapper[3].get(name)
    if (
        not target
        or name in bindings(fn, path)[2]
        or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in local_nodes(fn))
    ):
        return None
    parameters = {
        a.arg for a in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)
    }
    values = [*call.args, *(kw.value for kw in call.keywords)]
    if not values or not all(
        isinstance(v, ast.Name) and v.id in parameters for v in values
    ):
        return None
    resolved = sources.resolve(target)
    if (
        resolved
        and isinstance(resolved[3], ast.FunctionDef)
        and resolved[0] != path
        and not any(
            isinstance(n, (ast.Yield, ast.YieldFrom)) for n in local_nodes(resolved[3])
        )
    ):
        return call, resolved
    return None


def asserted_messages(test, expression=None, *, lines=None, quoted=False):
    if lines is not None:
        region = lines[test.lineno - 1:test.end_lineno]
        if not any("match" in line for line in region) or not any("raises" in line for line in region):
            return
    for block in local_nodes(test):
        if (
            not isinstance(block, ast.With)
            or len(block.items) != 1
            or len(block.body) != 1
        ):
            continue
        ctx = block.items[0].context_expr
        stmt = block.body[0]
        if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
            continue
        call = stmt.value
        if expression is not None and dotted(call.func) != expression:
            continue
        if not isinstance(ctx, ast.Call) or dotted(ctx.func) != "pytest.raises":
            continue
        if len(ctx.args) != 1:
            continue
        for kw in ctx.keywords:
            if (
                kw.arg == "match"
                and isinstance(kw.value, ast.Constant)
                and isinstance(kw.value.value, str)
            ):
                msg = kw.value.value
                allowed = "-_" + (chr(39) + chr(34) if quoted else "")
                if msg and all(c.isalnum() or c.isspace() or c in allowed for c in msg):
                    yield call, dotted(ctx.args[0]), msg


def forwarded_pair(sources, testrow, implrow, edge, question):
    wrapper_path = PurePosixPath(edge["target_path"])
    forward = first_forward(sources, wrapper_path, edge["definition_line"])
    if not forward:
        return None
    forwarding_call, (path, oid, lines, callee) = forward
    test_path = PurePosixPath(edge["test_path"])
    _, testlines, tree, imports, _, _ = sources.load(test_path)
    test = next(
        (
            n
            for n in tree.body
            if isinstance(n, ast.FunctionDef)
            and n.lineno <= edge["call_line"] <= n.end_lineno
        ),
        None,
    )
    if (
        not test
        or imports.get("pytest") != "pytest"
        or edge["expression"] not in imports
    ):
        return None
    local = bindings(test, test_path)[2]
    if "pytest" in local or edge["expression"] in local:
        return None
    choices = []
    for call, exc, match in asserted_messages(test, edge["expression"], lines=testlines):
        for guard in callee.body:
            if isinstance(guard, (ast.Raise, ast.Return)):
                break
            if (
                not isinstance(guard, ast.If)
                or isinstance(guard.test, ast.Constant)
                or len(guard.body) != 1
            ):
                continue
            raised = guard.body[0]
            if not isinstance(raised, ast.Raise) or not isinstance(
                raised.exc, ast.Call
            ):
                continue
            if dotted(raised.exc.func) != exc or len(raised.exc.args) != 1:
                continue
            literal = raised.exc.args[0]
            if (
                not isinstance(literal, ast.Constant)
                or not isinstance(literal.value, str)
                or match not in literal.value
            ):
                continue
            overlap = question & tokens(ast.unparse(guard.test) + " " + literal.value)
            if len(overlap) >= 2 or (overlap and match.lower() in question):
                choices.append((len(overlap), call.lineno, raised.lineno))
    if not choices:
        return None
    choices.sort(reverse=True)
    score, test_line, guard_line = choices[0]
    if len(choices) > 1 and score == choices[1][0]:
        return None
    link = dict(
        edge,
        call_line=test_line,
        forwarded_guard=dict(
            path=str(path),
            blob=oid,
            definition_line=callee.lineno,
            definition_end=callee.end_lineno,
            guard_line=guard_line,
            wrapper_blob=implrow[1],
            wrapper_call_line=forwarding_call.lineno,
            expression=dotted(forwarding_call.func),
        ),
    )
    testrow = (
        *testrow[:2],
        "text",
        testrow[3],
        test_line,
        test_line,
        testlines[test_line - 1],
    )
    implrow = (
        os.fsencode(path),
        oid,
        "text",
        callee.name,
        guard_line,
        guard_line,
        lines[guard_line - 1],
    )
    return testrow, implrow, link


def asserted_seeds(sources, rows, question):
    # Reuse already shortlisted test files. Promote specific exception messages
    # and literal arguments as candidates, never as proof that a call resolves.
    seeds = []
    paths = dict.fromkeys(PurePosixPath(os.fsdecode(row[0])) for row in rows[:12])
    for path in paths:
        if not path.name.startswith("test_") or path.suffix != ".py":
            continue
        source = sources.load(path)
        if not source or source[3].get("pytest") != "pytest":
            continue
        oid, lines, tree = source[:3]
        for test in test_functions(tree):
            if not isinstance(test, ast.FunctionDef) or not test.name.startswith(
                "test_"
            ):
                continue
            for call, _, msg in asserted_messages(test, lines=lines):
                message_words = tokens(msg)
                literal_words = {
                    word
                    for arg in (*call.args, *(kw.value for kw in call.keywords))
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                    for word in tokens(arg.value)
                }
                covered = question & message_words
                full_message = message_words and covered == message_words
                if len(covered) < 2 or not (full_message or question & literal_words):
                    continue
                row = (
                    os.fsencode(path),
                    oid,
                    "text",
                    test.name,
                    call.lineno,
                    call.lineno,
                    lines[call.lineno - 1],
                )
                seeds.append((len(covered) + len(question & literal_words), row))
    return [row for _, row in sorted(seeds, reverse=True)[:3]]


def choose_forwarded_pair(sources, winner, choices, rows, question):
    direct = forwarded_pair(sources, *winner, question)
    if direct:
        return direct

    def shortlisted(anchor):
        return any(
            row[0] == anchor[0] and row[2] == "text" and row[4] <= anchor[4] <= row[5]
            for row in rows
        )

    if shortlisted(winner[1]):
        return None
    # A second test must independently reach a guard in a top lexical passage.
    corroborated = {}
    visited = set()
    for _, test, impl, edge in choices:
        group = (
            edge["test_path"],
            edge["call_line"],
            edge["expression"],
            edge["target_path"],
            edge["definition_line"],
        )
        if group in visited:
            continue
        visited.add(group)
        alternate = forwarded_pair(sources, test, impl, edge, question)
        if alternate and shortlisted(alternate[1]):
            test_hit, guard, _ = alternate
            key = (test_hit[0], test_hit[4], guard[0], guard[4])
            corroborated[key] = alternate
            if len(corroborated) > 1:
                return None
    return next(iter(corroborated.values()), None)


def best_evidence_pair(sources, rows, terms, hints):
    question = tokens(" ".join(terms))
    rows = rows[:12]
    seeds = list(dict.fromkeys([*asserted_seeds(sources, rows, question), *rows]))
    choices = []
    wrappers = []
    for candidate in pair_candidates(
        sources, seeds, question, hints, include_wrappers=True
    ):
        if candidate[0] is None:
            wrappers.append(candidate)
        else:
            choices.append(candidate)
    if choices:
        winner = select_pair(choices)
        if winner:
            return (
                choose_forwarded_pair(sources, winner, choices, rows, question)
                or winner
            )
        return None
    matches = {}
    for _, test, impl, edge in wrappers:
        pair = forwarded_pair(sources, test, impl, edge, question)
        if pair and pair[0][4] == edge["call_line"]:
            matches[(pair[0][0], pair[0][4], pair[1][0], pair[1][4])] = pair
    return next(iter(matches.values())) if len(matches) == 1 else None
