"""Join a callback invocation and concrete handler through committed wiring."""

import ast
import re

from .extract import direct_definitions, module_name, words
from .flow_context import term_overlap
from .navigation import FUNCTION, Stop, symbol_origin
from .pairing import bindings, dotted, local_nodes
from .receivers import assigned_value, replaced_method, replaced_methods
from .retrieval import call_candidate_paths, find_symbols_at, is_test_path, revision_snapshot


_NOTIFICATION = re.compile(
    r"\bnotifi(?:es|ed)\s+(?:the\s+)?(?P<owner>[\w -]+?)\s+"
    r"and\s+(?:what|how)\s+(?:that|the|its)\s+(?P<phase>[\w -]+?)\s+"
    r"(?:hook|callback)\s+(?:does|changes|updates|works)\b",
    re.I,
)


def callback_request(question):
    if match := _NOTIFICATION.search(question):
        return set(words(match["owner"])), set(words(match["phase"]))
    return None


def _parameters(function):
    return {arg.arg for arg in (*function.args.args, *function.args.kwonlyargs)}


def _completion_receivers(caller, hook, stable):
    """Find notifications between a call result and its return."""
    for block in (caller, *local_nodes(caller)):
        if not isinstance(block, (ast.FunctionDef, ast.Try, ast.If, ast.For, ast.While)):
            continue
        if isinstance(block, ast.FunctionDef) and block is not caller:
            continue
        for assign, notify, returned in zip(block.body, block.body[1:], block.body[2:]):
            if (not isinstance(assign, ast.Assign) or len(assign.targets) != 1
                    or not isinstance(assign.value, ast.Call)
                    or not isinstance(returned, ast.Return)
                    or not isinstance(assign.targets[0], ast.Name)
                    or assign.targets[0].id not in stable
                    or dotted(returned.value) != assign.targets[0].id):
                continue
            guard = None
            if isinstance(notify, ast.If) and len(notify.body) == 1 and not notify.orelse:
                guard, notify = notify.test, notify.body[0]
            if (isinstance(notify, ast.Expr) and isinstance(call := notify.value, ast.Call)
                    and isinstance(call.func, ast.Attribute) and call.func.attr == hook
                    and isinstance(call.func.value, ast.Name)
                    and not call.args and not call.keywords):
                receiver = call.func.value.id
                if guard is None or dotted(guard) == receiver:
                    yield receiver


def _field_constructor(source, name, method, value):
    parent = name.rpartition(".")[0]
    definitions = direct_definitions(source.tree)
    owner = definitions.get(parent)
    if (not isinstance(owner, ast.ClassDef) or owner.bases or owner.keywords
            or owner.decorator_list or not method.args.args or method.decorator_list):
        return None
    if not isinstance(value, ast.Attribute) or not isinstance(value.value, ast.Name):
        return None
    receiver = method.args.args[0].arg
    if receiver != value.value.id or receiver not in bindings(method, source.path)[1]:
        return None
    if {"__getattr__", "__getattribute__", "__setattr__"} & bindings(owner, source.path)[2]:
        return None
    constructor = definitions.get(parent + ".__init__")
    if (not isinstance(constructor, ast.FunctionDef) or not constructor.args.args
            or constructor.decorator_list):
        return None
    init_receiver = constructor.args.args[0].arg
    if init_receiver not in bindings(constructor, source.path)[1]:
        return None
    writes = [
        member
        for member in owner.body
        if isinstance(member, FUNCTION) and member.args.args
        for attr in replaced_methods(member, float("inf"), member.args.args[0].arg)
        if attr == value.attr
    ]
    if writes != [constructor]:
        return None
    return next((
        stmt for stmt in constructor.body
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
        and dotted(stmt.targets[0]) == init_receiver + "." + value.attr
        and isinstance(stmt.value, ast.Call)
    ), None)


