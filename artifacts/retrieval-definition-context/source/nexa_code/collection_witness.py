"""Executable witnesses for returning one or all values of a keyed collection."""

import ast
import re

from .pairing import dotted
from .receivers import assigned_value


_FIRST = re.compile(
    r"\bfirst\b[^;?.]{0,64}\b(?:values?|matches?|items?|entr(?:y|ies)|occurrences?)\b", re.I,
)
_COLLAPSE = re.compile(r"\b(?:collaps\w*|deduplicat\w*|discard\w*)\b[^;?.]{0,48}\b(?:duplicates?|repeated)\b", re.I)
_ALL = re.compile(r"\b(?:all|every)\b[^;?.]{0,48}\b(?:values?|matches?|items?|entr(?:y|ies)|occurrences?)\b", re.I)
_KEYED = re.compile(r"\b(?:keys?|headers?|named|(?:that|same|by|per)\s+name|query\s+(?:param\w*|arguments?))\b", re.I)


def cardinality_request(part):
    if not _KEYED.search(part):
        return None
    first, all_values = bool(_FIRST.search(part)), bool(_ALL.search(part))
    if not all_values and re.search(r"\b(?:join|concatenat)\w*\b", part, re.I):
        return "join"
    if not all_values and _COLLAPSE.search(part):
        return "collapse"
    if first != all_values:
        return "first" if first else "all"
    return None


def statements(body):
    for stmt in body:
        yield stmt
        if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            break


def is_key_lookup(value, keys):
    if isinstance(value, ast.Subscript):
        return key_reference(value.slice, keys) and isinstance(value.value, (ast.Name, ast.Attribute))
    return (
        isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
        and value.func.attr == "get" and bool(value.args) and key_reference(value.args[0], keys)
        and isinstance(value.func.value, (ast.Name, ast.Attribute))
    )


def key_reference(expr, keys):
    return any(isinstance(node, ast.Name) and node.id in keys for node in ast.walk(expr))


def zero_index(expr):
    return (isinstance(expr, ast.Subscript) and isinstance(expr.slice, ast.Constant)
            and type(expr.slice.value) is int and expr.slice.value == 0)


def keyed_iteration(loop, keys):
    if not isinstance(loop.target, (ast.Tuple, ast.List)) or len(loop.target.elts) != 2:
        return ()
    left, right = loop.target.elts
    if isinstance(left, ast.Name) and isinstance(right, ast.Name) and left.id not in keys:
        return left.id, right.id
    return ()


def normalized_name(expr):
    while (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute)
           and expr.func.attr in {"lower", "casefold", "encode"} and not expr.keywords
           and all(isinstance(arg, ast.Constant) for arg in expr.args)):
        expr = expr.func.value
    return expr.id if isinstance(expr, ast.Name) else None


def is_key_filter(expr, pair_key, params):
    return (isinstance(expr, ast.Compare) and len(expr.ops) == 1 and isinstance(expr.ops[0], ast.Eq)
            and ((normalized_name(expr.left) == pair_key and normalized_name(expr.comparators[0]) in params)
                 or (normalized_name(expr.comparators[0]) == pair_key and normalized_name(expr.left) in params)))


def returned_expression(stmt, fn, path):
    value = stmt.value
    if isinstance(value, ast.Name):
        value = assigned_value(fn, value.id, stmt.lineno, path) or value
    if (isinstance(value, ast.Call) and not value.args and not value.keywords
            and isinstance(value.func, ast.Attribute) and value.func.attr == "items"):
        value = value.func.value
    return value


def indexed_pair_value(node, pair, index):
    return (isinstance(node, ast.Subscript) and dotted(node.value) == pair
            and isinstance(node.slice, ast.Constant) and type(node.slice.value) is int
            and node.slice.value == index)


def indexed_comprehension(value, generator, keys):
    if not isinstance(generator.target, ast.Name) or generator.target.id in keys:
        return False
    pair = generator.target.id
    test, = generator.ifs
    if (not isinstance(test, ast.Compare) or len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq)
            or not indexed_pair_value(value.elt, pair, 1)):
        return False
    for label, param in ((test.left, test.comparators[0]), (test.comparators[0], test.left)):
        if isinstance(label, ast.Call) and not label.args and not label.keywords and isinstance(label.func, ast.Attribute):
            if label.func.attr in {"lower", "casefold"}:
                label = label.func.value
        if indexed_pair_value(label, pair, 0) and normalized_name(param) in keys:
            return True
    return False


