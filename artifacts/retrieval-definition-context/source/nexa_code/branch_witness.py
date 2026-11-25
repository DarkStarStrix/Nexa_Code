"""Verify requests about two ways a flag changes one collection."""

import ast
import re

from .collection_witness import statements
from .extract import direct_definitions
from .pairing import bindings, dotted


_CHOICE = re.compile(
    r"\b(?:decid\w*|choos\w*|switch\w*)\s+between\s+(?P<left>[^?;]+?)"
    r"\s+(?:and|or)\s+(?P<right>[^?;]+)", re.I,
)
_FLAG = re.compile(r'\b[`"]?(?P<name>[a-zA-Z_]\w*)[`"]?\s+(?:flag|switch|option)\b', re.I)


def branch_request(question):
    choice = _CHOICE.search(question)
    if not choice or not (flag := _FLAG.search(question[:choice.start()])):
        return None
    arms = [
        "append" if re.search(r"\bappend\w*\b", arm, re.I)
        else "combine" if re.search(r"\b(?:merg\w*|combin\w*|concatenat\w*|join\w*)\b", arm, re.I)
        else None
        for arm in choice.groups()
    ]
    return flag["name"].lower() if set(arms) == {"append", "combine"} else None


def writes(body):
    """Record a direct append or a concatenation assigned back into an element."""
    for stmt in statements(body):
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            call = stmt.value
            if isinstance(call.func, ast.Attribute) and call.func.attr == "append" and len(call.args) == 1:
                yield "append", dotted(call.func.value), ast.dump(call.args[0])
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            continue
        target = stmt.targets[0]
        if not isinstance(target, ast.Subscript):
            continue
        previous = ast.Subscript(value=target.value, slice=target.slice, ctx=ast.Load())
        expected = ast.dump(previous)
        value = stmt.value
        if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add):
            prefix = value.left
            if isinstance(prefix, ast.BinOp) and isinstance(prefix.op, ast.Add):
                if isinstance(prefix.right, ast.Constant) and isinstance(prefix.right.value, str):
                    prefix = prefix.left
            if ast.dump(prefix) == expected:
                yield "combine", dotted(target.value), ast.dump(value.right)


def guarded_collection_write(node, flag):
    args = (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
    if flag not in {arg.arg for arg in args}:
        return False
    stack = [node.body]
    while stack:
        for stmt in statements(stack.pop()):
            if not isinstance(stmt, ast.If) or isinstance(stmt.test, ast.Constant):
                continue
            test = stmt.test.operand if isinstance(stmt.test, ast.UnaryOp) and isinstance(stmt.test.op, ast.Not) else stmt.test
            if isinstance(test, ast.Name) and test.id == flag:
                left = tuple(writes(stmt.body))
                right = tuple(writes(stmt.orelse))
                if any({a, b} == {"append", "combine"} and receiver and (receiver, value) == (other, incoming)
                       for a, receiver, value in left for b, other, incoming in right):
                    return True
            stack.extend((stmt.body, stmt.orelse))
    return False


_CASE_VALUE = re.compile(r"\b(?P<field>[A-Za-z_]\w*)\s*=(?!=)\s*(?P<value>-?\d{1,10})(?![\w.])")
_CONTRAST = re.compile(r"\b(?:differ\w*|versus|vs|compar(?:e|es|ed|ing))\b", re.I)


def input_contrast_request(question):
    """Recognize an explicit comparison between two integer cases for one input."""
    if not _CONTRAST.search(question):
        return None
    samples = [(m["field"], int(m["value"])) for m in _CASE_VALUE.finditer(question)]
    if len(samples) != 2 or samples[0][0] != samples[1][0] or samples[0][1] == samples[1][1]:
        return None
    return samples[0][0], samples[0][1], samples[1][1]


def _case_test(test, field, value, allow_type_guard):
    if (allow_type_guard and isinstance(test, ast.Call) and dotted(test.func) == "isinstance"
            and not test.keywords and len(test.args) == 2
            and [dotted(item) for item in test.args] == [field, "int"]):
        return True, False
    if not isinstance(test, ast.Compare) or len(test.ops) != 1 or dotted(test.left) != field:
        return None, False
    operand, = test.comparators
    if not isinstance(operand, ast.Constant) or type(operand.value) is not int:
        return None, False
    match test.ops[0]:
        case ast.Eq():
            return value == operand.value, True
        case ast.NotEq():
            return value != operand.value, True
        case ast.Lt():
            return value < operand.value, True
        case ast.LtE():
            return value <= operand.value, True
        case ast.Gt():
            return value > operand.value, True
        case ast.GtE():
            return value >= operand.value, True
    return None, False


def _case_return(node, field, value, stable, allow_type_guard):
    parameters = {arg.arg for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)}
    # A matching parameter or a single named lookup binds the symbolic input.
    bound = field in parameters and field in stable
    compared = False
    pending = list(reversed(node.body))
    while pending:
        stmt = pending.pop()
        if isinstance(stmt, ast.Return):
            if not bound or not isinstance(stmt.value, ast.Constant):
                return None
            return ast.dump(stmt.value), compared
        if isinstance(stmt, ast.If):
            decision, numeric = _case_test(stmt.test, field, value, allow_type_guard) if bound else (None, False)
            if decision is not None:
                compared |= numeric
                pending.extend(reversed(stmt.body if decision else stmt.orelse))
                continue
            # An independent early return can preempt these cases. Retain its
            # guard in the cited function and verify the paths below it.
            if (not stmt.orelse and len(stmt.body) == 1 and isinstance(stmt.body[0], ast.Return)
                    and not any(isinstance(n, ast.Name) and n.id == field for n in ast.walk(stmt.test))):
                continue
            return None
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            if stmt.targets[0].id != field:
                continue
            call = stmt.value
            if (bound or field not in stable or not isinstance(call, ast.Call)
                    or not isinstance(call.func, ast.Attribute) or call.func.attr != "get"
                    or dotted(call.func.value) not in stable & parameters
                    or call.keywords or len(call.args) != 1
                    or not isinstance(call.args[0], ast.Constant) or call.args[0].value != field):
                return None
            bound = True
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
            continue
        return None
    return None


def input_contrast_group(ranked, plan):
    """Select a unique admitted function with distinct return paths for both cases."""
    field, first, second = plan
    group = []
    for (path, name), (_, source, node, _, _) in ranked:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or node.decorator_list:
            continue
        owner_name, _, _ = name.rpartition(".")
        owner = direct_definitions(source.tree).get(owner_name) if owner_name else source.tree
        if not isinstance(owner, (ast.Module, ast.ClassDef)) or node not in owner.body:
            continue
        _, stable, local_names = bindings(node, source.path)
        if field not in stable:
            continue
        _, module_stable, module_names = bindings(source.tree, source.path)
        if (node.name not in bindings(owner, source.path)[1]
                or owner_name and (owner not in source.tree.body or owner.name not in module_stable)):
            continue
        builtin_guard = not {"isinstance", "int"} & (local_names | module_names)
        left = _case_return(node, field, first, stable, builtin_guard)
        right = _case_return(node, field, second, stable, builtin_guard)
        if not (left and right and (left[1] or right[1]) and left[0] != right[0]):
            continue
        group.append((name, source, node))
        if len(group) > 1:
            return ()
    return tuple(group)
