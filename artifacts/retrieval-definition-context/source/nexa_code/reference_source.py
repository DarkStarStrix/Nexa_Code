"""Bounded source navigation for bound type consumers and state restoration."""
import ast
import os
import re
from pathlib import PurePosixPath

from .extract import call_names, direct_definitions, module_name, words
from .navigation import Stop, imported, static_target
from .pairing import bindings, dotted, local_nodes
from .receivers import assigned_value, replaced_method, replaced_methods
from .retrieval import MEMBERS, SCOPE, call_candidate_paths, is_test_path, ranked_candidates, revision_snapshot

FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


def returns_missing_field_default(source, node, field_terms):
    """Trace a literal mapping fallback into a return or constructor argument."""
    _, _, module_names = bindings(source.tree, source.path)
    _, stable, local = bindings(node, source.path)
    if node.decorator_list and (
        [dotted(decorator) for decorator in node.decorator_list] != ["classmethod"]
        or "classmethod" in module_names
    ):
        return False
    args = {arg.arg for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)}
    body = node.body[int(ast.get_docstring(node) is not None):]
    if len(body) == 1 and isinstance(body[0], ast.Try) and not (body[0].orelse or body[0].finalbody):
        body = body[0].body
    if len(body) < 2 or not isinstance(body[-1], ast.Return):
        return False
    assignments = body[:-1]
    if any(not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1
           or not isinstance(stmt.targets[0], ast.Name) for stmt in assignments):
        return False
    first = assignments[0]
    call = first.value
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and call.func.attr == "get" and dotted(call.func.value) in args & stable
            and not call.keywords and 1 <= len(call.args) <= 2
            and isinstance(key := call.args[0], ast.Constant) and type(key.value) is str):
        return False
    field = key.value
    receiver, fallback_name = dotted(call.func.value), first.targets[0].id
    fallback = call.args[1] if len(call.args) == 2 else ast.Constant(None)
    if not isinstance(fallback, ast.Constant):
        return False
    if fallback.value is None and len(assignments) >= 2:
        convert = assignments[1]
        value = convert.value
        if (isinstance(value, ast.IfExp) and isinstance(test := value.test, ast.Call)
                and dotted(test.func) == "isinstance" and "isinstance" not in module_names | local
                and len(test.args) == 2 and not test.keywords and dotted(test.args[0]) == fallback_name
                and isinstance(types := test.args[1], ast.Tuple) and types.elts
                and all(isinstance(item, ast.Name)
                        and item.id in {"bool", "int", "float", "str", "list", "tuple", "dict"}
                        and item.id not in module_names | local for item in types.elts)
                and isinstance(value.orelse, ast.Constant)):
            fallback_name, fallback = convert.targets[0].id, value.orelse
    if fallback_name not in stable:
        return False
    names = set(words(field))
    if type(fallback.value) in (int, float):
        names.update({"size", "length", "count"})
    if not field_terms <= names or not field_terms & set(words(field)):
        return False
    if any(isinstance(item, ast.Subscript) and dotted(item.value) == receiver
           and isinstance(item.slice, ast.Constant) and item.slice.value == field
           for item in local_nodes(node)):
        return False
    returned = body[-1].value
    return dotted(returned) == fallback_name or (
        isinstance(returned, ast.Call) and any(
            kw.arg == field and dotted(kw.value) == fallback_name for kw in returned.keywords
        )
    )


def named_call_site(query, revision, scope, target, topics, *, compare_placement):
    """Find a scoped caller with a real expression naming the callable."""
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        paths = call_candidate_paths(db, params, target, topics)
    query.prepare(paths)
    best = None
    tied = False
    for path in paths:
        source = query.load(path)
        if not source or source.tree is None:
            continue
        for name, node in direct_definitions(source.tree).items():
            if not isinstance(node, FUNCTION) or node.name == target:
                continue
            local = tuple(local_nodes(node))
            if target not in call_names(local):
                continue
            if compare_placement and not any(
                isinstance(child, (ast.For, ast.AsyncFor, ast.While)) for child in local
            ):
                continue
            title = set(words(name))
            path_terms = set(words(path))
            # The caller's subject should appear in its name or file, and the
            # spelling of the callee must come from an executable call.
            if topics and not topics & (title | path_terms):
                continue
            terms = set(words(ast.unparse(node)))
            score = (len(topics & title), len(topics & terms), -len(title - topics))
            if best is None or score > best[0]:
                best = (score, name, source, node)
                tied = False
            elif score == best[0]:
                tied = True
    return [] if not best or tied else [best[1:]]


def registered_counter_request(question):
    """Compile three requested stages of a single keyed state path."""
    match = re.fullmatch(
        r"\s*(?:find|show|trace)\s+(?P<registry>[\w-]+)\s+registration\s*,\s+"
        r"(?P<counter>[\w-]+)\s+accumulation\s*,?\s+and\s+"
        r"(?P<outcome>[\w-]+)\s+selection\s+as\s+one\s+path[.?!]?\s*",
        question, re.I,
    )
    return tuple(set(words(match[key])) for key in ("registry", "counter", "outcome")) if match else None


def keyed_member(node):
    if isinstance(node, ast.Subscript):
        return dotted(node.value), dotted(node.slice)
    return "", ""


def counter_registration(method, registry, counter, terms):
    body = method.body[int(ast.get_docstring(method) is not None):]
    if len(body) != 2:
        return False
    for assignment in body[:1]:
        if not isinstance(assignment, ast.Assign) or len(assignment.targets) != 1:
            continue
        member, key = keyed_member(assignment.targets[0])
        value = dotted(assignment.value)
        if (member != registry or not value or not key.startswith(value + ".")
                or not terms & set(words(method.name + " " + member))):
            continue
        for guard in body[1:]:
            if (not isinstance(guard, ast.If) or guard.orelse or len(guard.body) != 1
                    or not isinstance(check := guard.test, ast.Compare)
                    or len(check.ops) != 1 or not isinstance(check.ops[0], ast.NotIn)
                    or dotted(check.left) != key or dotted(check.comparators[0]) != counter):
                continue
            initialize = guard.body[0]
            if (isinstance(initialize, ast.Assign) and len(initialize.targets) == 1
                    and keyed_member(initialize.targets[0]) == (counter, key)
                    and isinstance(initialize.value, ast.Constant)
                    and type(initialize.value.value) in {int, float} and initialize.value.value == 0):
                return True
    return False


def keyed_threshold_decision(method, methods, key, counter, terms, path):
    loaded = {}
    metric = registry = None
    _, stable, _ = bindings(method, path)
    if {"self", key} - stable:
        return None
    for statement in method.body:
        if isinstance(statement, (ast.Return, ast.Raise)):
            break
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and isinstance(variable := statement.targets[0], ast.Name) and variable.id in stable):
            member, index = keyed_member(statement.value)
            if member.startswith("self.") and index == key:
                loaded[variable.id] = member
                continue
            sources = {loaded[node.id] for node in ast.walk(statement.value)
                       if isinstance(node, ast.Name) and node.id in loaded}
            others = sources - {counter}
            if len(others) == 1 and counter in sources and isinstance(statement.value, ast.BinOp):
                metric, registry = variable.id, next(iter(others))
        if not (metric and isinstance(statement, ast.If) and len(statement.body) == 1
                and len(statement.orelse) == 1 and isinstance(other := statement.orelse[0], ast.If)
                and len(other.body) == 1):
            continue
        if not all(isinstance(branch.test, ast.Compare) and dotted(branch.test.left) == metric
                   and len(branch.test.ops) == 1 and isinstance(branch.test.ops[0], (ast.Gt, ast.GtE))
                   for branch in (statement, other)):
            continue
        calls = [branch.body[0].value if isinstance(branch.body[0], ast.Expr) else None
                 for branch in (statement, other)]
        if not all(isinstance(call, ast.Call) and not call.keywords and call.args
                   and dotted(call.args[0]) == key for call in calls):
            continue
        callee = dotted(calls[0].func)
        if not callee.startswith("self.") or dotted(calls[1].func) != callee:
            continue
        dispatch = methods.get(callee.removeprefix("self."))
        if not dispatch:
            continue
        parameters = [arg.arg for arg in dispatch.args.args[1:]]
        for index, parameter in enumerate(parameters):
            if not terms <= set(words(parameter)) or not all(len(call.args) == len(parameters) for call in calls):
                continue
            left, right = (dotted(call.args[index]) for call in calls)
            if left and right and left != right and left.rpartition(".")[0] == right.rpartition(".")[0]:
                return registry
    return None


def registered_counter_group(source, owner, claim):
    """Connect registration, same-key counter update and threshold selection."""
    registry_terms, counter_terms, outcome_terms = claim
    _, module_names, _ = bindings(source.tree, source.path)
    _, stable, _ = bindings(owner, source.path)
    if owner.name not in module_names or owner.decorator_list or owner.keywords:
        return []
    methods = {method.name: method for method in owner.body
               if isinstance(method, ast.FunctionDef) and method.name in stable and not method.decorator_list
               and method.args.args and method.args.args[0].arg == "self"
               and not replaced_method(source.tree, method.name, float("inf"), owner.name)}
    groups = []
    for update in methods.values():
        parameters = {arg.arg for arg in update.args.args[1:]}
        for write, follow in zip(update.body, update.body[1:]):
            if not (isinstance(write, ast.AugAssign) and isinstance(write.op, ast.Add)
                    and isinstance(follow, ast.Expr) and isinstance(call := follow.value, ast.Call)
                    and len(call.args) == 1 and not call.keywords):
                continue
            counter, key = keyed_member(write.target)
            callee = dotted(call.func)
            if (not counter.startswith("self.") or not counter_terms & set(words(counter))
                    or key not in parameters or dotted(write.value) not in parameters
                    or not callee.startswith("self.") or dotted(call.args[0]) != key):
                continue
            decision = methods.get(callee.removeprefix("self."))
            if decision is None or len(decision.args.args) != 2:
                continue
            registry = keyed_threshold_decision(decision, methods, decision.args.args[1].arg, counter, outcome_terms, source.path)
            if registry is None:
                continue
            for registration in methods.values():
                if counter_registration(registration, registry, counter, registry_terms):
                    groups.append([(owner.name + "." + node.name, source, node)
                                   for node in (registration, update, decision)])
                    if len(groups) > 1:
                        return []
    return groups[0] if groups else []


def field_origin_request(question):
    """Extract a named owner's state and the explicitly claimed input."""
    match = re.fullmatch(
        r"\s*(?:where|how)\s+does\s+`?(?P<owner>[A-Za-z_]\w*)`?\s+"
        r"(?:derive|infer|compute|calculate)\s+(?:the\s+)?(?P<field>[\w -]+?)\s+from\s+"
        r"(?:the\s+)?(?P<input>[\w -]+?)[.?!]?\s*",
        question, re.I,
    )
    if match and match["owner"][0].isupper():
        field = set(words(match["field"]))
        if field & {"attribute", "counter", "cursor", "field", "offset", "position", "state"}:
            return match["owner"], field, set(words(match["input"]))
    return None


def field_input_reference(method, expression, before, stable, path, depth=0):
    """Trace a direct reference through stable aliases and integer offsets."""
    if depth >= 5:
        return ""
    if isinstance(expression, ast.BinOp) and isinstance(expression.op, (ast.Add, ast.Sub)):
        if isinstance(expression.right, ast.Constant) and type(expression.right.value) is int:
            expression = expression.left
        else:
            return ""
    reference = dotted(expression)
    root = reference.partition(".")[0]
    if root in stable:
        for node in local_nodes(method):
            if (isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del))
                    and node.lineno < before):
                written = dotted(node)
                if reference == written or reference.startswith(written + "."):
                    return ""
        return reference
    if isinstance(expression, ast.Name):
        value = assigned_value(method, expression.id, before, path)
        if value is not None:
            return field_input_reference(method, value, value.lineno, stable, path, depth + 1)
    return ""


