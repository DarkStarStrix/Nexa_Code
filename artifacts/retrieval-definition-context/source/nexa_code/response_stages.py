"""Select independent committed evidence for constructing and limiting a response."""
import ast
import os
import re

from .extract import direct_definitions, words
from .navigation import Stop, target_for_call
from .pairing import bindings, dotted
from .receivers import replaced_method
from .retrieval import ranked_candidates, revision_snapshot

_SECOND_REQUEST = re.compile(r"\band\s+(?=(?:how|what|where)\b)", re.I)


def response_stages_request(question):
    parts = _SECOND_REQUEST.split(question)
    if len(parts) != 2:
        return False
    excerpt, budget = map(lambda part: set(words(part)), parts)
    return (bool({"line", "excerpt"} & excerpt) and bool({"decode", "decoding"} & excerpt)
            and bool({"byte", "bytes"} & budget) and bool({"limit", "budget"} & budget)
            and bool({"response", "result", "output"} & budget))


def _map_entries(node):
    if isinstance(node, ast.Dict):
        return {key.value: value for key, value in zip(node.keys, node.values, strict=True)
                if isinstance(key, ast.Constant) and type(key.value) is str}
    if isinstance(node, ast.Call) and dotted(node.func) == "dict" and not node.args:
        return {kw.arg: kw.value for kw in node.keywords if kw.arg}
    return {}


def _assignment(statement):
    if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
        return dotted(statement.targets[0]), statement.value
    return "", None


def _decode(statement, raw, *, fallback):
    name, value = _assignment(statement)
    if (not name or not isinstance(value, ast.Call) or dotted(value.func) != raw + ".decode"
            or value.keywords or len(value.args) > 1):
        return ""
    if fallback and (not value.args or not isinstance(value.args[0], ast.Constant)
                     or type(value.args[0].value) is not str):
        return ""
    return name


def _excerpt(node):
    body = node.body[int(ast.get_docstring(node) is not None):]
    if len(body) != 3 or not isinstance(final := body[-1], ast.Return):
        return False
    raw, expr = _assignment(body[0])
    if (not raw or not isinstance(expr, ast.Call) or not isinstance(expr.func, ast.Attribute)
            or expr.func.attr != "join" or not isinstance(separator := expr.func.value, ast.Constant)
            or separator.value not in {b"\n", b"\r\n"} or len(expr.args) != 1 or expr.keywords
            or not isinstance(lines := expr.args[0], ast.Subscript) or not isinstance(lines.slice, ast.Slice)
            or lines.slice.lower is None or lines.slice.upper is None):
        return False
    decode = body[1]
    if (not isinstance(decode, ast.Try) or len(decode.body) != 1 or len(decode.handlers) != 1
            or decode.orelse or decode.finalbody):
        return False
    handler, = decode.handlers
    if dotted(handler.type) != "UnicodeDecodeError" or len(handler.body) != 1:
        return False
    text = _decode(decode.body[0], raw, fallback=False)
    fields = _map_entries(final.value)
    if (not text or text != _decode(handler.body[0], raw, fallback=True)
            or dotted(fields.get("text")) != text or not {"start_line", "end_line"} <= fields.keys()
            or ast.dump(lines.slice.upper) != ast.dump(fields["end_line"])):
        return False
    start = lines.slice.lower
    if (isinstance(start, ast.BinOp) and isinstance(start.op, ast.Sub)
            and isinstance(start.right, ast.Constant) and type(start.right.value) is int and start.right.value == 1):
        start = start.left
    return ast.dump(start) == ast.dump(fields["start_line"])


