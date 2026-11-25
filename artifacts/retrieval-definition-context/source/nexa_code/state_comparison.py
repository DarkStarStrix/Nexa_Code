"""Bind a state override and an ordinary counter threshold to one transition."""

import ast
from copy import copy
from dataclasses import dataclass
import os
import re

from .extract import direct_definitions, words
from .navigation import FUNCTION
from .obligations import receiver_field
from .pairing import bindings, dotted, local_nodes
from .receivers import replaced_method
from .retrieval import ranked_candidates, revision_snapshot


_STATE = r'`[\w -]+`|"[\w -]+"|[\w]+(?:[-_][\w]+)+'
_COMPARISON = re.compile(
    r"\s*(?:(?:show|find)\s+(?:the\s+)?comparison\s+between|compare)\s+"
    r"(?:the\s+)?(?:ordinary|normal|default)\s+(?P<ordinary>[\w -]+?)\s+"
    r"(?:and|with|versus)\s+(?:the\s+)?"
    rf"(?P<state>{_STATE})\s+(?P<special>[\w -]+?)"
    r"\s*[,;]?\s*(?:plus|and|including)\s+(?:the\s+)?(?:configured\s+)?threshold[.?!]?\s*",
    re.I,
)



_THRESHOLD_QUESTION = re.compile(
    rf"\s*(?:after|when|if)\s+(?:an?\s+|the\s+)?(?P<state>{_STATE})\s+[^,;?.]+,\s*"
    r"(?:does|do|must|will)\s+[^,;?.]+?\s+(?:need\s+to\s+|have\s+to\s+)?"
    r"(?:wait\s+for|reach|hit|meet)\s+(?:the\s+)?(?:normal|ordinary|default|usual)"
    r"\s+(?P<subject>[\w -]+?)\s+threshold\s*[?.]?\s*", re.I,
)


@dataclass(frozen=True)
class StateComparison:
    state: tuple[str, ...]
    subjects: frozenset[str]
    include_configuration: bool


def state_comparison_request(question):
    if match := _COMPARISON.fullmatch(question):
        subjects = set(words(match["ordinary"])) & set(words(match["special"]))
        include_configuration = True
    elif match := _THRESHOLD_QUESTION.fullmatch(question):
        subjects = set(words(match["subject"]))
        include_configuration = False
    else:
        return None
    state = tuple(re.findall(r"[a-z0-9]+", match["state"].lower()))
    return StateComparison(state, frozenset(subjects), include_configuration) if state and subjects else None


def _transition_call(statement, receiver):
    if (isinstance(statement, ast.Expr) and isinstance(call := statement.value, ast.Call)
            and not call.args and not call.keywords):
        return receiver_field(call.func, receiver)
    return None


def _state_guard(node, receiver, state):
    if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq)):
        return None
    for field, label in ((node.left, node.comparators[0]), (node.comparators[0], node.left)):
        if (isinstance(label, ast.Constant) and isinstance(label.value, str)
                and tuple(re.findall(r"[a-z0-9]+", label.value.lower())) == state):
            return receiver_field(field, receiver)
    return None


def _configuration_context(owner, config, state_field, count):
    """Keep the field with its class declaration and adjacent initialization."""
    before = owner.body[:owner.body.index(config)]
    if any(not isinstance(item, ast.AnnAssign) for item in before[int(ast.get_docstring(owner) is not None):]):
        return config
    prefix = copy(owner)
    prefix.end_lineno = config.end_lineno
    first_method = next((item for item in owner.body if isinstance(item, FUNCTION)), None)
    if (first_method is not None and first_method.name in {"__init__", "__post_init__"}
            and first_method.end_lineno - owner.lineno <= 32):
        params = first_method.args.posonlyargs + first_method.args.args
        if params:
            writes = {receiver_field(item.targets[0], params[0].arg) for item in first_method.body
                      if isinstance(item, ast.Assign) and len(item.targets) == 1}
            if {state_field, count} <= writes:
                prefix.end_lineno = first_method.end_lineno
    return prefix