def field_origin_group(source, owner, field, origin):
    """Require a data dependency from the named input to a direct instance write."""
    _, module_stable, _ = bindings(source.tree, source.path)
    if owner.name not in module_stable or owner.decorator_list:
        return []
    matches = []
    _, owner_stable, _ = bindings(owner, source.path)
    for method in owner.body:
        if (type(method) is not ast.FunctionDef or method.name not in owner_stable
                or method.decorator_list or not (positional := [*method.args.posonlyargs, *method.args.args])
                or replaced_method(source.tree, method.name, float("inf"), owner.name)):
            continue
        receiver = positional[0].arg
        parameters = {arg.arg for arg in (*positional, *method.args.kwonlyargs)}
        stable_parameters = parameters & bindings(method, source.path)[1]
        if receiver not in stable_parameters:
            continue
        for stmt in method.body:
            if isinstance(stmt, (ast.Return, ast.Raise)):
                break
            if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
                continue
            dest = stmt.targets[0]
            if (not isinstance(dest, ast.Attribute) or dotted(dest.value) != receiver
                    or not field <= set(words(dest.attr))):
                continue
            reference = field_input_reference(method, stmt.value, stmt.lineno, stable_parameters, source.path)
            if reference and reference != dotted(dest) and origin <= set(words(reference)):
                matches.append((owner.name + "." + method.name, source, method))
                break
    return matches if len(matches) == 1 else []


def cursor_transition_request(question):
    """Compile a selector change with two linked iterator/cursor effects."""
    match = re.fullmatch(
        r"\s*(?:show|find|explain)\s+how\s+(?:the\s+)?(?P<owner>[\w-]+)\s+"
        r"`?(?P<selector>[A-Za-z_]\w*)`?\s+changes\s+affect\s+"
        r"(?:the\s+)?iteration\s+order\s+and\s+(?:the\s+)?committed\s+(?:position|cursor)[.?!]?\s*",
        question, re.I,
    )
    return (set(words(match["owner"])), match["selector"].lower()) if match else None


def reset_on_change(function, selector, path):
    receiver = function.args.args[0].arg
    field = f"{receiver}.{selector}"
    _, stable, _ = bindings(function, path)
    if receiver not in stable:
        return None
    for branch in function.body:
        if isinstance(branch, (ast.Return, ast.Raise)):
            break
        if not isinstance(branch, ast.If) or branch.orelse or not isinstance(test := branch.test, ast.Compare):
            continue
        if len(test.ops) != 1 or not isinstance(test.ops[0], ast.NotEq):
            continue
        names = {dotted(test.left), dotted(test.comparators[0])}
        arguments = {argument.arg for argument in (*function.args.args[1:], *function.args.kwonlyargs)}
        if field not in names or len(names) != 2 or not (names - {field}) <= arguments:
            continue
        parameter, = names - {field}
        if parameter not in stable:
            continue
        assignments = {}
        for statement in branch.body:
            if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
                break
            target, = statement.targets
            value = statement.value
            pairs = (zip(target.elts, value.elts)
                     if isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple)
                     and len(target.elts) == len(value.elts) else [(target, value)])
            for member, updated in pairs:
                assignments[dotted(member)] = updated
        else:
            if dotted(assignments.get(field)) != parameter:
                continue
            counters = {name.removeprefix(receiver + ".") for name, value in assignments.items()
                        if name.startswith(receiver + ".") and name != field
                        and isinstance(value, ast.Constant) and type(value.value) is int and value.value == 0}
            if len(counters) == 1:
                return next(iter(counters))
    return None


def iterator_cursor_bound(function, selector, cursor, module_names, path):
    receiver = function.args.args[0].arg
    _, stable, local = bindings(function, path)
    if "range" in module_names | local or receiver not in stable:
        return None
    ordered = set()
    for statement in function.body:
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and isinstance(target := statement.targets[0], ast.Name) and target.id in stable
                and any(isinstance(node, ast.Attribute) and dotted(node) == f"{receiver}.{selector}"
                        for node in ast.walk(statement.value))):
            ordered.add(target.id)
        if (not isinstance(statement, ast.For) or not isinstance(statement.target, ast.Name)
                or statement.target.id not in stable):
            continue
        iterator = statement.iter
        if (not isinstance(iterator, ast.Call) or dotted(iterator.func) != "range"
                or len(iterator.args) != 2 or iterator.keywords
                or dotted(iterator.args[0]) != f"{receiver}.{cursor}"):
            continue
        indices = {statement.target.id}
        for line in statement.body:
            if (isinstance(line, ast.Assign) and len(line.targets) == 1
                    and isinstance(target := line.targets[0], ast.Name) and target.id in stable
                    and any(isinstance(node, ast.Name) and node.id in indices for node in ast.walk(line.value))):
                indices.add(target.id)
            if (isinstance(line, ast.Expr) and isinstance(emitted := line.value, ast.Yield)
                    and isinstance(item := emitted.value, ast.Subscript) and dotted(item.value) in ordered
                    and any(isinstance(node, ast.Name) and node.id in indices for node in ast.walk(item.slice))):
                bound = dotted(iterator.args[1])
                if bound.startswith(receiver + "."):
                    return bound.removeprefix(receiver + ".")
    return None


def advances_bounded_cursor(function, cursor, upper):
    receiver = function.args.args[0].arg
    field = f"{receiver}.{cursor}"
    if len(function.body) != 2 or len(function.args.args) != 2:
        return False
    incoming = function.args.args[1].arg
    guard, write = function.body
    if (not isinstance(guard, ast.If) or guard.orelse or len(guard.body) != 1
            or not isinstance(guard.body[0], ast.Raise)
            or not isinstance(write, ast.Assign) or len(write.targets) != 1
            or dotted(write.targets[0]) != field or dotted(write.value) != incoming):
        return False
    condition = guard.test
    tests = condition.values if isinstance(condition, ast.BoolOp) and isinstance(condition.op, ast.Or) else [condition]
    return any(
        isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not)
        and isinstance(check := test.operand, ast.Compare)
        and len(check.ops) == 2 and all(isinstance(op, ast.LtE) for op in check.ops)
        and dotted(check.left) == field and [dotted(value) for value in check.comparators]
        == [incoming, f"{receiver}.{upper}"]
        for test in tests
    )


def cursor_methods(source, owner):
    _, module_stable, module_names = bindings(source.tree, source.path)
    _, stable, _ = bindings(owner, source.path)
    if owner.name not in module_stable or owner.keywords or owner.decorator_list:
        return [], module_names
    methods = [method for method in owner.body
               if isinstance(method, ast.FunctionDef) and method.name in stable and not method.decorator_list
               and method.args.args and not replaced_method(source.tree, method.name, float("inf"), owner.name)]
    return methods, module_names


def cursor_iterator_request(question):
    """Identify a request to compare iteration with a committed position change."""
    match = re.fullmatch(
        r"\s*(?:does|can|will)\s+(?:(?:merely|simply|just)\s+)?iterating\s+"
        r"(?:over\s+)?(?:the\s+)?(?P<owner>[\w-]+(?:\s+[\w-]+){0,4})\s+"
        r"(?:advance|change|update|move)\s+(?:(?:its|the)\s+)?"
        r"committed\s+(?:cursor|position|offset)[.?!]?\s*",
        question, re.I,
    )
    return set(words(match["owner"])) if match else None


def cursor_iterator_group(source, owner):
    """Cite the iterator and a bounded writer of its actual range-start field."""
    methods, module_names = cursor_methods(source, owner)
    iterator = next((method for method in methods if method.name == "__iter__"), None)
    if iterator is None:
        return []
    receiver = iterator.args.args[0].arg
    _, stable, local = bindings(iterator, source.path)
    if receiver not in stable or "range" in module_names | local:
        return []
    bounds = set()
    for stmt in iterator.body:
        if not isinstance(stmt, ast.For) or not isinstance(call := stmt.iter, ast.Call):
            continue
        if (dotted(call.func) != "range" or len(call.args) != 2 or call.keywords
                or not any(isinstance(node, (ast.Yield, ast.YieldFrom))
                           for node in local_nodes(ast.Module(body=stmt.body, type_ignores=[])))):
            continue
        left, right = call.args
        if (isinstance(left, ast.Attribute) and isinstance(right, ast.Attribute)
                and dotted(left.value) == dotted(right.value) == receiver and left.attr != right.attr):
            bounds.add((left.attr, right.attr))
    if len(bounds) != 1:
        return []
    cursor, upper = bounds.pop()
    writers = [method for method in methods if advances_bounded_cursor(method, cursor, upper)]
    if len(writers) != 1:
        return []
    return [(owner.name + "." + method.name, source, method) for method in (iterator, writers[0])]


def cursor_transition_group(source, owner, selector):
    """Bind reset, iteration and monotonic advancement through one instance cursor."""
    methods, module_names = cursor_methods(source, owner)
    iterator = next((method for method in methods if method.name == "__iter__"), None)
    if iterator is None:
        return []
    groups = []
    for reset in methods:
        cursor = reset_on_change(reset, selector, source.path)
        if cursor is None:
            continue
        upper = iterator_cursor_bound(iterator, selector, cursor, module_names, source.path)
        if upper is None:
            continue
        for advance in methods:
            if advances_bounded_cursor(advance, cursor, upper):
                groups.append([(owner.name + "." + method.name, source, method)
                               for method in (reset, iterator, advance)])
                if len(groups) > 1:
                    return []
    return groups[0] if groups else []


def fresh_identity_request(question):
    """Identify a claimed new hash on a named copy operation."""
    return re.fullmatch(
        r"\s*(?:show|find|locate)\s+`?(?P<name>[A-Za-z_]\w*(?:\.\w+)+)`?\s+"
        r"(?:producing|computing|generating|creating)\s+(?:a\s+)?(?:new|fresh)\s+"
        r"(?:hash identity|identity hash|hash|digest)\s+(?:for|from|of)\s+[^?;]+[.?!]?\s*",
        question, re.I,
    )


def preserves_copy_identity(source, owner, method):
    """Recognize reconstruction of the same record wrapper with its original ID."""
    imports, stable, _ = bindings(source.tree, source.path)
    if (owner.name not in stable or owner.bases or owner.keywords or len(owner.decorator_list) != 1
            or method.decorator_list or not method.args.args):
        return False
    decorator = owner.decorator_list[0]
    if isinstance(decorator, ast.Call):
        if decorator.args or any(item.arg != "frozen" for item in decorator.keywords):
            return False
        decorator = decorator.func
    head, dot, tail = dotted(decorator).partition(".")
    if imports.get(head, "") + dot + tail != "dataclasses.dataclass":
        return False
    if any(isinstance(member, FUNCTION) and member.name in {"__init__", "__new__", "__post_init__"}
           for member in owner.body):
        return False
    members = [member for member in owner.body
               if isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name)]
    for member in members:
        annotation = member.annotation.value if isinstance(member.annotation, ast.Subscript) else member.annotation
        name = dotted(annotation)
        base, dot, tail = name.partition(".")
        qualified = imports.get(base, base) + dot + tail
        if qualified.rsplit(".", 1)[-1] in {"ClassVar", "InitVar", "KW_ONLY"} or isinstance(member.value, ast.Call):
            return False
    fields = [member.target.id for member in members]
    identity_fields = [field for field in fields
                       if set(words(field)) & {"id", "identity", "digest", "hash"}]
    if len(fields) != len(set(fields)) or len(identity_fields) != 1:
        return False
    body = method.body[int(ast.get_docstring(method) is not None):]
    if (len(body) != 2 or not isinstance(body[0], ast.Assign)
            or len(body[0].targets) != 1 or not isinstance(body[0].targets[0], ast.Name)
            or not isinstance(body[0].value, ast.Call) or not isinstance(body[1], ast.Return)):
        return False
    copy = body[0].targets[0].id
    wrapper = body[1].value
    _, local_stable, local_names = bindings(method, source.path)
    if (not isinstance(wrapper, ast.Call) or dotted(wrapper.func) != owner.name
            or owner.name in local_names or copy not in local_stable or len(wrapper.args) > len(fields)):
        return False
    arguments = dict(zip(fields, wrapper.args))
    for keyword in wrapper.keywords:
        if keyword.arg not in fields or keyword.arg in arguments:
            return False
        arguments[keyword.arg] = keyword.value
    receiver = method.args.args[0].arg
    field, = identity_fields
    return (receiver in local_stable and any(dotted(value) == copy for value in arguments.values())
            and dotted(arguments.get(field)) == f"{receiver}.{field}")