def _wiring(query, paths, caller, caller_source, parameter, handler_source, owner, hook):
    positional = [arg.arg for arg in (*caller.args.posonlyargs, *caller.args.args)]
    for path in paths:
        source = query.load(path)
        if not source or source.tree is None:
            continue
        for name, function in direct_definitions(source.tree).items():
            if not isinstance(function, FUNCTION):
                continue
            for node in local_nodes(function):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                    continue
                values = [kw.value for kw in node.keywords if kw.arg == parameter]
                if len(values) != 1 or any(kw.arg is None for kw in node.keywords):
                    continue
                if parameter in positional and (
                    positional.index(parameter) < len(node.args)
                    or any(isinstance(arg, ast.Starred) for arg in node.args)
                ):
                    continue
                value = values[0]
                assignment = _field_constructor(source, name, function, value)
                ctor = assignment.value if assignment else value
                if not isinstance(ctor, ast.Call):
                    continue
                if replaced_method(function, hook, float("inf"), dotted(value)):
                    continue
                try:
                    dest, target = symbol_origin(
                        query, source, function, node.func.id, node.lineno,
                        cite_imports=False, allow_direct_reexport=True,
                    )
                    if dest.path != caller_source.path or target != caller.name:
                        continue
                    cls_source, cls_name = symbol_origin(
                        query, source, function if assignment is None else source.tree,
                        dotted(ctor.func), ctor.lineno, cite_imports=False,
                    )
                except Stop:
                    continue
                if cls_source.path == handler_source.path and cls_name == owner:
                    return [(name, source, node)] + (
                        [(name.rpartition(".")[0] + ".__init__", source, assignment)] if assignment else []
                    )
    return []


def callback_group(query, revision, scope, candidates, plan):
    owner_terms, phase = plan
    group = None
    handlers = []
    for (_, name), (_, source, node, _, _) in candidates.items():
        owner, _, hook = name.rpartition(".")
        if (isinstance(node, FUNCTION) and owner_terms <= set(words(owner))
                and term_overlap(phase, set(words(hook))) and not node.decorator_list):
            cls = direct_definitions(source.tree).get(owner)
            if not isinstance(cls, ast.ClassDef) or cls.bases or cls.keywords:
                continue
            imports, stable, _ = bindings(source.tree, source.path)
            if owner not in stable or any(
                imports.get(dotted(deco)) != "dataclasses.dataclass" for deco in cls.decorator_list
            ):
                continue
            _, class_stable, class_bound = bindings(cls, source.path)
            if (hook in class_stable
                    and not {"__getattr__", "__getattribute__", "__new__"} & class_bound
                    and not replaced_method(source.tree, hook, float("inf"), owner)):
                handlers.append((name, source, node, owner))
    if len(handlers) != 1:
        return []
    name, handler_source, handler, owner = handlers[0]
    for (_, caller_name), (_, caller_source, caller, _, _) in candidates.items():
        if (not isinstance(caller, ast.FunctionDef) or caller not in caller_source.tree.body
                or caller.decorator_list):
            continue
        stable = bindings(caller, caller_source.path)[1]
        receives = set(_completion_receivers(caller, handler.name, stable)) & _parameters(caller) & stable
        if len(receives) != 1:
            continue
        parameter = next(iter(receives))
        if replaced_method(caller, handler.name, float("inf"), parameter):
            continue
        with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
            paths = call_candidate_paths(db, params, caller.name, set())
        if wiring := _wiring(query, paths, caller, caller_source, parameter, handler_source, owner, handler.name):
            if group is not None:
                return []
            group = [(caller_name, caller_source, caller), (name, handler_source, handler), *wiring]
    return group or []


_ARITHMETIC = {
    ("add", "addition"): ("__add__", ast.Add),
    ("subtract", "subtraction"): ("__sub__", ast.Sub),
    ("multiply", "multiplication"): ("__mul__", ast.Mult),
    ("divide", "division"): ("__truediv__", ast.Div),
    ("power", "exponentiation"): ("__pow__", ast.Pow),
}


def operator_callback_request(question):
    match = re.match(
        r"\s*(?:trace|connect)\s+(.+?)(?:\s+callback|\s+hook)\s+(?:to|with)\s+(.+)",
        question, re.I,
    )
    if not match:
        return None
    origin, destination = match.groups()
    if re.search(r"\bfrom\s+", origin, re.I):
        origin = re.split(r"\bfrom\s+", origin, flags=re.I)[-1]
    labels = set(words(origin))
    choices = [value for aliases, value in _ARITHMETIC.items() if labels.intersection(aliases)]
    if len(choices) != 1:
        return None
    # The operation identifies the special method. Remaining labels can
    # name a concrete callback phase or the enclosing class.
    aliases = {alias for group in _ARITHMETIC for alias in group}
    qualifiers = labels - aliases - {"a", "an", "the", "its", "the", "where"}
    return (*choices[0], qualifiers, set(words(destination)))