def _threshold_group(source, owner, method, owner_name, state, subjects):
    params = method.args.posonlyargs + method.args.args
    if not params or method.decorator_list or method not in owner.body:
        return []
    receiver = params[0].arg
    if receiver not in bindings(method, source.path)[1] or any(
        isinstance(item, (ast.Global, ast.Nonlocal)) for item in local_nodes(method)
    ):
        return []
    body = method.body[int(ast.get_docstring(method) is not None):]
    if len(body) != 3:
        return []
    exceptional, increment, threshold = body
    if (not isinstance(exceptional, ast.If) or exceptional.orelse or len(exceptional.body) != 2
            or not (state_field := _state_guard(exceptional.test, receiver, state))
            or not isinstance(exceptional.body[1], ast.Return) or exceptional.body[1].value is not None
            or not (transition := _transition_call(exceptional.body[0], receiver))):
        return []
    if (not isinstance(increment, ast.AugAssign) or not isinstance(increment.op, ast.Add)
            or not (count := receiver_field(increment.target, receiver))
            or not (subjects & set(words(count)))
            or not isinstance(increment.value, ast.Constant) or type(increment.value.value) is not int
            or increment.value.value <= 0):
        return []
    if (not isinstance(threshold, ast.If) or threshold.orelse or len(threshold.body) != 1
            or _transition_call(threshold.body[0], receiver) != transition
            or not isinstance(check := threshold.test, ast.Compare) or len(check.ops) != 1
            or not isinstance(check.ops[0], (ast.Gt, ast.GtE))
            or receiver_field(check.left, receiver) != count
            or not (limit := receiver_field(check.comparators[0], receiver))
            or len({limit, count, state_field}) != 3):
        return []
    _, stable, names = bindings(owner, source.path)
    if not {method.name, transition, limit} <= stable or names & {"__getattribute__", "__getattr__", "__setattr__"}:
        return []
    functions = [member for member in owner.body if isinstance(member, FUNCTION)]
    for name in (transition, method.name):
        if replaced_method(source.tree, name, float("inf"), owner.name) or any(
            replaced_method(fn, name, float("inf"), args[0].arg)
            for fn in functions if (args := fn.args.posonlyargs + fn.args.args)
        ):
            return []
    target = next((fn for fn in functions if isinstance(fn, ast.FunctionDef) and fn.name == transition
                   and not fn.decorator_list), None)
    if target is None or target is method:
        return []
    target_params = target.args.posonlyargs + target.args.args
    target_body = target.body[int(ast.get_docstring(target) is not None):]
    if (len(target_params) != 1 or target.args.kwonlyargs
            or not target_body or not isinstance(write := target_body[0], ast.Assign)
            or len(write.targets) != 1 or receiver_field(write.targets[0], target_params[0].arg) != state_field
            or not isinstance(label := write.value, ast.Constant) or not isinstance(label.value, str)
            or tuple(re.findall(r"[a-z0-9]+", label.value.lower())) == state):
        return []
    config = next((member for member in owner.body if isinstance(member, ast.AnnAssign)
                   and dotted(member.target) == limit and isinstance(member.value, ast.Constant)
                   and type(member.value.value) in {int, float}), None)
    if config is None:
        return []
    config_context = _configuration_context(owner, config, state_field, count)
    config_name = owner_name if config_context is not config else f"{owner_name}.{limit}"
    return [(config_name, source, config_context), (f"{owner_name}.{method.name}", source, method),
            (f"{owner_name}.{transition}", source, target)]


def state_comparison_source(query, revision, scope, plan):
    state, subjects = plan.state, plan.subjects
    focus = 'body : "' + " ".join(state) + '"'
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, focus, 25, role="implementation", unique_symbols=True)
    if len(rows) > 24:
        return []
    query.prepare(os.fsdecode(row[0]) for row in rows)
    groups = []
    for path, oid, _, name, *_ in rows:
        owner_name, _, _ = name.rpartition(".")
        if not owner_name:
            continue
        source = query.load(os.fsdecode(path))
        if source is None or source.tree is None or source.entry.oid != oid:
            continue
        defs = direct_definitions(source.tree)
        owner, method = defs.get(owner_name), defs.get(name)
        if not isinstance(owner, ast.ClassDef) or not isinstance(method, FUNCTION) or owner.bases or owner.keywords:
            continue
        imports, stable, _ = bindings(source.tree, source.path)
        if owner.name not in stable or owner not in source.tree.body:
            continue
        if owner.decorator_list and [imports.get(dotted(d)) for d in owner.decorator_list] != ["dataclasses.dataclass"]:
            continue
        if group := _threshold_group(source, owner, method, owner_name, state, subjects):
            groups.append(group if plan.include_configuration else group[1:])
            if len(groups) > 1:
                return []
    return groups[0] if groups else []