def record_projection_request(question):
    """Compile a request for a named schema and one explicitly described copy."""
    match = re.fullmatch(
        r"\s*(?:show|find|locate)\s+(?:the\s+)?(?:full|all)\s+"
        r"`?(?P<owner>[A-Za-z_]\w*(?:\.\w+)*)`?\s+fields\s+and\s+(?:the\s+)?"
        r"(?P<view>[\w -]+?)\s+(?:copy|projection|view)[.?!]?\s*",
        question, re.I,
    )
    return (match["owner"], set(words(match["view"]))) if match else None


def projected_member(expression, wrappers):
    """Recover the field read by an identity copy or simple collection copy."""
    while isinstance(expression, ast.Call):
        if (dotted(expression.func) not in wrappers or len(expression.args) != 1
                or expression.keywords):
            return ""
        expression = expression.args[0]
    if isinstance(expression, ast.GeneratorExp):
        if len(expression.generators) != 1:
            return ""
        step = expression.generators[0]
        if (step.ifs or step.is_async or not isinstance(step.target, ast.Name)
                or projected_member(expression.elt, wrappers) != step.target.id):
            return ""
        expression = step.iter
    return dotted(expression)


def record_projection_group(source, record, view_terms, *, selected_method=None):
    """Link a dataclass declaration to a returned, field-preserving projection."""
    imports, stable, names = bindings(source.tree, source.path)
    if record.name not in stable or record.bases or record.keywords or len(record.decorator_list) != 1:
        return None
    decorator = record.decorator_list[0]
    if isinstance(decorator, ast.Call):
        if (decorator.args or any(key.arg != "frozen" or not isinstance(key.value, ast.Constant)
                                  for key in decorator.keywords)):
            return None
        decorator = decorator.func
    head, dot, tail = dotted(decorator).partition(".")
    if imports.get(head, "") + dot + tail != "dataclasses.dataclass":
        return None
    if any(isinstance(member, FUNCTION) and member.name in {"__init__", "__post_init__"}
           for member in record.body):
        return None
    members = [member for member in record.body
               if isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name)]
    fields = {member.target.id for member in members}
    if not fields or len(fields) != len(members):
        return None
    required = {member.target.id for member in members if member.value is None}
    matches = []
    for owner in source.tree.body:
        if not isinstance(owner, ast.ClassDef) or owner.name not in stable or owner is record:
            continue
        slots = {member.target.id for member in owner.body
                 if isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name)
                 and dotted(member.annotation) == record.name}
        if not slots:
            continue
        _, member_names, _ = bindings(owner, source.path)
        for method in owner.body:
            if selected_method is not None and method is not selected_method:
                continue
            if (not isinstance(method, ast.FunctionDef) or method.name not in member_names
                    or method.decorator_list or not method.args.args):
                continue
            description = method.name + " " + (ast.get_docstring(method) or "")
            if not view_terms <= set(words(description)):
                continue
            body = method.body[int(ast.get_docstring(method) is not None):]
            if (len(body) != 2 or not isinstance(assignment := body[0], ast.Assign)
                    or len(assignment.targets) != 1 or not isinstance(assignment.targets[0], ast.Name)
                    or not isinstance(body[1], ast.Return)):
                continue
            constructor = assignment.value
            _, local_stable, local = bindings(method, source.path)
            if (not isinstance(constructor, ast.Call) or dotted(constructor.func) != record.name
                    or constructor.args or record.name in local):
                continue
            arguments = {key.arg: key.value for key in constructor.keywords}
            if (len(arguments) != len(constructor.keywords) or not required <= arguments.keys() < fields):
                continue
            value = assignment.targets[0].id
            returned = body[1].value
            wrapper = (isinstance(returned, ast.Call) and dotted(returned.func) == owner.name
                       and owner.name not in local and any(dotted(arg) == value for arg in returned.args))
            if value not in local_stable or (dotted(returned) != value and not wrapper):
                continue
            copies = {key: projected_member(expr, {"dict", "list", "set", "tuple"} - names - local)
                      for key, expr in arguments.items()}
            receiver = method.args.args[0].arg
            if any(all(path == f"{receiver}.{slot}.{key}" for key, path in copies.items()) for slot in slots):
                if not replaced_method(source.tree, method.name, float("inf"), owner.name):
                    matches.append((owner.name + "." + method.name, method))
    return (members[-1].end_lineno, *matches[0]) if len(matches) == 1 else None


def calendar_reset_request(question):
    """Recognize a reset of named instance state keyed by a calendar period."""
    return re.fullmatch(
        r"\s*(?:find|show|locate)\s+`?(?P<owner>[A-Za-z_]\w*)`?\s+"
        r"(?:resetting|that\s+resets|resets)\s+`?(?P<field>[A-Za-z_]\w*)`?\s+"
        r"(?:automatically\s+)?(?:at|on)\s+(?:a\s+|each\s+|every\s+)?"
        r"(?:calendar[ -])?(?P<period>month|year)\s+boundary[.?!]?\s*",
        question, re.I,
    )


def selects_calendar_period(expression, day, period):
    """A month key includes the year, so skipped years also count as changes."""
    pieces = [day + ".year"]
    if period == "month":
        pieces.append(day + ".month")
        return isinstance(expression, ast.Tuple) and [dotted(value) for value in expression.elts] == pieces
    return dotted(expression) == pieces[0]


def zeroes_state(expression):
    if isinstance(expression, ast.Constant):
        return type(expression.value) in (int, float) and expression.value == 0
    return isinstance(expression, ast.Dict) and not expression.keys


def calendar_reset_group(source, owner, field, period):
    """Find one clock-derived period comparison with a reset and key update."""
    imports, stable, _ = bindings(source.tree, source.path)
    if owner.name not in stable or owner.decorator_list:
        return []
    _, members, _ = bindings(owner, source.path)
    candidates = []
    for method in owner.body:
        if (not isinstance(method, ast.FunctionDef) or method.name not in members
                or method.decorator_list or not method.args.args
                or replaced_method(source.tree, method.name, float("inf"), owner.name)):
            continue
        receiver = method.args.args[0].arg
        _, stable, local = bindings(method, source.path)
        if receiver not in stable:
            continue
        dates = set()
        keys = set()
        for stmt in method.body:
            if isinstance(stmt, (ast.Return, ast.Raise)):
                break
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                name = dotted(stmt.targets[0])
                if name not in stable:
                    continue
                value = stmt.value
                if isinstance(value, ast.Call) and not value.args and not value.keywords:
                    head, dot, tail = dotted(value.func).partition(".")
                    if head not in local and imports.get(head, "") + dot + tail in {
                        "datetime.date.today", "datetime.datetime.now", "datetime.datetime.utcnow",
                    }:
                        dates.add(name)
                if any(selects_calendar_period(value, day, period) for day in dates):
                    keys.add(name)
                continue
            if (not isinstance(stmt, ast.If) or stmt.orelse
                    or not isinstance(check := stmt.test, ast.Compare)
                    or len(check.ops) != 1 or not isinstance(check.ops[0], ast.NotEq)):
                continue
            operands = {dotted(check.left), dotted(check.comparators[0])}
            incoming = operands & keys
            if len(operands) != 2 or len(incoming) != 1:
                continue
            key, = incoming
            saved, = operands - incoming
            target = receiver + "." + field
            if not saved.startswith(receiver + ".") or saved.count(".") != 1 or saved == target:
                continue
            if len(stmt.body) != 2 or not all(isinstance(write, ast.Assign) and len(write.targets) == 1
                                              for write in stmt.body):
                continue
            writes = {dotted(write.targets[0]): write.value for write in stmt.body}
            if set(writes) == {target, saved} and zeroes_state(writes[target]) and dotted(writes[saved]) == key:
                candidates.append((owner.name + "." + method.name, source, method))
                break
    return candidates if len(candidates) == 1 else []


def daily_deduplication_request(question):
    """Identify a request for day-keyed duplicate suppression on a named class."""
    match = re.fullmatch(
        r"\s*(?:find|show|locate)\s+(?:the\s+)?`?(?P<owner>[A-Za-z_]\w*(?:\.\w+)*)`?\s+"
        r"daily\s+(?:deduplication|duplicate suppression)\s+state\s+"
        r"(?:preventing|that prevents|that suppresses)\s+(?:repeated|duplicate)\s+"
        r"(?P<event>[\w -]+)[.?!]?\s*",
        question, re.I,
    )
    return (match["owner"], set(words(match["event"]))) if match else None


def daily_event_guards(source, method, receiver, collections, event_terms):
    """Bind a per-day key, guard, recording operation and matching event call."""
    imports, _, _ = bindings(source.tree, source.path)
    _, stable, local = bindings(method, source.path)

    def target(call):
        if not isinstance(call, ast.Call):
            return ""
        head, dot, tail = dotted(call.func).partition(".")
        return imports.get(head, "") + dot + tail if head not in local else ""

    def day(expr):
        if target(expr) == "datetime.date.today" and not expr.args and not expr.keywords:
            return True
        return (isinstance(expr, ast.Call) and not expr.args and not expr.keywords
                and isinstance(expr.func, ast.Attribute) and expr.func.attr == "date"
                and target(expr.func.value) in {"datetime.datetime.now", "datetime.datetime.utcnow"})

    keys = set()
    statements = method.body
    for index, stmt in enumerate(statements):
        if isinstance(stmt, (ast.Return, ast.Raise)):
            break
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and dotted(stmt.targets[0]) in stable:
            components = stmt.value.elts if isinstance(stmt.value, ast.Tuple) else [stmt.value]
            if any(day(part) for part in components):
                keys.add(dotted(stmt.targets[0]))
        if (not isinstance(stmt, ast.If) or stmt.orelse or len(stmt.body) != 1
                or not isinstance(stmt.body[0], ast.Return) or stmt.body[0].value is not None):
            continue
        check = stmt.test
        if (not isinstance(check, ast.Compare) or len(check.ops) != 1
                or not isinstance(check.ops[0], ast.In) or dotted(check.left) not in keys):
            continue
        seen = dotted(check.comparators[0])
        if seen not in collections or not seen.startswith(receiver + "."):
            continue
        remainder = statements[index+1:index+3]
        if len(remainder) != 2 or not all(isinstance(line, ast.Expr) and isinstance(line.value, ast.Call)
                                         for line in remainder):
            continue
        remember, emit = (line.value for line in remainder)
        if (dotted(remember.func) == seen + ".add" and len(remember.args) == 1
                and not remember.keywords and dotted(remember.args[0]) == dotted(check.left)
                and event_terms <= set(words(dotted(emit.func)))):
            return True
    return False


