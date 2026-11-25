"""Locate an input line limit and a test that supplies a line at that limit."""

import ast
import os
import re

from .pairing import bindings, dotted
from .receivers import replaced_method, shortlisted_tests


def positive_integer(node):
    if isinstance(node, ast.Constant) and type(node.value) is int and 0 < node.value <= 2**30:
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        left, right = positive_integer(node.left), positive_integer(node.right)
        if left and right and left * right <= 2**30:
            return left * right
    return None


def repeated_bytes(node):
    if isinstance(node, ast.Constant) and type(node.value) is bytes and b"\n" not in node.value:
        return len(node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        length, count = repeated_bytes(node.left), positive_integer(node.right)
        if length and count and length * count <= 2**30:
            return length * count
    return None


def matching_guard(fn, size, diagnostic):
    if not fn.args.args:
        return None
    response = fn.args.args[0].arg
    for loop in fn.body:
        if not (isinstance(loop, ast.While) and isinstance(loop.test, ast.NamedExpr)
                and isinstance(loop.test.target, ast.Name) and isinstance(loop.test.value, ast.Call)):
            continue
        reader = loop.test.value
        if (dotted(reader.func) != f"{response}.readline" or len(reader.args) != 1
                or reader.keywords or positive_integer(reader.args[0]) != size):
            continue
        line = loop.test.target.id
        for guard in loop.body[:2]:
            if not (isinstance(guard, ast.If) and len(guard.body) == 1 and isinstance(guard.body[0], ast.Raise)):
                continue
            condition = guard.test
            terms = condition.values if isinstance(condition, ast.BoolOp) and isinstance(condition.op, ast.Or) else [condition]
            for term in terms:
                if (isinstance(term, ast.Compare) and len(term.ops) == 1 and isinstance(term.ops[0], ast.GtE)
                        and ast.unparse(term.left) == f"len({line})" and positive_integer(term.comparators[0]) == size):
                    error = guard.body[0].exc
                    if (isinstance(error, ast.Call) and dotted(error.func) == "ValueError" and len(error.args) == 1
                            and isinstance(error.args[0], ast.Constant) and isinstance(error.args[0].value, str)
                            and diagnostic in error.args[0].value):
                        return guard.body[0].lineno
    return None


def line_limit_candidates(sources, query, lookup):
    if not (
        re.search(r"\b(?:oversized|size limit)\b", query, re.I)
        and re.search(r"\b(?:response|stream)\b", query, re.I)
        and re.search(r"\bline\b", query, re.I)
        and re.search(r"\b(?:test|regression)\b", query, re.I)
    ):
        return None
    rows = lookup('path : tests AND body : ("size limit" AND bytesio)', 8)
    matches = set()
    for path, src, test in shortlisted_tests(sources, rows, limit=8):
        local = bindings(test, path)[2]
        if src[3].get("pytest") != "pytest" or "pytest" in local or "ValueError" in (local | src[5]):
            continue
        for block in test.body:
            if not (isinstance(block, ast.With) and len(block.items) == len(block.body) == 1
                    and isinstance(block.body[0], ast.Expr)):
                continue
            ctx, call = block.items[0].context_expr, block.body[0].value
            if not (isinstance(ctx, ast.Call) and dotted(ctx.func) == "pytest.raises"
                    and len(ctx.args) == len(ctx.keywords) == 1 and dotted(ctx.args[0]) == "ValueError"
                    and ctx.keywords[0].arg == "match" and isinstance(ctx.keywords[0].value, ast.Constant)
                    and ctx.keywords[0].value.value == "size limit"
                    and isinstance(call, ast.Call) and call.args
                    and isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name)):
                continue
            alias = call.func.value.id
            imported = src[3].get(alias)
            if not imported or alias in local or replaced_method(test, call.func.attr, call.lineno, alias):
                continue
            buf = call.args[0]
            if not (isinstance(buf, ast.Call) and len(buf.args) == 1 and not buf.keywords
                    and isinstance(buf.func, ast.Attribute) and buf.func.attr == "BytesIO"
                    and src[3].get(dotted(buf.func.value)) == "io" and dotted(buf.func.value) not in local):
                continue
            size = repeated_bytes(buf.args[0])
            resolved = sources.resolve(f"{imported}.{call.func.attr}") if size else None
            if not resolved:
                continue
            impl, oid, lines, fn = resolved
            data = sources.load(impl)
            if {"ValueError", "len"} & (bindings(fn, impl)[2] | data[5]):
                continue
            guard = matching_guard(fn, size, "size limit")
            if guard:
                line = call.lineno
                matches.add(((os.fsencode(path), src[0], "text", test.name, line, line, src[1][line - 1]),
                             (os.fsencode(impl), oid, "text", fn.name, guard, guard, lines[guard - 1])))
    return next(iter(matches)) if len(matches) == 1 else None
