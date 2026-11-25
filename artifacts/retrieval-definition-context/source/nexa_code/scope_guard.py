"""Find a committed lexical scope check before a requested file operation."""
import ast
import os
import re

from .extract import direct_definitions, words
from .pairing import bindings, dotted, local_nodes
from .receivers import replaced_method
from .retrieval import ranked_candidates, revision_snapshot

_REQUEST = re.compile(
    r"\s*(?:what|which\s+(?:check|guard|predicate))\s+(?:guards?|prevents?|protects?)\s+"
    r"(?P<operation>[^?,;]+?)\s+(?:against|from)\s+(?:crossing|escaping|leaving)\s+"
    r"(?:the\s+)?(?:requested\s+|configured\s+)?(?P<boundary>scope|root|directory)[?.]?\s*",
    re.I,
)


def scope_guard_request(question):
    if match := _REQUEST.fullmatch(question):
        return frozenset(words(match["operation"])), match["boundary"].lower()
    return None


def _lexical_scope_guard(node, path, boundary, parameters, receiver):
    if (not isinstance(node, ast.BoolOp) or not isinstance(node.op, ast.And)
            or len(node.values) != 2):
        return False
    scope, exclusion = node.values
    name = dotted(scope)
    if (not name or (name not in parameters and
                     not (receiver and name.startswith(receiver + ".")))
            or boundary not in words(name.rsplit(".", 1)[-1])):
        return False
    if (not isinstance(exclusion, ast.UnaryOp) or not isinstance(exclusion.op, ast.Not)
            or not isinstance(call := exclusion.operand, ast.Call)
            or dotted(call.func) != path + ".startswith"
            or len(call.args) != 1 or call.keywords):
        return False
    prefix, = call.args
    return (isinstance(prefix, ast.BinOp) and isinstance(prefix.op, ast.Add)
            and dotted(prefix.left) == name and isinstance(prefix.right, ast.Constant)
            and prefix.right.value == "/")


def _scope_guard_on_operation(source, name, method, plan):
    operation, boundary = plan
    if (not isinstance(method, ast.FunctionDef) or method.decorator_list
            or not operation & set(words(method.name))):
        return False
    owner_name, _, _ = name.rpartition(".")
    owner = direct_definitions(source.tree).get(owner_name) if owner_name else source.tree
    if not isinstance(owner, (ast.ClassDef, ast.Module)) or method not in owner.body:
        return False
    if method.name not in bindings(owner, source.path)[1]:
        return False
    receivers = method.args.posonlyargs + method.args.args
    receiver = receivers[0].arg if owner_name and receivers else ""
    if owner_name and (owner not in source.tree.body or owner.name not in bindings(source.tree, source.path)[1]
                       or replaced_method(source.tree, method.name, float("inf"), owner_name)):
        return False
    parameters = {arg.arg for arg in (*receivers, *method.args.kwonlyargs)} & bindings(method, source.path)[1]
    body = method.body[int(ast.get_docstring(method) is not None):]
    if len(body) < 2 or not isinstance(guard := body[0], ast.If) or guard.orelse or len(guard.body) != 1:
        return False
    denial, = guard.body
    if not (isinstance(denial, ast.Raise) or isinstance(denial, ast.Return)
            and (denial.value is None or isinstance(denial.value, ast.Constant) and denial.value.value is None)):
        return False
    for path in parameters - {receiver}:
        if not _lexical_scope_guard(guard.test, path, boundary, parameters, receiver):
            continue
        if any(isinstance(node, ast.Call) and any(dotted(arg) == path for arg in node.args)
               or isinstance(node, ast.Subscript) and dotted(node.slice) == path
               for node in local_nodes(ast.Module(body=body[1:], type_ignores=[]))):
            return True
    return False


def scope_guard_group(query, plan):
    _, boundary = plan
    match = f'body : ("startswith" AND "{boundary}")'
    with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, match, 17, role="implementation",
                                 unique_symbols=True, include_body=False)
    if len(rows) > 16:
        return ()
    query.prepare(os.fsdecode(row[0]) for row in rows)
    matches = []
    for raw, oid, _, name, *_ in rows:
        source = query.load(os.fsdecode(raw))
        if source is None or source.tree is None or source.entry.oid != oid:
            return ()
        node = direct_definitions(source.tree).get(name)
        if _scope_guard_on_operation(source, name, node, plan):
            matches.append((name, source, node))
    return tuple(matches) if len(matches) == 1 else ()