def daily_deduplication_group(source, owner, event_terms):
    """Find local initialized state that suppresses repeated emissions for a date."""
    _, module_stable, module_names = bindings(source.tree, source.path)
    _, members, _ = bindings(owner, source.path)
    if (owner.name not in module_stable or owner.decorator_list or owner.keywords
            or "set" in module_names):
        return []
    methods = [node for node in owner.body if isinstance(node, ast.FunctionDef)
               and node.name in members and not node.decorator_list and node.args.args]
    init = next((node for node in methods if node.name == "__init__"), None)
    if init is None or "set" in bindings(init, source.path)[2]:
        return []
    receiver = init.args.args[0].arg
    members_initialized = set()
    for entry in init.body:
        if (isinstance(entry, ast.Assign) and len(entry.targets) == 1
                and isinstance(entry.targets[0], ast.Attribute) and dotted(entry.targets[0].value) == receiver
                and isinstance(entry.value, ast.Call) and dotted(entry.value.func) == "set"
                and not entry.value.args and not entry.value.keywords):
            members_initialized.add(entry.targets[0].attr)
    if not members_initialized:
        return []
    matches = []
    for method in methods:
        receiver = method.args.args[0].arg
        if method is not init and daily_event_guards(
            source, method, receiver, {receiver + "." + name for name in members_initialized}, event_terms,
        ):
            matches.append(method)
    if len(matches) != 1 or any(replaced_method(source.tree, node.name, float("inf"), owner.name)
                                 for node in (init, matches[0])):
        return []
    return [(owner.name + ".__init__", source, init),
            (owner.name + "." + matches[0].name, source, matches[0])]


def source_priority_request(question):
    """Compile an existence-conditioned source precedence question."""
    match = re.fullmatch(
        r"\s*(?:when|if)\s+(?:both\s+)?(?P<first>[\w-]+)\s+and\s+(?P<second>[\w-]+)\s+"
        r"(?:files?\s+)?(?:both\s+)?exist\s*,?\s+which\s+"
        r"(?P<product>[\w -]+?)\s+source\s+(?:wins|takes precedence|is used first)[.?!]?\s*",
        question,
        re.I,
    )
    if not match:
        return None
    return (match["first"].lower(), match["second"].lower()), set(words(match["product"]))


def existing_source_guard(branch):
    if not isinstance(branch, ast.If) or branch.orelse:
        return None
    existence = branch.test
    truth_guard = None
    if isinstance(existence, ast.BoolOp):
        if not isinstance(existence.op, ast.And) or len(existence.values) != 2:
            return None
        truth_guard, existence = existence.values
        if not isinstance(truth_guard, ast.Name):
            return None
    if (not isinstance(existence, ast.Call) or existence.args or existence.keywords
            or not isinstance(existence.func, ast.Attribute) or existence.func.attr not in {"exists", "is_file"}
            or not isinstance(path := existence.func.value, ast.Name)
            or (truth_guard is not None and truth_guard.id != path.id)):
        return None
    return path.id


def returns_from_source(branch, path):
    """Require a terminal return with an executable dependency on the selected path."""
    sources = {path}

    def depends(value):
        return value is not None and any(
            isinstance(node, ast.Name) and node.id in sources for node in ast.walk(value)
        )

    for statement in branch.body[:-1]:
        if isinstance(statement, (ast.Return, ast.Raise)):
            return False
        if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
            subtree = ast.Module(body=[statement], type_ignores=[])
            if any(isinstance(node, ast.Return) and not depends(node.value) for node in local_nodes(subtree)):
                return False
            continue
        target = statement.targets[0]
        if not isinstance(target, ast.Name):
            continue
        if depends(statement.value):
            sources.add(target.id)
        else:
            sources.discard(target.id)
    tail = branch.body[-1]
    return isinstance(tail, ast.Return) and depends(tail.value)


def existing_source_priority(function, choices, product):
    """Return the ordered branches when both named sources have direct return paths."""
    result_terms = set(words(function.name + " " + dotted(function.returns)))
    result_terms.update(term[:-2] + "y" for term in tuple(result_terms) if term.endswith("ie"))
    if function.decorator_list or not product <= result_terms:
        return None
    for first, second in zip(function.body, function.body[1:]):
        left, right = existing_source_guard(first), existing_source_guard(second)
        if left and right and left != right:
            names = (set(words(left)), set(words(right)))
            named = any(a in names[0] and b in names[1] for a, b in (choices, choices[::-1]))
            if named and returns_from_source(first, left) and returns_from_source(second, right):
                return first, second
        subtree = ast.Module(body=[first], type_ignores=[])
        if any(isinstance(item, (ast.Return, ast.Raise)) for item in local_nodes(subtree)):
            break
    return None


def progress_request(question):
    """Compile questions about recording progress after a consumer handles work."""
    match = re.fullmatch(
        r"\s*(?:which|what)\s+(?P<owner>[\w]+(?:[ -][\w]+){0,2})\s+(?:API|method)\s+"
        r"(?:records|commits|stores|updates)\s+(?:that\s+)?(?:the\s+)?(?P<actor>\w+)\s+"
        r"(?:(?:has|have)\s+)?(?:already\s+|actually\s+)?"
        r"(?:consumed|processed|handled|completed)\s+(?:the\s+)?(?P<unit>\w+)[.?!]?\s*",
        question,
        re.I,
    )
    if match:
        unit = re.sub(r"(ch|sh|ss|x|z)es$", r"\1", match["unit"].lower())
        units = set(words(unit))
        units.update(word[:-1] for word in tuple(units) if word.endswith("s"))
        return set(words(match["owner"])), match["actor"].lower(), units
    return None


def exact_type_guards(source, caller, owner):
    """Find top-level rejection guards for stable local receivers."""
    _, _, module_names = bindings(source.tree, source.path)
    _, stable, local = bindings(caller, source.path)
    if "type" in local | module_names or caller.decorator_list:
        return {}
    result = {}
    ambiguous = set()
    for statement in caller.body:
        if (not isinstance(statement, ast.If) or statement.orelse
                or len(statement.body) != 1 or not isinstance(statement.body[0], ast.Raise)):
            continue
        condition = statement.test
        alternatives = (condition.values if isinstance(condition, ast.BoolOp)
                        and isinstance(condition.op, ast.Or) else [condition])
        for check in alternatives:
            if (not isinstance(check, ast.Compare) or len(check.ops) != 1
                    or not isinstance(check.ops[0], ast.IsNot)):
                continue
            call, cls = check.left, check.comparators[0]
            if (not isinstance(call, ast.Call) or dotted(call.func) != "type"
                    or len(call.args) != 1 or call.keywords or not isinstance(call.args[0], ast.Name)):
                continue
            receiver = call.args[0].id
            name = dotted(cls)
            if not name or receiver not in stable:
                continue
            assignment = assigned_value(caller, receiver, statement.lineno, source.path)
            if assignment is None:
                continue
            if receiver in result and result[receiver][0] != name:
                ambiguous.add(receiver)
            if any(isinstance(node, (ast.Global, ast.Nonlocal)) and receiver in node.names
                   for node in local_nodes(caller)):
                continue
            result[receiver] = name, statement, assignment
    return {receiver: guard for receiver, guard in result.items()
            if receiver not in ambiguous and owner <= set(words(guard[0].rsplit(".", 1)[-1]))}


def progress_store(method, units):
    """Recognize an argument copied into a matching receiver state attribute."""
    args = method.args
    if (len(args.args) != 2 or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg
            or isinstance(method, ast.AsyncFunctionDef)):
        return False
    lines = method.body[int(ast.get_docstring(method) is not None):]
    if not lines or not isinstance(store := lines[-1], ast.Assign) or len(store.targets) != 1:
        return False
    dest = store.targets[0]
    if (not isinstance(dest, ast.Attribute) or dotted(dest.value) != args.args[0].arg
            or dotted(store.value) != args.args[1].arg or not units & set(words(dest.attr))):
        return False
    return all(isinstance(line, ast.If) and not line.orelse and len(line.body) == 1
               and isinstance(line.body[0], ast.Raise) for line in lines[:-1])


def progress_calls(source, caller, actor, guards):
    """Yield cursor updates after a consumer call in an enumerated loop body."""
    _, _, module_names = bindings(source.tree, source.path)
    _, stable, local = bindings(caller, source.path)
    if "enumerate" in module_names | local:
        return
    for loop in local_nodes(caller):
        if (not isinstance(loop, ast.For) or not isinstance(loop.target, ast.Tuple)
                or len(loop.target.elts) != 2 or not isinstance(loop.target.elts[0], ast.Name)):
            continue
        iterator = loop.iter
        if (not isinstance(iterator, ast.Call) or dotted(iterator.func) != "enumerate"
                or len(iterator.args) != 1 or iterator.keywords):
            continue
        index, items = loop.target.elts
        if index.id not in stable:
            continue
        item_names = {node.id for node in ast.walk(items) if isinstance(node, ast.Name)}
        positions = {index.id}
        processed = False
        for stmt in loop.body:
            if isinstance(stmt, (ast.Break, ast.Continue, ast.Raise, ast.Return)):
                break
            if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id in stable
                    and isinstance(value := stmt.value, ast.BinOp) and isinstance(value.op, ast.Add)):
                # Accept chained additions with the loop index and no calls or
                # attribute reads. A named base remains caller context.
                pending = [value]
                operands = []
                while pending:
                    part = pending.pop()
                    if isinstance(part, ast.BinOp) and isinstance(part.op, ast.Add):
                        pending.extend((part.left, part.right))
                    else:
                        operands.append(part)
                if (sum(dotted(part) == index.id for part in operands) == 1
                        and all(isinstance(part, ast.Name)
                                or (isinstance(part, ast.Constant) and type(part.value) is int)
                                for part in operands)):
                    positions.add(stmt.targets[0].id)
            if not isinstance(stmt, ast.Expr) or not isinstance(call := stmt.value, ast.Call):
                continue
            if not isinstance(call.func, ast.Attribute) or not isinstance(call.func.value, ast.Name):
                continue
            name = call.func.value.id
            effects = {"apply", "complete", "consume", "handle", "process"}
            if (actor in words(name) and name in stable and name not in guards
                    and effects.intersection(words(call.func.attr))
                    and any(dotted(arg) in item_names for arg in call.args)):
                processed = True
            if (processed and name in guards and len(call.args) == 1 and not call.keywords
                    and dotted(call.args[0]) in positions):
                yield loop, call


def progress_group(query, candidates, claim):
    """Follow a bounded set of exact-type guarded calls to a unique state writer."""
    owner, actor, units = claim
    matches = {}
    for source, caller in candidates:
        guards = exact_type_guards(source, caller, owner)
        if not guards:
            continue
        for loop, call in progress_calls(source, caller, actor, guards):
            receiver = call.func.value.id
            cls, guard, assignment = guards[receiver]
            method = call.func.attr
            if (guard.end_lineno >= loop.lineno or guard.end_lineno - assignment.lineno > 12
                    or call.end_lineno - loop.lineno > 40
                    or replaced_method(caller, method, call.lineno, receiver)
                    or replaced_method(caller, method, call.lineno, cls)):
                continue
            try:
                target, definition = static_target(query, source, caller, cls, method=method,
                                                   use_line=guard.lineno, cite_imports=False)
            except Stop:
                continue
            if not progress_store(definition, units):
                continue
            bound_class = next(node for node in target.tree.body
                               if isinstance(node, ast.ClassDef) and definition in node.body)
            if not owner <= set(words(bound_class.name)):
                continue
            key = str(target.path), definition.lineno
            matches.setdefault(key, (bound_class.name + "." + method,
                                     target, definition, source, caller, assignment, guard, loop, call))
            if len(matches) > 1:
                return None
    return next(iter(matches.values()), None)


def eligibility_schema_request(question):
    """Compile coordinated schema and outcome-check requests."""
    match = re.fullmatch(
        r"\s*(?:show|find|locate)\s+(?:the\s+)?(?P<owner>[\w -]+?)\s+"
        r"(?:requirements|policy|criteria)\s+schema\s*,?\s+and\s+(?:all\s+)?"
        r"(?:the\s+)?checks\s+that\s+(?:can\s+)?make\s+(?P<input>[\w -]+?)\s+"
        r"(?P<outcome>ineligible|incompatible|invalid|rejected)[.?!]?\s*",
        question,
        re.I,
    )
    if not match:
        return None
    return set(words(match["owner"])), set(words(match["input"])) - {"the", "a", "an"}, match["outcome"].lower()


