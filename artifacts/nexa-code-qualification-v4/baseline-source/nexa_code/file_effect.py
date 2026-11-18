"""Find a tested file write through a direct imported call."""

import ast
import os
import re

from .pairing import bindings, dotted, local_nodes, tokens
from .receivers import shortlisted_tests


def literal_path(node):
    if (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div)
            and isinstance(node.left, ast.Name) and isinstance(node.right, ast.Constant)
            and isinstance(node.right.value, str)):
        return node.left.id, node.right.value
    return None


def file_writes(fn, argument, filename):
    """Recognize direct writes to the argument, optionally normalized by Path."""
    stores = [node for node in local_nodes(fn) if isinstance(node, ast.Name)
              and node.id == argument and isinstance(node.ctx, (ast.Store, ast.Del))]
    normalization = [stmt.targets[0] for stmt in fn.body if isinstance(stmt, ast.Assign)
                     and len(stmt.targets) == 1 and ast.unparse(stmt) == f"{argument} = Path({argument})"]
    if stores and (len(stores) != 1 or stores != normalization):
        return
    for stmt in fn.body:
        if isinstance(stmt, ast.With) and len(stmt.items) == 1:
            call = stmt.items[0].context_expr
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                    and call.func.attr == "open" and literal_path(call.func.value) == (argument, filename)
                    and call.args and isinstance(call.args[0], ast.Constant) and call.args[0].value == "w"
                    and isinstance(stmt.items[0].optional_vars, ast.Name)
                    and len(stmt.body) == 1
                    and any(isinstance(inner, ast.Expr) and isinstance(inner.value, ast.Call)
                            and dotted(inner.value.func) == "json.dump"
                            and len(inner.value.args) >= 2
                            and dotted(inner.value.args[1]) == stmt.items[0].optional_vars.id
                            for inner in stmt.body)):
                yield stmt.lineno


def file_effect_candidates(sources, query, lookup):
    request = re.search(r"\bwhich (?:regression|test) (?:checks?|verifies?) (?:the |a )?([a-z][a-z0-9_ -]{0,45}) file exists\b",
                        query, re.I)
    if not request or not re.search(r"\b(?:creat\w*|writ\w*|sav\w*)\b", query, re.I):
        return None
    subject = tokens(request[1])
    if not subject:
        return None
    focus = " AND ".join(f'"{word}"' for word in sorted(subject))
    tests = lookup(f'path : tests AND body : ({focus} AND ("is file" OR "exists"))', 8)
    matches = set()
    for path, src, test in shortlisted_tests(sources, tests, limit=8):
        local = bindings(test, path)[2]
        for i, assertion in enumerate(test.body):
            check = assertion.test if isinstance(assertion, ast.Assert) else None
            if not (isinstance(check, ast.Call) and not check.args and not check.keywords
                    and isinstance(check.func, ast.Attribute) and check.func.attr in {"is_file", "exists"}):
                continue
            target = literal_path(check.func.value)
            if not target or not subject <= tokens(target[1]):
                continue
            root, filename = target
            if root != "tmp_path" or root not in {arg.arg for arg in test.args.args} or root not in bindings(test, path)[1]:
                continue
            for stmt in test.body[:i]:
                call = stmt.value if isinstance(stmt, (ast.Assign, ast.Expr)) else None
                if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id in local:
                    continue
                imported = src[3].get(call.func.id)
                if not imported:
                    continue
                positions = [index for index, arg in enumerate(call.args) if dotted(arg) == root]
                if len(positions) != 1 or any(isinstance(arg, ast.Starred) for arg in call.args):
                    continue
                resolved = sources.resolve(imported)
                if not resolved:
                    continue
                impl, oid, lines, fn = resolved
                data = sources.load(impl)
                if (data[3].get("Path") != "pathlib.Path" or data[3].get("json") != "json"
                        or {"Path", "json"} & bindings(fn, impl)[2]):
                    continue
                parameters = [*fn.args.posonlyargs, *fn.args.args]
                if positions[0] >= len(parameters):
                    continue
                for line in file_writes(fn, parameters[positions[0]].arg, filename):
                    anchor = assertion.lineno
                    matches.add(((os.fsencode(path), src[0], "text", test.name, anchor, anchor, src[1][anchor - 1]),
                                 (os.fsencode(impl), oid, "text", fn.name, line, line, lines[line - 1])))
    return next(iter(matches)) if len(matches) == 1 else None