def _budget(node):
    body = node.body[int(ast.get_docstring(node) is not None):]
    if len(body) != 3 or not isinstance(final := body[-1], ast.Return):
        return False
    result, initial = _assignment(body[0])
    if not result or dotted(final.value) != result or "excerpts" not in _map_entries(initial):
        return False
    guard = body[1]
    if (not isinstance(guard, ast.If) or guard.orelse or len(guard.body) < 2
            or not isinstance(check := guard.test, ast.Compare) or len(check.ops) != 1
            or not isinstance(check.ops[0], ast.Gt) or not isinstance(size := check.left, ast.Call)
            or len(size.args) != 1 or size.keywords or dotted(size.args[0]) != result
            or not {"length", "size", "bytes", "byte"} & set(words(dotted(size.func)))
            or not {"limit", "budget", "bytes", "byte"} & set(words(dotted(check.comparators[0])))):
        return False
    preceding = [_assignment(item) for item in guard.body[:-2]]
    if any(not name or "." in name or name == result for name, _ in preceding):
        return False
    target, fallback = _assignment(guard.body[-2])
    fields = _map_entries(fallback)
    status, excerpts = fields.get("status"), fields.get("excerpts")
    if (target != result or not isinstance(status, ast.Constant) or type(status.value) is not str
            or not {"limit", "budget", "oversize", "large"} & set(words(status.value))
            or not isinstance(excerpts, (ast.List, ast.Tuple)) or excerpts.elts):
        return False
    oversized = guard.body[-1]
    if (isinstance(oversized, ast.If) and not oversized.orelse
            and ast.dump(oversized.test) == ast.dump(check) and len(oversized.body) == 1
            and isinstance(oversized.body[0], ast.Raise)):
        return size
    return False


def _serialized_size(query, source, call):
    try:
        origin, target = target_for_call(query, source, call, cite_bindings=False)
    except Stop:
        return False
    if (not isinstance(target, ast.FunctionDef) or target.decorator_list or not target.body
            or "len" in bindings(origin.tree, origin.path)[2] | bindings(target, origin.path)[2]):
        return False
    final = target.body[-1]
    return bool(
        isinstance(final, ast.Return) and isinstance(length := final.value, ast.Call)
        and dotted(length.func) == "len" and not length.keywords and len(length.args) == 1
        and isinstance(encoded := length.args[0], ast.Call) and isinstance(encoded.func, ast.Attribute)
        and encoded.func.attr == "encode"
    )


def _direct_candidate(source, name, node):
    if not isinstance(node, ast.FunctionDef) or node.decorator_list:
        return False
    owner_name, _, _ = name.rpartition(".")
    owner = direct_definitions(source.tree).get(owner_name) if owner_name else source.tree
    if not isinstance(owner, (ast.Module, ast.ClassDef)) or node not in owner.body:
        return False
    _, module_stable, module_names = bindings(source.tree, source.path)
    if owner_name and (owner not in source.tree.body or owner.name not in module_stable
                       or replaced_method(source.tree, node.name, float("inf"), owner.name)):
        return False
    return (node.name in bindings(owner, source.path)[1]
            and not {"dict", "UnicodeDecodeError"} & (module_names | bindings(node, source.path)[2]))


def response_stages_group(query):
    entries = []
    for pattern, witness in [
        ('body : ("decode" AND "start_line" AND "end_line")', _excerpt),
        ('body : ("excerpts" AND "limit" AND "budget")', _budget),
    ]:
        with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
            rows = ranked_candidates(db, params, pattern, 17, role="implementation",
                                     unique_symbols=True, include_body=False)
        if not rows or len(rows) > 16:
            return ()
        query.prepare(os.fsdecode(row[0]) for row in rows)
        matches = []
        for raw, blob, _, name, *_ in rows:
            source = query.load(os.fsdecode(raw))
            if source is None or source.tree is None or source.entry.oid != blob:
                return ()
            node = direct_definitions(source.tree).get(name)
            if not _direct_candidate(source, name, node) or not (found := witness(node)):
                continue
            if witness is _budget and not _serialized_size(query, source, found):
                continue
            matches.append((name, source, node))
        if len(matches) != 1:
            return ()
        entries.extend(matches)
    return tuple(entries)