def rejection_accumulator(function, outcome, records, local_names):
    """Find the list that both selects the returned outcome and carries its reasons."""
    if function.decorator_list or not function.body or not isinstance(function.body[-1], ast.Return):
        return None
    returned = function.body[-1].value
    if not isinstance(returned, ast.Call) or not isinstance(returned.func, ast.Name):
        return None
    record = returned.func.id
    if record not in records or record in local_names:
        return None
    fields = records[record]
    if len(returned.args) > len(fields) or any(keyword.arg not in fields for keyword in returned.keywords):
        return None
    supplied = dict(zip(fields, returned.args))
    supplied.update((keyword.arg, keyword.value) for keyword in returned.keywords)
    expressions = list(supplied.values())
    for expression in expressions:
        if not isinstance(expression, ast.IfExp):
            continue
        condition = expression.test
        if isinstance(condition, ast.UnaryOp) and isinstance(condition.op, ast.Not):
            collection, accepted, rejected = condition.operand, expression.body, expression.orelse
        else:
            collection, accepted, rejected = condition, expression.orelse, expression.body
        if (isinstance(collection, ast.Name) and isinstance(rejected, ast.Constant)
                and rejected.value == outcome and isinstance(accepted, ast.Constant)
                and isinstance(accepted.value, str) and accepted.value != outcome
                and any(dotted(arg) == collection.id or
                        (isinstance(arg, ast.Call) and dotted(arg.func) in {"list", "tuple"}
                         and len(arg.args) == 1 and not arg.keywords and dotted(arg.args[0]) == collection.id)
                        for arg in expressions)):
            return collection.id
    return None


def eligibility_schema_group(source, definition, subject, outcome):
    """Link a declared policy to the guarded conditions selecting the requested outcome."""
    _, module_stable, _ = bindings(source.tree, source.path)
    if definition.name not in module_stable:
        return []
    fields = {node.target.id for node in definition.body
              if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)}
    if not fields or not subject:
        return []
    records = {
        node.name: [field.target.id for field in node.body
                    if isinstance(field, ast.AnnAssign) and isinstance(field.target, ast.Name)]
        for node in source.tree.body
        if isinstance(node, ast.ClassDef) and node.name in module_stable
    }
    matches = []
    for evaluator in source.tree.body:
        if not isinstance(evaluator, FUNCTION) or evaluator.name not in module_stable:
            continue
        parameters = [arg.arg for arg in (*evaluator.args.posonlyargs, *evaluator.args.args,
                                          *evaluator.args.kwonlyargs)
                      if dotted(arg.annotation) == definition.name]
        if len(parameters) != 1:
            continue
        policy = parameters[0]
        _, stable, locals_ = bindings(evaluator, source.path)
        reasons = rejection_accumulator(evaluator, outcome, records, locals_)
        if not reasons or not {policy, reasons} <= stable or definition.name in locals_:
            continue
        initial = empty_list_assignment(evaluator, reasons)
        if initial is None:
            continue
        guards = []
        for condition in local_nodes(evaluator):
            if not isinstance(condition, ast.If) or condition.lineno <= initial.end_lineno:
                continue
            if any(isinstance(line, ast.Expr) and isinstance(call := line.value, ast.Call)
                   and dotted(call.func) == reasons + ".append" and len(call.args) == 1 and not call.keywords
                   for line in condition.body):
                guards.append(condition.test)
        if not any(subject <= set(words(ast.unparse(test)))
                   and any(isinstance(node, ast.Name) for node in ast.walk(test)) for test in guards):
            continue
        if not any(isinstance(node, ast.Attribute) and dotted(node.value) == policy and node.attr in fields
                   for guard in guards for node in ast.walk(guard)):
            continue
        matches.append(evaluator)
    if len(matches) != 1:
        return []
    evaluator = matches[0]
    return [(definition.name, source, definition), (evaluator.name, source, evaluator)]


def diagnostic_representation_request(question):
    """Recognize a combined request for an outcome record and its text rendering."""
    match = re.fullmatch(
        r"\s*where\s+(?:is|are)\s+(?:(?:a|an|the)\s+)?(?P<subject>[\w -]+?)\s+"
        r"(?:represented|modeled|stored)\s*,?\s+and\s+how\s+(?:is|are)\s+"
        r"(?:(?:its|their|the)\s+)?(?:human-readable\s+)?"
        r"(?:messages?|(?:message|diagnostic) (?:text|string)|diagnostics?)\s+"
        r"(?:assembled|formatted|built|rendered)[.?!]?\s*",
        question,
        re.I,
    )
    return set(words(match["subject"])) - {"failure", "error", "outcome", "result"} if match else set()


def diagnostic_join_field(method):
    """Find a receiver field rendered by a literal string separator."""
    if method.decorator_list or len(method.args.args) != 1:
        return None
    body = method.body[int(ast.get_docstring(method) is not None):]
    if len(body) != 1 or not isinstance(body[0], ast.Return):
        return None
    join = body[0].value
    if not (isinstance(join, ast.Call) and isinstance(join.func, ast.Attribute)
            and join.func.attr == "join" and isinstance(join.func.value, ast.Constant)
            and isinstance(join.func.value.value, str) and len(join.args) == 1
            and not join.keywords and isinstance(field := join.args[0], ast.Attribute)
            and dotted(field.value) == method.args.args[0].arg):
        return None
    return field.attr


def empty_list_assignment(function, name):
    """Find an empty-list initializer in the function's unconditional body."""
    for stmt in function.body:
        if isinstance(stmt, ast.AnnAssign):
            target = stmt.target
        elif isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
        else:
            continue
        if (dotted(target) == name and isinstance(stmt.value, ast.List)
                and not stmt.value.elts):
            return stmt.value
    return None


def produces_diagnostic_record(source, node, owner, field, status_fields):
    if (not isinstance(node, ast.FunctionDef) or node.decorator_list
            or owner in bindings(node, source.path)[2] or not node.body
            or not isinstance(node.body[-1], ast.Return)):
        return False
    constructor = node.body[-1].value
    if (not isinstance(constructor, ast.Call) or dotted(constructor.func) != owner or constructor.args):
        return False
    provided = {keyword.arg: keyword.value for keyword in constructor.keywords}
    if None in provided or not isinstance(messages := provided.get(field), ast.Name):
        return False
    status = [provided[name] for name in status_fields & provided.keys()]
    if not any(isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.Not)
               and dotted(value.operand) == messages.id for value in status):
        return False
    if messages.id not in bindings(node, source.path)[1]:
        return False
    initial = empty_list_assignment(node, messages.id)
    return (initial is not None
            and any(
                isinstance(call, ast.Call) and initial.end_lineno < call.lineno < constructor.lineno
                and dotted(call.func) == messages.id + ".append"
                and len(call.args) == 1 and not call.keywords
                and (isinstance(call.args[0], ast.JoinedStr)
                     or (isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str)))
                for call in local_nodes(node)
            ))


def diagnostic_representation_group(source, method, subject):
    """Bind one local result declaration, renderer, and diagnostic-producing function."""
    field = diagnostic_join_field(method)
    if not field:
        return []
    imports, stable, _ = bindings(source.tree, source.path)
    owners = [node for node in source.tree.body if isinstance(node, ast.ClassDef) and method in node.body]
    if len(owners) != 1:
        return []
    owner = owners[0]
    if (owner.name not in stable or not subject <= set(words(owner.name + " " + str(source.path)))
            or owner.bases or owner.keywords or len(owner.decorator_list) != 1
            or method.name not in bindings(owner, source.path)[1]
            or replaced_method(source.tree, method.name, float("inf"), owner.name)):
        return []
    decorator = owner.decorator_list[0]
    if (isinstance(decorator, ast.Call)
            and (decorator.args or any(keyword.arg != "frozen" for keyword in decorator.keywords))):
        return []
    if any(isinstance(child, FUNCTION) and child.name == "__init__" for child in owner.body):
        return []
    target = dotted(decorator.func if isinstance(decorator, ast.Call) else decorator)
    head, dot, tail = target.partition(".")
    if imports.get(head, "") + dot + tail != "dataclasses.dataclass":
        return []
    fields = {dotted(node.target): node.annotation for node in owner.body
              if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)}
    if field not in fields:
        return []
    status = {name for name, annotation in fields.items() if dotted(annotation) == "bool"}
    producers = [node for node in source.tree.body
                 if getattr(node, "name", None) in stable
                 and produces_diagnostic_record(source, node, owner.name, field, status)]
    if len(producers) != 1:
        return []
    producer = producers[0]
    return [(owner.name, source, owner), (producer.name, source, producer)]


def environment_dispatch_group(source, owner, backend_terms, words):
    """Bind conditional registration and isolated dispatch to one member collection."""
    imports, module_stable, module_names = bindings(source.tree, source.path)
    _, stable, _ = bindings(owner, source.path)
    if owner.name not in module_stable or owner.decorator_list or "Exception" in module_names:
        return []
    methods = [node for node in owner.body if isinstance(node, ast.FunctionDef)
               and node.name in stable and not node.decorator_list and node.args.args
               and not replaced_method(source.tree, node.name, float("inf"), owner.name)]
    constructor = next((method for method in methods if method.name == "__init__"), None)
    if constructor is None:
        return []
    receiver = constructor.args.args[0].arg
    _, ctor_stable, ctor_names = bindings(constructor, source.path)
    options = set()
    collections = set()
    backend_types = {node.name for node in source.tree.body if isinstance(node, ast.ClassDef)
                     and node.name in module_stable and backend_terms <= set(words(node.name))}
    for stmt in constructor.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.value, ast.Call):
            name = dotted(stmt.targets[0])
            head, dot, tail = dotted(stmt.value.func).partition(".")
            if (name in ctor_stable and head not in ctor_names
                    and imports.get(head, "") + dot + tail in {"os.getenv", "os.environ.get"}
                    and stmt.value.args and isinstance(stmt.value.args[0], ast.Constant)
                    and isinstance(stmt.value.args[0].value, str)):
                options.add(name)
        if not isinstance(stmt, ast.If) or stmt.orelse or dotted(stmt.test) not in options:
            continue
        for line in stmt.body:
            if not isinstance(line, ast.Expr) or not isinstance(call := line.value, ast.Call) or len(call.args) != 1:
                continue
            method = dotted(call.func)
            value = call.args[0]
            if (method.startswith(receiver + ".") and method.endswith(".append") and isinstance(value, ast.Call)
                    and dotted(value.func) in backend_types - ctor_names
                    and dotted(stmt.test) in {dotted(arg) for arg in value.args}):
                collections.add(method.removeprefix(receiver + ".").removesuffix(".append"))
    matches = []
    for method in methods:
        if method is constructor or "Exception" in bindings(method, source.path)[2]:
            continue
        prefix = method.args.args[0].arg + "."
        for loop in method.body:
            if (not isinstance(loop, ast.For) or not isinstance(loop.target, ast.Name)
                    or not (collection := dotted(loop.iter)).startswith(prefix)
                    or collection.removeprefix(prefix) not in collections
                    or len(loop.body) != 1 or not isinstance(guard := loop.body[0], ast.Try)
                    or guard.orelse or guard.finalbody or len(guard.handlers) != 1):
                continue
            handler = guard.handlers[0]
            if dotted(handler.type) != "Exception" or any(
                isinstance(stmt, (ast.Return, ast.Raise, ast.Break)) for stmt in ast.walk(handler)
            ):
                continue
            if (len(guard.body) == 1 and isinstance(guard.body[0], ast.Expr)
                    and isinstance(call := guard.body[0].value, ast.Call)
                    and dotted(call.func).startswith(loop.target.id + ".")):
                matches.append(method)
    if len(matches) != 1:
        return []
    return [(owner.name + ".__init__", source, constructor),
            (owner.name + "." + matches[0].name, source, matches[0])]