def _singleton_reduction(helper):
    for node in local_nodes(helper):
        if not isinstance(node, ast.If):
            continue
        checks = node.test.values if isinstance(node.test, ast.BoolOp) and isinstance(node.test.op, ast.And) else [node.test]
        singleton = any(
            isinstance(check, ast.Compare) and len(check.ops) == 1 and isinstance(check.ops[0], ast.Eq)
            and any(isinstance(n, ast.Constant) and type(n.value) is int and n.value == 1
                    for n in (check.left, *check.comparators))
            and any(isinstance(n, (ast.Name, ast.Attribute, ast.Subscript))
                    for n in (check.left, *check.comparators))
            for check in checks
        )
        if singleton and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                             and call.func.attr in {"sum", "mean", "reduce"}
                             and any(kw.arg in {"axis", "dim"} for kw in call.keywords)
                             for stmt in node.body for call in ast.walk(stmt)):
            return True
    return False


def _operator_callback(source, name, operation, qualifiers, destination):
    defs = direct_definitions(source.tree)
    owner_name = name.rpartition(".")[0]
    owner, method = defs.get(owner_name), defs.get(name)
    _, module_stable, _ = bindings(source.tree, source.path)
    if (not isinstance(owner, ast.ClassDef) or owner not in source.tree.body or owner.decorator_list
            or owner.name not in module_stable or not isinstance(method, ast.FunctionDef)
            or method.decorator_list or replaced_method(source.tree, method.name, float("inf"), owner.name)):
        return None
    _, class_stable, class_names = bindings(owner, source.path)
    if method.name not in class_stable or class_names & {"__new__", "__setattr__", "__getattribute__"}:
        return None
    returned = method.body[-1]
    if (not isinstance(returned, ast.Return) or not isinstance(returned.value, ast.Name)
            or sum(isinstance(node, ast.Return) for node in local_nodes(method)) != 1):
        return None
    output = returned.value.id
    assigned = assigned_value(method, output, returned.lineno, source.path)
    _, stable, local = bindings(method, source.path)
    if (not isinstance(assigned, ast.Call) or dotted(assigned.func) != owner.name or owner.name in local
            or not any(isinstance(node, ast.BinOp) and isinstance(node.op, operation) for node in ast.walk(assigned))):
        return None
    callbacks = {node.name: node for node in method.body
                 if isinstance(node, ast.FunctionDef) and node.name in stable and not node.decorator_list}
    writes = tuple(replaced_methods(method, returned.lineno, output))
    linked = []
    for stmt in method.body:
        if (not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1
                or not isinstance(target := stmt.targets[0], ast.Attribute) or dotted(target.value) != output
                or writes.count(target.attr) != 1 or not isinstance(stmt.value, ast.Name)):
            continue
        callback = callbacks.get(stmt.value.id)
        if callback is None or not callback.end_lineno < stmt.lineno < returned.lineno:
            continue
        if qualifiers <= set(words(owner.name + " " + callback.name + " " + target.attr)):
            linked.append(callback)
    if len(linked) != 1:
        return None
    callback = linked[0]
    shadowed = local | bindings(callback, source.path)[2]
    names = {node.func.id for node in local_nodes(callback) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id in module_stable - shadowed}
    helpers = []
    for target in sorted(names):
        helper = defs.get(target)
        if not isinstance(helper, ast.FunctionDef) or helper.decorator_list or helper not in source.tree.body:
            continue
        if "singleton" in destination:
            if not _singleton_reduction(helper):
                continue
        else:
            body_terms = set(words(ast.unparse(helper)))
            if len(body_terms & (destination - {"a", "an", "the", "helper", "that"})) < 2:
                continue
        helpers.append((target, source, helper))
    return [(name, source, method), *helpers] if len(helpers) == 1 else None


def operator_callback_group(query, revision, scope, plan):
    special, operation, qualifiers, destination = plan
    lookup = find_symbols_at(revision, [special], scope=scope, limit=16)[special]
    if lookup["truncated"]:
        return ()
    matches = [hit for hit in lookup["matches"] if not is_test_path(hit["path"])]
    query.prepare(hit["path"] for hit in matches)
    groups = []
    for hit in matches:
        source = query.load(hit["path"])
        if not source or source.tree is None or source.entry.oid != hit["blob"]:
            continue
        name = hit["qualified_name"].removeprefix(module_name(hit["path"]) + ".")
        group = _operator_callback(source, name, operation, qualifiers, destination)
        if group and group[0][2].lineno == hit["start_line"]:
            groups.append(group)
            if len(groups) > 1:
                return ()
    return groups[0] if groups else ()