def keyed_payload_slice(value, fn, path, keys, owner, prior=()):
    """Check a tail slice against a committed key-first assignment on the same field."""
    if (not isinstance(value, ast.Subscript) or not isinstance(value.slice, ast.Slice)
            or not isinstance(value.slice.lower, ast.Constant) or type(value.slice.lower.value) is not int
            or value.slice.lower.value != 1 or value.slice.upper is not None or value.slice.step is not None):
        return False
    lookup = value.value
    if isinstance(lookup, ast.Name):
        matches = [stmt.value for stmt in prior if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                   and dotted(stmt.targets[0]) == lookup.id]
        lookup = matches[0] if len(matches) == 1 else assigned_value(fn, lookup.id, value.lineno, path)
    if not isinstance(lookup, ast.Subscript) or not is_key_lookup(lookup, keys):
        return False
    field = dotted(lookup.value)
    if not field.startswith("self.") or not isinstance(owner, ast.ClassDef):
        return False
    for method in owner.body:
        if not isinstance(method, ast.FunctionDef):
            continue
        params = {arg.arg for arg in (*method.args.posonlyargs, *method.args.args)} - {"self"}
        for stmt in statements(method.body):
            if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1 or not isinstance(stmt.value, ast.List):
                continue
            target = stmt.targets[0]
            if not isinstance(target, ast.Subscript) or dotted(target.value) != field:
                continue
            if len(stmt.value.elts) < 2:
                continue
            key = normalized_name(target.slice)
            if key in params and normalized_name(stmt.value.elts[0]) == key:
                return True
    return False


def collection_cardinality(fn, path, owner=None, *, requested=()):
    """Identify observable return shapes without executing candidate code."""
    args = (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)
    keys = {a.arg for a in args} - {"self", "cls"}
    top = tuple(statements(fn.body))
    # Only one unambiguous assignment can carry a normalized input name.
    locals_written = [n.id for n in ast.walk(fn)
                      if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
    for stmt in top:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            name = stmt.targets[0].id
            if locals_written.count(name) == 1 and normalized_name(stmt.value) in keys:
                keys.add(name)
    returned = [s for s in top if isinstance(s, ast.Return)]
    result = set()
    for stmt in returned:
        value = returned_expression(stmt, fn, path)
        if zero_index(value) and is_key_lookup(value.value, keys):
            result.add("first")
        if isinstance(value, ast.DictComp) and len(value.generators) == 1 and zero_index(value.value):
            pair = keyed_iteration(value.generators[0], set())
            if pair and dotted(value.key) == pair[0] and dotted(value.value.value) == pair[1]:
                result.add("collapse")
        if isinstance(value, ast.ListComp) and len(value.generators) == 1:
            generator = value.generators[0]
            pair = keyed_iteration(generator, keys)
            if not generator.is_async and len(generator.ifs) == 1 and (
                (pair and is_key_filter(generator.ifs[0], pair[0], keys) and key_reference(value.elt, {pair[1]}))
                or indexed_comprehension(value, generator, keys)
            ):
                result.add("all")
        if isinstance(value, ast.Call) and dotted(value.func) in {"list", "tuple"} and len(value.args) == 1:
            if is_key_lookup(value.args[0], keys):
                result.add("all")
        if ("join" in requested and isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
                and isinstance(value.func.value, ast.Constant) and type(value.func.value.value) is str
                and value.func.attr == "join" and len(value.args) == 1 and not value.keywords):
            if keyed_payload_slice(value.args[0], fn, path, keys, owner) or is_key_lookup(value.args[0], keys):
                result.add("join")
        if "all" in requested and keyed_payload_slice(value, fn, path, keys, owner):
            result.add("all")
    if "all" in requested:
        for block in top:
            if not isinstance(block, ast.Try) or block.finalbody:
                continue
            for stmt in statements(block.orelse):
                if isinstance(stmt, ast.Return) and keyed_payload_slice(stmt.value, fn, path, keys, owner, block.body):
                    result.add("all")
    for loop in top:
        if not isinstance(loop, ast.For) or not (pair := keyed_iteration(loop, keys)):
            continue
        pair_key, pair_value = pair
        for branch in statements(loop.body):
            if not isinstance(branch, ast.If) or not is_key_filter(branch.test, pair_key, keys):
                continue
            for action in statements(branch.body):
                if isinstance(action, ast.Return) and action.value and key_reference(action.value, {pair_value}):
                    result.add("first")
                if not isinstance(action, ast.Expr) or not isinstance(call := action.value, ast.Call):
                    continue
                if (not isinstance(call.func, ast.Attribute) or call.func.attr != "append"
                        or len(call.args) != 1 or not key_reference(call.args[0], {pair_value})):
                    continue
                accumulator = dotted(call.func.value)
                if (accumulator and isinstance(initial := assigned_value(fn, accumulator, loop.lineno, path), ast.List)
                        and not initial.elts and any(
                    ret.lineno > loop.end_lineno and ret.value is not None
                    and dotted(ret.value) == accumulator for ret in returned
                )):
                    result.add("all")
    return result