def required_key_predicate(node):
    """Recognize a returned list of missing keys from a record and requirements."""
    if not isinstance(node, FUNCTION) or node.decorator_list:
        return False
    body = node.body[int(ast.get_docstring(node) is not None):]
    if not body or not isinstance(body[-1], ast.Return):
        return False
    returned = body[-1].value
    if len(body) == 2 and isinstance(body[0], ast.Assign) and len(body[0].targets) == 1:
        target = body[0].targets[0]
        if isinstance(target, ast.Name) and dotted(returned) == target.id:
            returned = body[0].value
    elif len(body) != 1:
        return False
    if not isinstance(returned, ast.ListComp) or len(returned.generators) != 1:
        return False
    step = returned.generators[0]
    args = {arg.arg for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)}
    required = dotted(step.iter)
    key = dotted(step.target)
    if (not isinstance(step.target, ast.Name) or key != dotted(returned.elt)
            or required not in args or step.is_async or len(step.ifs) != 1):
        return False
    rule = step.ifs[0]
    if not isinstance(rule, ast.Compare) or len(rule.ops) != 1:
        return False
    right = rule.comparators[0]
    records = args - {required, key}
    if isinstance(rule.ops[0], ast.NotIn):
        return dotted(rule.left) == key and dotted(right) in records
    if not (isinstance(rule.ops[0], ast.Is) and isinstance(right, ast.Constant) and right.value is None):
        return False
    getter = rule.left
    return (isinstance(getter, ast.Call) and isinstance(getter.func, ast.Attribute)
            and getter.func.attr == "get" and dotted(getter.func.value) in records
            and len(getter.args) == 1 and dotted(getter.args[0]) == key and not getter.keywords)


def returns_for_single_input(source, node, selector, fields):
    """Check literal result fields when all other inputs have absent defaults."""
    if not isinstance(node, FUNCTION) or node.decorator_list:
        return False
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    defaults = {
        arg.arg: value
        for arg, value in zip(positional[len(positional) - len(args.defaults):], args.defaults)
    }
    defaults.update((arg.arg, value) for arg, value in zip(args.kwonlyargs, args.kw_defaults))
    names = {arg.arg for arg in (*positional, *args.kwonlyargs)}
    absent = names - {selector}
    if (selector not in names or args.vararg or args.kwarg or not fields
            or any(not isinstance(defaults.get(name), ast.Constant) or defaults[name].value is not None
                   for name in absent)):
        return False
    _, module_stable, _ = bindings(source.tree, source.path)
    _, _, local = bindings(node, source.path)
    types = {stmt.name for stmt in source.tree.body if isinstance(stmt, ast.ClassDef)
             and stmt.name in module_stable and not stmt.decorator_list}

    def is_none(value):
        return isinstance(value, ast.Constant) and value.value is None

    for stmt in node.body:
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
            continue
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.value, ast.IfExp):
            target = dotted(stmt.targets[0])
            if target in absent and dotted(stmt.value.test) == target and is_none(stmt.value.orelse):
                continue
        if not isinstance(stmt, ast.If) or stmt.orelse:
            return False
        condition = stmt.test
        first = condition.values[0] if isinstance(condition, ast.BoolOp) and isinstance(condition.op, ast.And) else condition
        if dotted(first) in absent:
            continue
        if (not isinstance(condition, ast.Compare) or dotted(condition.left) != selector
                or len(condition.ops) != 1 or not isinstance(condition.ops[0], ast.IsNot)
                or not is_none(condition.comparators[0]) or len(stmt.body) != 1
                or not isinstance(stmt.body[0], ast.Return)):
            return False
        call = stmt.body[0].value
        if not isinstance(call, ast.Call) or call.args or dotted(call.func) not in types - local:
            return False
        values = {kw.arg: kw.value for kw in call.keywords}
        return (None not in values and len(values) == len(call.keywords)
                and any(dotted(value) == selector for value in values.values())
                and fields <= values.keys()
                and all(isinstance(values[field], ast.Constant) for field in fields))
    return False


def constructor_validation_group(source, owner, validation, field, context, words, guarded):
    """Link a constructor's instance field to the local validator it calls."""
    _, stable, _ = bindings(source.tree, source.path)
    _, members, _ = bindings(owner, source.path)
    if (owner.name not in stable or owner.decorator_list or "__init__" not in members
            or replaced_method(source.tree, "__init__", float("inf"), owner.name)):
        return []
    constructor = next((node for node in owner.body if isinstance(node, ast.FunctionDef)
                        and node.name == "__init__" and not node.decorator_list), None)
    if constructor is None or not (parameters := (*constructor.args.posonlyargs, *constructor.args.args)):
        return []
    if parameters[0].arg not in bindings(constructor, source.path)[1]:
        return []
    receiver = parameters[0].arg + "."
    names = set()
    statements = [stmt for stmt in constructor.body if isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.If))]
    for stmt in statements:
        if not isinstance(stmt, (ast.Assign, ast.AnnAssign)) or not isinstance(stmt.value, ast.Call):
            continue
        target = stmt.targets[0] if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 else (
            stmt.target if isinstance(stmt, ast.AnnAssign) else None
        )
        name = dotted(target)
        helper = stmt.value.func
        if (name.startswith(receiver) and "." not in name[len(receiver):]
                and field <= set(words(name[len(receiver):]))
                and isinstance(helper, ast.Name) and validation <= set(words(helper.id))):
            names.add(helper.id)
    if len(names) != 1 or not context <= set(words(" ".join(ast.unparse(stmt) for stmt in statements))):
        return []
    group = local_helper_group(
        source, constructor, owner.name + ".__init__", lambda name: name in names,
    )
    if len(group) != 2 or not guarded(group[1][2]):
        return []
    return [group[1], group[0]]


def json_codec_group(source, owner, reconstruction_terms, words):
    """Find committed JSON encoding and decoding on the same class."""
    imports, stable, _ = bindings(source.tree, source.path)
    _, members, _ = bindings(owner, source.path)
    if owner not in source.tree.body or owner.name not in stable or owner.decorator_list:
        return []
    methods = [node for node in owner.body if isinstance(node, FUNCTION) and node.name in members
               and not replaced_method(source.tree, node.name, float("inf"), owner.name)]
    encoder, decoder = [], []
    model_context = None
    for method in methods:
        _, _, local = bindings(method, source.path)
        nodes = tuple(local_nodes(method))
        targets = {}
        for call in nodes:
            if not isinstance(call, ast.Call):
                continue
            head, dot, rest = dotted(call.func).partition(".")
            if head in imports and head not in local:
                targets[call] = imports[head] + dot + rest
        if any(isinstance(stmt, ast.Return) and targets.get(stmt.value) == "json.dumps"
               for stmt in method.body):
            encoder.append(method)
        parsed = {stmt.targets[0].id for stmt in nodes
                  if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                  and isinstance(stmt.targets[0], ast.Name)
                  and targets.get(stmt.value) in {"json.load", "json.loads"}}
        if not parsed:
            continue
        if reconstruction_terms:
            related = json_reconstruction_models(source, method, nodes, parsed, stable)
            direct_terms = set(words(ast.unparse(method)))
            if not related:
                continue
            supporting = [model for model in related
                          if reconstruction_terms <= direct_terms | set(words(ast.unparse(model)))]
            if not reconstruction_terms <= direct_terms:
                if len(supporting) != 1:
                    continue
                model_context = supporting[0]
        decoder.append(method)
    if len(encoder) != 1 or len(decoder) != 1 or encoder[0] is decoder[0]:
        return []
    writer = []
    for method in methods:
        positional = (*method.args.posonlyargs, *method.args.args)
        if not positional or method in (encoder[0], decoder[0]):
            continue
        encode = positional[0].arg + "." + encoder[0].name
        if any(
            isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and call.func.attr in {"write", "write_text"}
            and any(isinstance(arg, ast.Call) and dotted(arg.func) == encode for arg in call.args)
            for call in local_nodes(method)
        ):
            writer.append(method)
    if len(writer) > 1:
        return []
    group = [(owner.name + "." + node.name, source, node)
             for node in [*encoder, *writer, *decoder]]
    if model_context is not None:
        group.append((model_context.name, source, model_context))
    return group


def json_reconstruction_models(source, method, nodes, parsed, module_stable):
    """Recognize a local model built by unpacking rows from the decoded value."""
    _, stable, local = bindings(method, source.path)
    rows = {
        item.target.id for item in nodes
        if isinstance(item, (ast.For, ast.comprehension)) and isinstance(item.target, ast.Name)
        and item.target.id in stable and isinstance(item.iter, ast.Subscript)
        and isinstance(item.iter.value, ast.Name) and item.iter.value.id in parsed & stable
    }
    constructors = {
        item.func.id for item in nodes if isinstance(item, ast.Call)
        and isinstance(item.func, ast.Name) and item.func.id not in local
        and any(kw.arg is None and isinstance(kw.value, ast.Name) and kw.value.id in rows
                for kw in item.keywords)
    }
    return [item for item in source.tree.body if isinstance(item, ast.ClassDef)
            and item.name in constructors & module_stable]


def enum_consumer_group(source, owner, value_terms, consumer_terms, words):
    """Trace a local typed record field from an enum value read to its declaration."""
    imports, stable, _ = bindings(source.tree, source.path)
    classes = {node.name: node for node in source.tree.body
               if isinstance(node, ast.ClassDef) and node.name in stable}
    if not value_terms or not consumer_terms or classes.get(owner.name) is not owner or owner.decorator_list:
        return []

    def imported(node):
        head, dot, rest = dotted(node).partition(".")
        return imports[head] + dot + rest if head in imports else ""

    matches = {}
    _, owner_stable, owner_names = bindings(owner, source.path)
    for method in owner.body:
        if not isinstance(method, FUNCTION) or method.name not in owner_stable or method.decorator_list:
            continue
        _, method_stable, _ = bindings(method, source.path)
        records = {
            arg.arg: classes[arg.annotation.id]
            for arg in (*method.args.posonlyargs, *method.args.args, *method.args.kwonlyargs)
            if arg.arg in method_stable and isinstance(arg.annotation, ast.Name)
            and arg.annotation.id in classes and arg.annotation.id not in owner_names
        }
        for call in local_nodes(method):
            if not isinstance(call, ast.Call) or not consumer_terms.intersection(words(dotted(call.func))):
                continue
            for arg in call.args:
                value = dotted(arg).split(".")
                if len(value) != 3 or value[-1] != "value" or value[0] not in records:
                    continue
                record = records[value[0]]
                if [imported(decorator) for decorator in record.decorator_list] != ["dataclasses.dataclass"]:
                    continue
                _, record_stable, record_names = bindings(record, source.path)
                field = value[1]
                for stmt in record.body:
                    if not (isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name)
                            and stmt.target.id == field and field in record_stable
                            and isinstance(stmt.annotation, ast.Name) and stmt.annotation.id not in record_names):
                        continue
                    enum = classes.get(stmt.annotation.id)
                    if not (enum and not enum.decorator_list and
                            any(imported(base) in {"enum.Enum", "enum.IntEnum", "enum.StrEnum"}
                                for base in enum.bases)
                            and value_terms <= set(words(enum.name) + words(field))):
                        continue
                    key = method.name, record.name, field, enum.name
                    matches[key] = [(owner.name + "." + method.name, source, method),
                                    (record.name + "." + field, source, stmt),
                                    (enum.name, source, enum)]
    return next(iter(matches.values())) if len(matches) == 1 else []