_RESET = re.compile(r"\b(?:restor(?:e[sd]?|ing)|reset(?:s|ting)?|reinitializ(?:e[sd]?|ing))\b", re.I)
_OUTCOME_PROSE = {
    "success": r"successful(?:ly)?|(?:after|on|upon|following)\s+(?:a\s+)?success",
    "failure": r"failed|(?:after|on|upon|following)\s+(?:a\s+)?failure",
    "completion": r"completed|(?:after|on|upon|following)\s+(?:a\s+)?completion",
    "cancellation": r"cancell?ed|(?:after|on|upon|following)\s+(?:a\s+)?cancell?ation",
}
_OUTCOME_NAMES = {
    "success": {"success", "succeed", "succeeded", "successful"},
    "failure": {"fail", "failed", "failure"},
    "completion": {"completion", "complete", "completed"},
    "cancellation": {"cancel", "canceled", "cancelled", "cancellation"},
}
_STATE_ROLES = {"state": {"state", "status"}, "count": {"count", "counter", "attempt"}}


def state_reset_request(question, identifiers):
    """Bind a named owner, event, and requested kind of receiver field."""
    if len(identifiers) != 1 or not _RESET.search(question):
        return None
    outcome = [event for event, pattern in _OUTCOME_PROSE.items()
               if re.search(rf"\b(?:{pattern})\b", question, re.I)]
    terms = set(words(question))
    roles = {role for role, forms in _STATE_ROLES.items() if terms & forms}
    return (identifiers[0], outcome[0], roles) if len(outcome) == 1 and roles else None


def _literal_writes(method):
    params = method.args.posonlyargs + method.args.args
    if not params:
        return {}
    receiver = params[0].arg
    writes = {}
    for item in method.body:
        if not isinstance(item, ast.Assign) or len(item.targets) != 1:
            continue
        field = receiver_field(item.targets[0], receiver)
        if field is None:
            continue
        # Keep all writes so that repeated assignments are not called defaults.
        writes.setdefault(field, []).append(item.value)
    return {
        field: ast.dump(value)
        for field, values in writes.items()
        if len(values) == 1 and isinstance(value := values[0], ast.Constant)
    }


def state_reset_group(source, owner, event, roles):
    """Verify direct event-handler writes against literal receiver defaults."""
    if not isinstance(owner, ast.ClassDef) or owner.bases or owner.keywords or owner not in source.tree.body:
        return ()
    imports, stable, _ = bindings(source.tree, source.path)
    if owner.name not in stable or (
        owner.decorator_list and [imports.get(dotted(item)) for item in owner.decorator_list] != ["dataclasses.dataclass"]
    ):
        return ()
    _, members, names = bindings(owner, source.path)
    if names & {"__getattribute__", "__getattr__", "__setattr__"}:
        return ()
    methods = [node for node in owner.body if isinstance(node, ast.FunctionDef)
               and node.name in members and not node.decorator_list]
    initializers = [node for node in methods if node.name in {"__init__", "__post_init__"}]
    if len(initializers) != 1:
        return ()
    initializer, = initializers
    params = initializer.args.posonlyargs + initializer.args.args
    if not params or params[0].arg not in bindings(initializer, source.path)[1]:
        return ()
    if replaced_method(source.tree, initializer.name, float("inf"), owner.name):
        return ()
    receiver = params[0].arg
    initial_body = initializer.body[int(ast.get_docstring(initializer) is not None):]
    if any(not (
        isinstance(item, ast.Assign) and len(item.targets) == 1
        and receiver_field(item.targets[0], receiver) is not None
        and isinstance(item.value, ast.Constant)
        or isinstance(item, ast.If) and not item.orelse and len(item.body) == 1
        and isinstance(item.body[0], ast.Raise)
    ) for item in initial_body):
        return ()
    defaults = _literal_writes(initializer)
    matches = []
    for method in methods:
        if not _OUTCOME_NAMES[event] & set(words(method.name)):
            continue
        if replaced_method(source.tree, method.name, float("inf"), owner.name) or any(
            replaced_method(other, method.name, float("inf"), args[0].arg)
            for other in methods if (args := other.args.posonlyargs + other.args.args)
        ):
            continue
        params = method.args.posonlyargs + method.args.args
        if not params or params[0].arg not in bindings(method, source.path)[1]:
            continue
        receiver = params[0].arg
        body = method.body[int(ast.get_docstring(method) is not None):]
        if not all(isinstance(item, ast.Assign) and len(item.targets) == 1
                   and receiver_field(item.targets[0], receiver) is not None
                   and isinstance(item.value, ast.Constant) for item in body):
            continue
        writes = _literal_writes(method)
        if len(writes) != len(body):
            continue
        initialized = {field for field, value in writes.items() if defaults.get(field) == value}
        restored = set().union(*(set(words(field)) for field in initialized))
        if all(restored & _STATE_ROLES[role] for role in roles):
            matches.append((f"{owner.name}.{method.name}", source, method))
    return tuple(matches) if len(matches) == 1 else ()
