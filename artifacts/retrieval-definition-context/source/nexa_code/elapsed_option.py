"""Find a declared policy field wired to a shared elapsed-time budget."""

import ast
import re

from .pairing import bindings, dotted
from .query_intent import identifiers


def elapsed_option_request(question):
    """Recognize a named option for total time across repeated operations."""
    if not all(
        re.search(pattern, question, re.I)
        for pattern in (
            r"\b(?:option|setting|field|parameter)\b",
            r"\b(?:total|overall|entire|cumulative|shared)\b",
            r"\b(?:wall[- ]clock|time|duration|deadline|timeout)\b",
            r"\b(?:attempts|retries|iterations)\b",
        )
    ):
        return None
    names = set()
    for name in identifiers(question):
        owner, dot, field = name.partition(".")
        if re.fullmatch(r"[A-Z][A-Za-z0-9_]+", owner) and (
            not dot or field.isidentifier()
        ):
            names.add((owner, field or None))
    return names.pop() if len(names) == 1 else None


def minus(node):
    return (
        (node.left, node.right)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub)
        else (None, None)
    )


def assignment(node, stable):
    if (
        isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in stable
    ):
        return node.targets[0].id, node.value
    return None, None


def remaining_field(value, initial, clock):
    """Return the reference in either deadline-minus-now or budget-minus-elapsed."""
    left, right = minus(value)
    elapsed_now, started = minus(right)
    if (
        (timer := clock(elapsed_now))
        and isinstance(started, ast.Name)
        and timer == clock(initial.get(started.id))
    ):
        return left
    if not ((timer := clock(right)) and isinstance(left, ast.Name)):
        return None
    deadline = initial.get(left.id)
    if isinstance(deadline, ast.BinOp) and isinstance(deadline.op, ast.Add):
        for origin, field in (
            (deadline.left, deadline.right),
            (deadline.right, deadline.left),
        ):
            origin = initial.get(origin.id) if isinstance(origin, ast.Name) else origin
            if clock(origin) == timer:
                return field
    return None


def checks_expiration(stmt, remaining):
    if (
        not isinstance(stmt, ast.If)
        or stmt.orelse
        or len(stmt.body) != 1
        or not isinstance(stmt.body[0], (ast.Raise, ast.Return, ast.Break))
        or not isinstance(check := stmt.test, ast.Compare)
        or len(check.ops) != 1
        or not isinstance(check.ops[0], ast.LtE)
    ):
        return False
    (limit,) = check.comparators
    return (
        dotted(check.left) == remaining
        and isinstance(limit, ast.Constant)
        and type(limit.value) is int
        and limit.value == 0
    )


def timed_attempt(statements, remaining, imported_call):
    stmt, *tail = statements
    item = stmt.body[0] if isinstance(stmt, ast.Try) else stmt
    if isinstance(item, ast.Return):
        # A returning attempt repeats only if a handler feeds the next iteration.
        if not isinstance(stmt, ast.Try) or not any(
            isinstance(handler.body[-1], ast.Continue) for handler in stmt.handlers
        ):
            return False
    elif any(
        isinstance(next_stmt, (ast.Break, ast.Return, ast.Raise)) for next_stmt in tail
    ):
        return False
    if not isinstance(item, (ast.Return, ast.Expr, ast.Assign, ast.AnnAssign)):
        return False
    awaited = item.value
    if not isinstance(awaited, ast.Await) or not isinstance(
        call := awaited.value, ast.Call
    ):
        return False
    if (
        not imported_call(call, "asyncio.wait_for")
        or not call.args
        or not isinstance(call.args[0], ast.Call)
    ):
        return False
    if len(call.args) == 2 and not call.keywords:
        return dotted(call.args[1]) == remaining
    return (
        len(call.args) == len(call.keywords) == 1
        and call.keywords[0].arg == "timeout"
        and dotted(call.keywords[0].value) == remaining
    )


def elapsed_option_group(source, owner, field):
    """Bind a declared field to remaining time passed to an attempt in the loop."""
    _, owner_stable, _ = bindings(owner, source.path)
    fields = {
        stmt.target.id: stmt
        for stmt in owner.body
        if isinstance(stmt, ast.AnnAssign)
        and isinstance(stmt.target, ast.Name)
        and stmt.target.id in owner_stable
        and (field is None or stmt.target.id == field)
    }
    if not fields:
        return []
    imports, module_stable, _ = bindings(source.tree, source.path)
    if owner.name not in module_stable:
        return []
    matches = []
    for fn in source.tree.body:
        if (
            not isinstance(fn, ast.AsyncFunctionDef)
            or fn.name not in module_stable
            or fn.decorator_list
        ):
            continue
        _, stable, local = bindings(fn, source.path)
        receivers = {
            arg.arg
            for arg in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)
            if arg.arg in stable and dotted(arg.annotation) == owner.name
        }
        if not receivers:
            continue

        def imported_call(call, expected):
            if not isinstance(call, ast.Call):
                return False
            head, separator, tail = dotted(call.func).partition(".")
            return (
                head not in local
                and imports.get(head, "") + separator + tail == expected
            )

        def clock(call):
            if isinstance(call, ast.Call) and not (call.args or call.keywords):
                return next(
                    (
                        target
                        for target in ("time.monotonic", "time.perf_counter")
                        if imported_call(call, target)
                    ),
                    None,
                )
            return None

        initial = {}
        for statement in fn.body:
            if isinstance(statement, (ast.Return, ast.Raise)):
                break
            name, value = assignment(statement, stable)
            if name:
                initial[name] = value
            if (
                not isinstance(statement, (ast.While, ast.For))
                or len(statement.body) < 3
            ):
                continue
            remaining, value = assignment(statement.body[0], stable)
            if not remaining:
                continue
            option = remaining_field(value, initial, clock)
            if not (
                isinstance(option, ast.Attribute)
                and isinstance(option.value, ast.Name)
                and option.value.id in receivers
                and option.attr in fields
            ):
                continue
            if checks_expiration(statement.body[1], remaining) and timed_attempt(
                statement.body[2:], remaining, imported_call
            ):
                matches.append(
                    [
                        (owner.name + "." + option.attr, source, fields[option.attr]),
                        (fn.name, source, fn),
                    ]
                )
    return matches[0] if len(matches) == 1 else []