def literal_fallback(source, node, fields, topics):
    """Link a direct fallback constructor to its local literal field types."""
    if not isinstance(node, FUNCTION) or node.decorator_list:
        return []
    calls = []
    for branch in node.body:
        if not (isinstance(branch, ast.If) and isinstance(branch.test, ast.Compare)
                and isinstance(branch.test.left, ast.Name) and branch.test.left.id in topics
                and len(branch.test.ops) == 1 and isinstance(branch.test.ops[0], ast.IsNot)
                and isinstance(branch.test.comparators[0], ast.Constant)
                and branch.test.comparators[0].value is None and len(branch.body) == 1
                and isinstance(branch.body[0], ast.Return) and isinstance(branch.body[0].value, ast.Call)):
            continue
        call = branch.body[0].value
        if not isinstance(call.func, ast.Name) or call.args:
            continue
        if any(kw.arg is None for kw in call.keywords) or not any(
            isinstance(kw.value, ast.Name) and kw.value.id == branch.test.left.id
            for kw in call.keywords
        ):
            continue
        kwargs = {kw.arg: kw.value for kw in call.keywords}
        if len(kwargs) == len(call.keywords) and fields <= kwargs.keys():
            calls.append((call, kwargs))
    if not calls:
        return []
    imports, stable, _ = bindings(source.tree, source.path)
    _, _, local = bindings(node, source.path)
    if any(isinstance(item, (ast.Global, ast.Nonlocal)) for item in local_nodes(node)):
        return []
    aliases = {}
    classes = {}
    declared_imports = set()
    for stmt in source.tree.body:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            declared_imports.update(alias.asname or alias.name.split(".")[0]
                                    for alias in stmt.names)
            continue
        if isinstance(stmt, ast.ClassDef) and not stmt.decorator_list and stmt.name in stable:
            classes[stmt.name] = stmt
        if not (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id in stable
                and isinstance(stmt.value, ast.Subscript)):
            continue
        head, dot, tail = dotted(stmt.value.value).partition(".")
        imported = imports.get(head, "") + dot + tail
        if head not in declared_imports or imported not in {"typing.Literal", "typing_extensions.Literal"}:
            continue
        value = stmt.value.slice
        values = value.elts if isinstance(value, ast.Tuple) else [value]
        if values and all(isinstance(item, ast.Constant) and type(item.value) is str for item in values):
            aliases[stmt.targets[0].id] = (stmt, {item.value for item in values})

    matches = []
    for call, kwargs in calls:
        if call.func.id in local:
            continue
        cls = classes.get(call.func.id)
        if cls is None:
            continue
        _, class_stable, class_names = bindings(cls, source.path)
        annotations = {stmt.target.id: stmt for stmt in cls.body
                       if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name)
                       and stmt.target.id in class_stable and isinstance(stmt.annotation, ast.Name)}
        if not fields <= annotations.keys():
            continue
        support = {}
        for field in sorted(fields):
            stmt = annotations[field]
            alias = stmt.annotation.id
            value = kwargs[field]
            if not (alias in aliases and alias not in class_names and aliases[alias][0].end_lineno < cls.lineno
                    and isinstance(value, ast.Constant) and type(value.value) is str
                    and value.value in aliases[alias][1]):
                break
            support[cls.name + "." + field] = stmt
            support[alias] = aliases[alias][0]
        else:
            matches.append([(name, source, stmt) for name, stmt in sorted(
                support.items(), key=lambda pair: pair[1].lineno)])
    return matches[0] if len(matches) == 1 else []


def type_candidate_paths(revision, scope, leaf, origin):
    """Bound source paths for direct references to a declared type."""
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, f'body : "{leaf}"', 20,
                                 role="implementation", unique_symbols=True)
        imports = db.execute(
            f"""SELECT DISTINCT v.path FROM variants v {MEMBERS}
            JOIN spans s ON s.key=v.key WHERE {SCOPE}
            AND s.kind='import' AND instr(s.body, ?) > 0
            ORDER BY v.path LIMIT 12""",
            (*params, leaf),
        ).fetchall()
    paths = [origin]
    # Reserve space for direct imports using an alias as well as literal uses.
    paths.extend(os.fsdecode(row[0]) for row in rows[:6])
    paths.extend(os.fsdecode(row[0]) for row in imports)
    paths.extend(os.fsdecode(row[0]) for row in rows)
    return [path for path in dict.fromkeys(paths) if not is_test_path(os.fsencode(path))][:12]


def type_uses(query, revision, scope, identifier, hit, kind, definitions, words, topics):
    owner = query.load(hit["path"])
    leaf = identifier.rsplit(".", 1)[-1]
    if owner is None or owner.tree is None or owner.entry.oid != hit["blob"]:
        return None
    declared = [node for node in owner.tree.body if isinstance(node, ast.ClassDef)
                and node.name == leaf and node.lineno == hit["start_line"]]
    if not declared:
        return None
    if declared[0].decorator_list or leaf not in bindings(owner.tree, owner.path)[1]:
        return []
    target = ".".join(filter(None, (module_name(hit["path"]), leaf)))
    paths = type_candidate_paths(revision, scope, leaf, hit["path"])
    query.prepare(paths)
    selected = []
    for path in paths:
        src = query.load(path)
        if src is None or src.tree is None:
            continue
        imports, stable, _ = bindings(src.tree, src.path)
        # Relative imports are accepted only when the static binding resolves
        # to the exact committed definition. Unknown re-exports are skipped.
        aliases = {
            name + target[len(module):]
            for name, module in imports.items()
            if target == module or target.startswith(module + ".")
        }
        if path == hit["path"] and leaf in stable:
            aliases.add(leaf)
        if not aliases:
            continue
        for name, node in definitions(src.tree).items():
            if "." in name or not isinstance(node, FUNCTION) or node.decorator_list:
                continue
            if node.name not in stable:
                continue
            local = bindings(node, src.path)[2]
            usable = {alias for alias in aliases if alias.split(".")[0] not in local}
            if not usable or any(isinstance(item, (ast.Global, ast.Nonlocal))
                                 for item in local_nodes(node)):
                continue
            def matches(expr):
                if isinstance(expr, ast.Call):
                    expr = expr.func
                if isinstance(expr, ast.Tuple):
                    return any(matches(item) for item in expr.elts)
                return dotted(expr) in usable

            witnessed = any(
                (kind == "raise" and isinstance(item, ast.Raise) and matches(item.exc))
                or (kind == "catch" and isinstance(item, ast.ExceptHandler) and matches(item.type))
                or (kind == "return" and isinstance(item, ast.Return) and matches(item.value))
                for item in local_nodes(node)
            )
            if witnessed:
                terms = set(words(ast.unparse(node))) | set(words(name)) | set(words(path))
                score = len(topics & terms)
                selected.append((score, path, name, src, node))
    if not selected:
        return []
    selected.sort(key=lambda row: (-row[0], row[1], row[2]))
    if len(selected) > 1 and selected[0][0] == selected[1][0]:
        return []
    _, _, name, src, node = selected[0]
    return [(name, src, node)]


def self_calls(node, receiver):
    return {target.removeprefix(receiver + ".")
            for item in local_nodes(node) if isinstance(item, ast.Call)
            and (target := dotted(item.func)).startswith(receiver + ".")}


def state_groups(query, revision, scope, topics, words):
    """Find one class with a state exporter, validator, and guarded writer."""
    if not topics:
        return []
    predicates = " OR ".join("s.name LIKE ?" for _ in topics)
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = db.execute(
            f"""SELECT v.path,s.name,s.start FROM variants v {MEMBERS}
            JOIN spans s ON s.key=v.key
            WHERE {SCOPE} AND s.kind='definition' AND ltrim(s.body) LIKE 'class %'
                AND ({predicates}) ORDER BY v.path,s.start LIMIT 32""",
            (*params, *("%" + token + "%" for token in sorted(topics))),
        ).fetchall()
    query.prepare(os.fsdecode(row[0]) for row in rows if not is_test_path(row[0]))
    groups = []
    for raw_path, name, line in rows:
        if not topics <= set(words(name)) or is_test_path(raw_path) or "." in name:
            continue
        src = query.load(os.fsdecode(raw_path))
        if src is None or src.tree is None:
            continue
        cls = next((n for n in src.tree.body if isinstance(n, ast.ClassDef)
                    and n.name == name and n.lineno == line), None)
        if cls is not None:
            groups.extend(
                [(name + "." + method.name, src, method) for method in group]
                for group in state_pipelines(src, cls)
            )
    return groups[0] if len(groups) == 1 else []


def state_pipelines(src, cls):
    """Yield a bound exporter, rejecting validator, and guarded state writer."""
    _, module_stable, module_names = bindings(src.tree, src.path)
    if cls.decorator_list or cls.name not in module_stable:
        return
    name = cls.name
    methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)
               and not n.decorator_list and n.args.args and n.args.args[0].arg == "self"}
    stable = bindings(cls, src.path)[1]
    methods = {k: v for k, v in methods.items() if k in stable
               and not replaced_method(src.tree, k, float("inf"), name)}
    exporters = {k for k, method in methods.items() if any(
        isinstance(stmt, ast.Return) and (
            isinstance(stmt.value, ast.Dict)
            or (isinstance(stmt.value, ast.Call) and dotted(stmt.value.func) == "dict"
                and "dict" not in module_names and "dict" not in bindings(method, src.path)[2]
                and not stmt.value.args and stmt.value.keywords and all(kw.arg for kw in stmt.value.keywords))
        ) for stmt in method.body)}
    for validator, check in methods.items():
        exports = exporters & self_calls(check, "self")
        if len(exports) != 1 or len(check.args.args) != 2:
            continue
        state_name = check.args.args[1].arg
        if not any(
            isinstance(stmt, ast.If)
            and any(isinstance(n, ast.Name) and n.id == state_name for n in ast.walk(stmt.test))
            and any(isinstance(n, ast.Raise) for n in stmt.body)
            for stmt in check.body
        ):
            continue
        for loader, load in methods.items():
            if loader == validator or not load.body or not isinstance(load.body[0], ast.Expr):
                continue
            call = load.body[0].value
            if not isinstance(call, ast.Call) or dotted(call.func) != "self." + validator:
                continue
            if len(load.args.args) != 2 or len(call.args) != 1 or call.keywords:
                continue
            if dotted(call.args[0]) != load.args.args[1].arg:
                continue
            if not any(
                isinstance(stmt, ast.Assign)
                and any(isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)
                        and dotted(n).startswith("self.")
                        for target in stmt.targets for n in ast.walk(target))
                and any(isinstance(n, ast.Name) and n.id == load.args.args[1].arg
                        for n in ast.walk(stmt.value))
                for stmt in load.body[1:]
            ):
                continue
            yield methods[next(iter(exports))], check, load


_STATE_FIELD_CHANGE = re.compile(
    r"\b(?:supports?|allows?|permits?)\s+(?:for\s+)?"
    r"(?:chang(?:e|ing)\s+(?:the\s+)?|(?:a\s+)?different\s+)"
    r"`?(?P<field>[A-Za-z_]\w*)`?\s+(?:while|when|during|on)\s+"
    r"(?:load(?:ing)?|restor(?:e|ing|ation)|resum(?:e|ing)|reload(?:ing)?)\b",
    re.I,
)


def state_field_change(question):
    match = _STATE_FIELD_CHANGE.search(question)
    return match["field"] if match else None


