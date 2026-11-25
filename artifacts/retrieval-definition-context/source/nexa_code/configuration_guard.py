"""Bind requests about supplied options to their committed validation guard."""
import ast
import os
import re

from .extract import direct_definitions, words
from .pairing import bindings, dotted, local_nodes
from .retrieval import ranked_candidates, revision_snapshot

_REQUEST = re.compile(
    r"\s*(?:does|do|can|will)\s+(?:an?\s+|the\s+)?(?P<mode>[\w -]+?)\s+"
    r"(?:infer|derive|deduce|compute)\s+(?:its\s+|the\s+|an?\s+)?(?P<key>[\w `-]+?)\s+"
    r"from\s+[^,;?.]+[?.]?\s*", re.I,
)


def _key_terms(key):
    return tuple(re.findall(r"[a-z0-9]+", key.lower()))


def configuration_guard_request(question):
    if not (match := _REQUEST.fullmatch(question)):
        return None
    key = _key_terms(match["key"])
    mode = frozenset(words(match["mode"]))
    return (key, mode) if mode and 2 <= len(key) <= 5 else None


def _required_option(test, key, parameters):
    if not isinstance(test, ast.BoolOp) or not isinstance(test.op, ast.And) or len(test.values) != 2:
        return ()
    for mode, requirement in (test.values, test.values[::-1]):
        if (not isinstance(mode, ast.Attribute) or dotted(mode.value) not in parameters
                or not isinstance(requirement, ast.UnaryOp) or not isinstance(requirement.op, ast.Not)
                or not isinstance(read := requirement.operand, ast.Call)
                or not isinstance(read.func, ast.Attribute) or read.func.attr != "get"
                or read.keywords or len(read.args) != 1
                or not isinstance(label := read.args[0], ast.Constant) or not isinstance(label.value, str)
                or _key_terms(label.value) != key):
            continue
        option_owner = read.func.value
        if isinstance(option_owner, ast.Attribute) and dotted(option_owner.value) == dotted(mode.value):
            return mode.attr, dotted(option_owner)
    return ()


def _status_uses_diagnostics(final, name):
    if not isinstance(final, ast.Return) or not isinstance(value := final.value, ast.Call):
        return False
    options = [*value.args, *(kw.value for kw in value.keywords)]
    return any(isinstance(item, ast.IfExp)
               and (dotted(item.test) == name or isinstance(item.test, ast.UnaryOp)
                    and isinstance(item.test.op, ast.Not) and dotted(item.test.operand) == name)
               and isinstance(item.body, ast.Constant) and isinstance(item.orelse, ast.Constant)
               and type(item.body.value) is str and type(item.orelse.value) is str
               and item.body.value != item.orelse.value for item in options)


def _guarded_result(source, method, key, mode):
    if not isinstance(method, ast.FunctionDef) or method.decorator_list or method not in source.tree.body:
        return False
    _, stable, _ = bindings(method, source.path)
    if method.name not in bindings(source.tree, source.path)[1]:
        return False
    parameters = {arg.arg for arg in (*method.args.posonlyargs, *method.args.args, *method.args.kwonlyargs)} & stable
    title = set(words(method.name))
    for arg in (*method.args.posonlyargs, *method.args.args, *method.args.kwonlyargs):
        if arg.annotation is not None:
            title.update(words(ast.unparse(arg.annotation)))
    if method.returns is not None:
        title.update(words(ast.unparse(method.returns)))
    for stmt in method.body:
        if isinstance(stmt, (ast.Return, ast.Raise)):
            break
        if (not isinstance(stmt, ast.If) or stmt.orelse or len(stmt.body) != 1
                or not (condition := _required_option(stmt.test, key, parameters))):
            continue
        flag, storage = condition
        flag_terms = set(words(flag))
        if not mode & flag_terms or not mode <= flag_terms | title:
            continue
        # An explicit assignment into the option container is a different path.
        if any(
            isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.ctx, (ast.Store, ast.Del))
            and (dotted(node) == storage or isinstance(node, ast.Subscript) and dotted(node.value) == storage)
            or isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and dotted(node.func.value) == storage and node.func.attr not in {"get", "keys", "items", "values"}
            for node in local_nodes(method)
        ):
            continue
        body, = stmt.body
        if isinstance(body, ast.Raise):
            return True
        if (not isinstance(body, ast.Expr) or not isinstance(call := body.value, ast.Call)
                or not isinstance(call.func, ast.Attribute) or call.func.attr != "append"
                or not isinstance(obj := call.func.value, ast.Name) or obj.id not in stable):
            continue
        initialized = any(
            isinstance(init, ast.AnnAssign) and dotted(init.target) == obj.id and isinstance(init.value, ast.List)
            or isinstance(init, ast.Assign) and len(init.targets) == 1
            and dotted(init.targets[0]) == obj.id and isinstance(init.value, ast.List)
            for init in method.body[:method.body.index(stmt)]
        )
        if initialized and _status_uses_diagnostics(method.body[-1], obj.id):
            return True
    return False


def configuration_guard_group(query, plan):
    key, mode = plan
    focus = 'body : "' + " ".join(key) + '"'
    with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, focus, 17, role="implementation",
                                 unique_symbols=True, include_body=False)
    if len(rows) > 16:
        return ()
    query.prepare(os.fsdecode(row[0]) for row in rows)
    matches = []
    for raw_path, oid, _, name, *_ in rows:
        source = query.load(os.fsdecode(raw_path))
        if source is None or source.tree is None or source.entry.oid != oid:
            return ()
        node = direct_definitions(source.tree).get(name)
        if _guarded_result(source, node, key, mode):
            matches.append((name, source, node))
    return tuple(matches) if len(matches) == 1 else ()