def state_field_conflict(source, owner, field):
    """Bind a disallowed field change through the same exporter and validator."""
    group = list(state_pipelines(source, owner))
    if len(group) != 1:
        return ()
    (export, check, load), = group
    bound_methods = {node.name for node in group[0]}
    for method in owner.body:
        if isinstance(method, FUNCTION) and method.args.args and (
            method.name == "__getattribute__" or bound_methods.intersection(
                replaced_methods(method, float("inf"), method.args.args[0].arg)
            )
        ):
            return ()
    if not exports_receiver_field(export, field):
        return ()
    body = check.body[int(ast.get_docstring(check) is not None):]
    _, stable, local = bindings(check, source.path)
    if (len(body) < 2 or not isinstance(binding := body[0], ast.Assign)
            or len(binding.targets) != 1 or not isinstance(expected := binding.targets[0], ast.Name)
            or expected.id not in stable or not isinstance(call := binding.value, ast.Call)
            or dotted(call.func) != "self." + export.name or call.args or call.keywords
            or not isinstance(guard := body[1], ast.If)
            or len(guard.body) != 1 or not isinstance(guard.body[0], ast.Raise)):
        return ()
    incoming = check.args.args[1].arg
    if incoming not in stable:
        return ()
    conditions = guard.test.values if isinstance(guard.test, ast.BoolOp) and isinstance(guard.test.op, ast.Or) else [guard.test]
    builtin_any = "any" not in local | bindings(source.tree, source.path)[2]
    if any(mismatch_guard(node, incoming, expected.id, field, builtin_any) for node in conditions):
        return export, check, load
    return ()


def exports_receiver_field(method, field):
    body = method.body[int(ast.get_docstring(method) is not None):]
    if len(body) != 1 or not isinstance(body[0], ast.Return):
        return False
    value = body[0].value
    if isinstance(value, ast.Dict):
        pairs = [(key.value if isinstance(key, ast.Constant) else None, item)
                 for key, item in zip(value.keys, value.values, strict=True)]
    elif isinstance(value, ast.Call):
        # state_pipelines already checks the unshadowed dict constructor.
        pairs = [(keyword.arg, keyword.value) for keyword in value.keywords]
    else:
        return False
    keys = [key for key, _ in pairs]
    if any(not isinstance(key, str) for key in keys) or len(keys) != len(set(keys)):
        return False
    matches = [item for key, item in pairs if key == field]
    return len(matches) == 1 and dotted(matches[0]) == "self." + field


def mismatch_guard(node, incoming, expected, field, builtin_any):
    def lookup(value, owner, key, literal=True):
        return isinstance(value, ast.Subscript) and dotted(value.value) == owner and (
            isinstance(value.slice, ast.Constant) and value.slice.value == key
            if literal else dotted(value.slice) == key
        )

    if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotEq):
        left, right = node.left, node.comparators[0]
        return any(lookup(a, incoming, field) and lookup(b, expected, field)
                   for a, b in ((left, right), (right, left)))
    if (not builtin_any or not isinstance(node, ast.Call) or dotted(node.func) != "any"
            or node.keywords or len(node.args) != 1 or not isinstance(gen := node.args[0], ast.GeneratorExp)
            or len(gen.generators) != 1 or not isinstance(expr := gen.elt, ast.Compare)
            or len(expr.ops) != 1 or not isinstance(expr.ops[0], ast.NotEq)):
        return False
    loop, = gen.generators
    if (loop.is_async or not isinstance(loop.target, ast.Tuple) or len(loop.target.elts) != 2
            or not all(isinstance(part, ast.Name) for part in loop.target.elts)
            or not isinstance(loop.iter, ast.Call) or dotted(loop.iter.func) != expected + ".items"
            or loop.iter.args or loop.iter.keywords):
        return False
    key, value = (part.id for part in loop.target.elts)
    if key == value or {key, value} & {incoming, expected}:
        return False
    left, right = expr.left, expr.comparators[0]
    if not any(lookup(a, incoming, key, literal=False) and dotted(b) == value
               for a, b in ((left, right), (right, left))):
        return False
    for predicate in loop.ifs:
        if (not isinstance(predicate, ast.Compare) or dotted(predicate.left) != key
                or len(predicate.ops) != 1):
            return False
        operand, = predicate.comparators
        if isinstance(predicate.ops[0], ast.NotEq) and isinstance(operand, ast.Constant):
            if operand.value == field:
                return False
        elif isinstance(predicate.ops[0], ast.NotIn) and isinstance(operand, (ast.Tuple, ast.List, ast.Set)):
            if any(not isinstance(item, ast.Constant) or item.value == field for item in operand.elts):
                return False
        else:
            return False
    return True


def ordered_update(query, hit, identifier, check_terms, words):
    """Find an unconditional same-method accumulation followed by its check."""
    source = query.load(hit["path"])
    if source is None or source.tree is None or source.entry.oid != hit["blob"]:
        return None
    leaf = identifier.rsplit(".", 1)[-1]
    owner = next((cls for cls in source.tree.body if isinstance(cls, ast.ClassDef)
                  and cls.name == leaf and cls.lineno == hit["start_line"]), None)
    if owner is None:
        return None
    if (owner.decorator_list or leaf not in bindings(source.tree, source.path)[1]
            or is_test_path(os.fsencode(hit["path"]))):
        return []
    stable = bindings(owner, source.path)[1]
    methods = {node.name: node for node in owner.body
               if isinstance(node, ast.FunctionDef) and node.name in stable
               and not node.decorator_list and node.args.args
               and node.args.args[0].arg == "self"
               and not replaced_method(source.tree, node.name, float("inf"), leaf)}
    matches = []
    for name, method in methods.items():
        if "self" not in bindings(method, source.path)[1]:
            continue
        written = set()
        for stmt in method.body:
            if isinstance(stmt, (ast.Return, ast.Raise)):
                break
            if isinstance(stmt, ast.AugAssign) and isinstance(stmt.op, ast.Add):
                target = stmt.target
                field = dotted(target.value if isinstance(target, ast.Subscript) else target)
                if field.startswith("self."):
                    written.add(field)
            if not written or not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
                continue
            call = stmt.value
            receiver, _, callee = dotted(call.func).rpartition(".")
            if receiver != "self" or callee == name or callee not in methods:
                continue
            terms = set(words(callee))
            if not terms & {"check", "verify", "validate"} or not check_terms <= terms:
                continue
            check = methods[callee]
            reads = {dotted(node) for node in local_nodes(check)
                     if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load)}
            if written & reads:
                matches.append((leaf + "." + name, source, method))
                break
    return matches if len(matches) == 1 else []


def imported_helper(query, source, node, call, match):
    """Resolve a directly imported function without publishing tentative excerpts."""
    name = dotted(call.func)
    try:
        target, _ = imported(source, node, name, call.lineno)
        if not target or not match(target.rsplit(".", 1)[-1]):
            return None
        receiver, _, member = name.rpartition(".")
        if receiver and any(replaced_method(frame, member, float("inf"), receiver)
                            for frame in (source.tree, node)):
            return None
        # Comprehensions introduce an implicit scope that imported() does not
        # represent. Keep their calls out of this direct binding.
        if any(isinstance(item, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
               and item.lineno <= call.lineno <= item.end_lineno
               for item in local_nodes(node)):
            return None
        destination, definition = static_target(
            query, source, node, name, use_line=call.lineno, cite_imports=False,
        )
    except Stop:
        return None
    module, _, symbol = target.rpartition(".")
    if (not isinstance(definition, FUNCTION) or definition.name != symbol
            or module_name(str(destination.path)) != module
            or is_test_path(os.fsencode(destination.path))):
        return None
    return definition.name, destination, definition


def local_helper_group(source, node, root_name, match, *, require_instance=False,
                       helper_limit=2, query=None):
    """Return a caller and its requested statically bound local helpers."""
    imports, stable, module_names = bindings(source.tree, source.path)
    if not module_names or any(
        isinstance(stmt, ast.ImportFrom) and any(alias.name == "*" for alias in stmt.names)
        for stmt in source.tree.body
    ):
        return []
    local_imports, stable_locals, locals_ = bindings(node, source.path)
    local = tuple(local_nodes(node))
    branch_imports = {
        alias.asname or alias.name for item in local if isinstance(item, ast.ImportFrom) for alias in item.names
    } & stable_locals
    if any(isinstance(item, (ast.Global, ast.Nonlocal)) for item in local):
        return []
    functions = {item.name: item for item in source.tree.body
                 if isinstance(item, FUNCTION) and item.name in stable
                 and not item.decorator_list and item is not node}
    owner_name = root_name.rpartition(".")[0]
    owner = next((item for item in source.tree.body
                  if isinstance(item, ast.ClassDef) and item.name == owner_name and node in item.body), None)
    parameters = node.args.posonlyargs + node.args.args
    receiver = None
    cutoff = (float("inf"), 0)
    if owner is not None and owner_name in stable and parameters and not node.decorator_list:
        if parameters[0].arg in stable_locals and node.name in bindings(owner, source.path)[1]:
            receiver = parameters[0].arg
            cutoff = next(((stmt.end_lineno, stmt.end_col_offset) for stmt in node.body
                           if isinstance(stmt, (ast.Return, ast.Raise))), cutoff)
    found = {}
    receivers = {}
    for item in local:
        if not isinstance(item, ast.Call):
            continue
        if query is not None:
            head = dotted(item.func).partition(".")[0]
            if head in local_imports or head in branch_imports or (head in imports and head not in locals_):
                if binding := imported_helper(query, source, node, item, match):
                    symbol, destination, _ = binding
                    found[destination.path, symbol] = binding
                    continue
        if isinstance(item.func, ast.Name):
            name = item.func.id
            if name not in locals_ and name in functions and match(name):
                found[source.path,name] = (name, source, functions[name])
        elif isinstance(item.func, ast.Attribute) and (receiver is not None or node in source.tree.body):
            called_on = dotted(item.func.value)
            method = item.func.attr
            args = " ".join(arg.id for arg in item.args if isinstance(arg, ast.Name))
            if (receiver is not None and called_on == receiver
                    and (item.lineno, item.col_offset) < cutoff and match(method)):
                if helper := plain_local_method(source, owner, method):
                    if helper is not node:
                        symbol = owner_name + "." + method
                        found[source.path, symbol] = (symbol, source, helper)
            elif (node in source.tree.body and called_on in stable and called_on not in locals_ and match(method, args)
                  and not replaced_method(node, method, float("inf"), called_on)):
                if binding := local_instance_method(source, called_on, method, item.lineno, stable):
                    assignment, instance_owner, helper = binding
                    receivers[called_on] = assignment
                    symbol = instance_owner + "." + method
                    found[source.path,symbol] = (symbol, source, helper)
    if not 1 <= len(found) <= helper_limit or (require_instance and (len(receivers) != 1 or len(found) != 2)):
        return []
    return [(root_name, source, node),
            *((name, source, assignment) for name, assignment in receivers.items()),
            *found.values()]


def local_instance_method(source, receiver, method, line, module_stable):
    """Resolve a method on a plain module-level instance for source context."""
    tree = source.tree
    ctor = assigned_value(tree, receiver, line, source.path)
    if not isinstance(ctor, ast.Call) or not isinstance(ctor.func, ast.Name):
        return None
    owner = ctor.func.id
    assignment = next(stmt for stmt in tree.body
                      if isinstance(stmt, ast.Assign) and stmt.value is ctor)
    if owner not in module_stable or replaced_method(tree, method, float("inf"), receiver):
        return None
    cls = next((stmt for stmt in tree.body if isinstance(stmt, ast.ClassDef) and stmt.name == owner), None)
    if cls is None or cls.end_lineno >= assignment.lineno:
        return None
    helper = plain_local_method(source, cls, method)
    return (assignment, owner, helper) if helper is not None else None


def plain_local_method(source, cls, method):
    """Find a declared method without a statically detected receiver override."""
    if cls.bases or cls.keywords or cls.decorator_list:
        return None
    if replaced_method(source.tree, method, float("inf"), cls.name):
        return None
    _, class_stable, class_names = bindings(cls, source.path)
    if method not in class_stable or class_names.intersection({"__new__", "__getattr__", "__getattribute__", "__setattr__"}):
        return None
    methods = [item for item in cls.body if isinstance(item, FUNCTION)]
    params = [item.args.posonlyargs + item.args.args for item in methods]
    if any(replaced_method(item, method, float("inf"), parameters[0].arg)
           for item, parameters in zip(methods, params) if parameters):
        return None
    return next((item for item in methods if item.name == method and not item.decorator_list), None)
