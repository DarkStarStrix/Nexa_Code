"""Verified test-source navigation for explicit exception and attempt scenarios."""

import ast
import os
from pathlib import PurePosixPath
import re

from .extract import module_name, words
from .receivers import assigned_value, replaced_method
from .pairing import bindings, dotted, local_nodes
from .query_intent import identifiers, operation_prose
from .retrieval import ranked_candidates, revision_snapshot


SMALL_COUNTS = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11)))


def stated_test_count(question):
    """Read a single counted action without treating a list as one constraint."""
    prose = operation_prose(question).lower()
    if re.search(r"\b(?:at least|at most|more than|fewer than|less than|up to)\b", prose):
        return None
    quantity = r"[1-9][0-9]{0,3}|" + "|".join(SMALL_COUNTS)
    mentions = re.findall(rf"\b({quantity})\b", prose)
    if len(mentions) != 1:
        return None
    match = re.search(rf"\b({quantity})[- ]+(?:consecutive\s+)?([a-z]+)\b", prose)
    if not match or match[2] in {"of", "and", "or", "is", "are", "the"}:
        return None
    return (SMALL_COUNTS.get(match[1]) or int(match[1])), set(words(match[2]))


def repeats_counted_action(source, node, constraint):
    """Recognize a direct literal range and a call named for the counted action."""
    count, action = constraint
    for statement in node.body:
        if (not isinstance(statement, ast.For) or not isinstance(statement.iter, ast.Call)
                or len(statement.body) != 1):
            continue
        arguments = statement.iter.args
        if (dotted(statement.iter.func) != "range" or statement.iter.keywords
                or len(arguments) != 1 or not isinstance(arguments[0], ast.Constant)
                or type(arguments[0].value) is not int or arguments[0].value != count):
            continue
        item, = statement.body
        if (isinstance(item, ast.Expr) and isinstance(item.value, ast.Call)
                and action.intersection(words(dotted(item.value.func)))):
            module_names = bindings(source.tree, source.path)[2]
            local_names = bindings(node, source.path)[2]
            if not {"range", "*"} & (module_names | local_names):
                return True
    return False


def scenario_request(question):
    prose = operation_prose(question)
    named = [name for name in identifiers(question) if re.fullmatch(r"[a-zA-Z]\w*_\w*", name)]
    if len(set(named)) != 1:
        return None
    setting = named[0]
    exceptions = {name for name in identifiers(question)
                  if re.fullmatch(r"[A-Z]\w*(?:Error|Exception)", name)}
    if len(exceptions) > 1:
        return None
    if re.search(r"\bexception\s+outside\b.*\b(?:attempted|called)\s+(?:only|exactly)\s+once\b", prose, re.I):
        return setting, None, None
    count = re.search(r"\b(\d+|" + "|".join(SMALL_COUNTS)
                      + r")[- ]attempt\s+(?:budget|limit)\b", prose, re.I)
    if count and exceptions:
        quantity = count[1].lower()
        return setting, next(iter(exceptions)), SMALL_COUNTS.get(quantity) or int(quantity)
    return None


def exception_tuple(expr):
    if not isinstance(expr, (ast.Tuple, ast.List, ast.Set)):
        return None
    names = {dotted(item) for item in expr.elts}
    if not names or "" in names:
        return None
    return {name.rsplit(".", 1)[-1] for name in names}


def one_attempt_assertions(items):
    for node in items:
        if not isinstance(node, ast.Assert) or not isinstance(node.test, ast.Compare):
            continue
        expr = node.test
        if len(expr.ops) != 1 or not isinstance(expr.ops[0], ast.Eq):
            continue
        for target, count in ((expr.left, expr.comparators[0]), (expr.comparators[0], expr.left)):
            name = dotted(target.value if isinstance(target, ast.Subscript) else target)
            if (isinstance(count, ast.Constant) and type(count.value) is int and count.value == 1
                    and re.search(r"\b(?:counter|count|calls|attempts)\b", name.replace("_", " "))):
                yield node.lineno, ast.unparse(target)


def configured_policy(expr, setting, exception, budget):
    if not isinstance(expr, ast.Call):
        return None
    kwargs = {kw.arg: kw.value for kw in expr.keywords}
    configured = exception_tuple(kwargs.get(setting))
    if budget is None or not configured:
        return configured
    if exception not in configured:
        return None
    if not any(
        key and re.fullmatch(r"(?:max_attempts|attempt_(?:budget|limit))", key)
        and isinstance(value, ast.Constant) and type(value.value) is int and value.value == budget
        for key, value in kwargs.items()
    ):
        return None
    return configured


def matches_scenario(node, path, request):
    setting, exception, budget = request
    items = tuple(local_nodes(node))
    assertions = list(one_attempt_assertions(items))
    if not assertions:
        return False
    stable = bindings(node, path)[1]
    helpers = {}
    policies = {}
    for item in items:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name in stable:
            body = tuple(local_nodes(item))
            raised = {
                dotted(stmt.exc.func if isinstance(stmt.exc, ast.Call) else stmt.exc).rsplit(".", 1)[-1]
                for stmt in body if isinstance(stmt, ast.Raise)
            } - {""}
            counters = {ast.unparse(stmt.target) for stmt in body if isinstance(stmt, ast.AugAssign)
                        and isinstance(stmt.op, ast.Add) and isinstance(stmt.value, ast.Constant)
                        and type(stmt.value.value) is int and stmt.value.value == 1}
            if raised and counters:
                helpers[item.name] = (item.lineno, raised, counters)
        elif isinstance(item, ast.Assign) and len(item.targets) == 1:
            target, = item.targets
            if isinstance(target, ast.Name) and target.id in stable:
                configured = configured_policy(item.value, setting, exception, budget)
                if configured:
                    policies[target.id] = (item.lineno, configured)
    for call in items:
        if not isinstance(call, ast.Call):
            continue
        arguments = [*call.args, *(kw.value for kw in call.keywords)]
        for argument in arguments:
            if not isinstance(argument, ast.Name) or argument.id not in helpers:
                continue
            helper_line, raised, counters = helpers[argument.id]
            if helper_line >= call.lineno or not any(
                line > call.lineno and target in counters for line, target in assertions
            ):
                continue
            for policy in arguments:
                if isinstance(policy, ast.Name):
                    line, configured = policies.get(policy.id, (call.lineno, None))
                    if line >= call.lineno:
                        continue
                else:
                    configured = configured_policy(policy, setting, exception, budget)
                if configured and (raised - configured if budget is None else exception in raised):
                    return True
    return False


def scenario_group(query, revision, scope, request, definitions):
    """Find a unique scenario in a bounded test-only literal posting list."""
    setting, _, _ = request
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, f'body : "{setting}"', 24,
                                 role="test", unique_symbols=True)
    query.prepare(os.fsdecode(row[0]) for row in rows)
    matches = []
    for row in rows:
        src = query.load(os.fsdecode(row[0]))
        if src is None or src.tree is None or src.entry.oid != row[1]:
            continue
        node = definitions(src.tree).get(row[3])
        if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name.startswith("test_") and matches_scenario(node, src.path, request)):
            matches.append((row[3], src, node))
    return matches if len(matches) == 1 else []


def failed_trial_request(question):
    """Compile test discovery for the predecessor and result of a failed trial."""
    match = re.fullmatch(
        r"\s*(?:find|show|locate)\s+(?:the\s+)?test\s+for\s+"
        r"(?:re)?(?P<result>opening|closing)\s+(?:a|the)\s+(?P<subject>[\w -]+?)\s+"
        r"after\s+(?:a\s+)?failed\s+(?P<phase>[\w-]+)\s+trial[.?!]?\s*",
        question, re.I,
    )
    if not match:
        return None
    result = {"opening": "open", "closing": "closed"}[match["result"].lower()]
    return set(words(match["subject"])), set(words(match["phase"])), result


def imported_test_class(query, source, test, call, subject):
    imports, _, _ = bindings(source.tree, source.path)
    local = bindings(test, source.path)[2]
    head, dot, tail = dotted(call.func).partition(".")
    if head in local or head not in imports:
        return None
    module, _, name = (imports[head] + dot + tail).rpartition(".")
    if not module or not subject <= set(words(name)):
        return None
    stem = PurePosixPath(*module.split("."))
    candidates = [item for path in (stem.with_suffix(".py"), stem / "__init__.py")
                  if (item := query.load(str(path))) and item.tree]
    if len(candidates) != 1:
        return None
    implementation = candidates[0]
    if name not in bindings(implementation.tree, implementation.path)[1]:
        return None
    owners = [node for node in implementation.tree.body if isinstance(node, ast.ClassDef) and node.name == name]
    return (owners[0], implementation) if len(owners) == 1 else None


def trial_transition_seen(owner, implementation, failure, admission, property_name, phase):
    _, stable, names = bindings(owner, implementation.path)
    methods = {node.name: node for node in owner.body
               if isinstance(node, ast.FunctionDef) and node.name in stable}
    getter, transition = methods.get(property_name), methods.get(admission)
    if (not getter or not transition or failure not in methods or transition.decorator_list or "property" in names
            or any(replaced_method(implementation.tree, name, float("inf"), owner.name)
                   for name in (failure, admission, property_name))
            or "property" in bindings(implementation.tree, implementation.path)[2]
            or [dotted(decorator) for decorator in getter.decorator_list] != ["property"]
            or len(getter.args.args) != 1 or len(getter.body) != 1
            or not isinstance(read := getter.body[0], ast.Return)
            or not isinstance(read.value, ast.Attribute) or not transition.args.args):
        return False
    if dotted(read.value.value) != getter.args.args[0].arg:
        return False
    field = transition.args.args[0].arg + "." + read.value.attr
    return any(isinstance(item, ast.Assign) and len(item.targets) == 1
               and dotted(item.targets[0]) == field and isinstance(item.value, ast.Constant)
               and isinstance(item.value.value, str) and set(words(item.value.value)) == phase
               for item in local_nodes(transition))


def matches_failed_trial(query, source, test, claim):
    subject, phase, result = claim
    if test.decorator_list:
        return False
    body = test.body[int(ast.get_docstring(test) is not None):]
    if (len(body) < 5 or not isinstance(start := body[0], ast.Assign)
            or len(start.targets) != 1 or not isinstance(start.targets[0], ast.Name)
            or not isinstance(start.value, ast.Call) or not isinstance(end := body[-1], ast.Assert)
            or not isinstance(check := end.test, ast.Compare) or len(check.ops) != 1
            or not isinstance(check.ops[0], ast.Eq) or not isinstance(check.left, ast.Attribute)
            or not isinstance(value := check.comparators[0], ast.Constant) or value.value != result):
        return False
    receiver = start.targets[0].id
    if dotted(check.left.value) != receiver:
        return False
    imports, _, _ = bindings(source.tree, source.path)
    _, stable, local = bindings(test, source.path)
    if receiver not in stable:
        return False
    calls = []
    for statement in body[1:-1]:
        if not isinstance(statement, ast.Expr) or not isinstance(call := statement.value, ast.Call):
            return False
        name = dotted(call.func)
        head, dot, tail = name.partition(".")
        if head == receiver and dot and "." not in tail:
            calls.append(tail)
        elif (head in local or imports.get(head, "") + dot + tail != "time.sleep"
              or len(call.args) != 1 or call.keywords or not isinstance(call.args[0], ast.Constant)
              or type(call.args[0].value) not in {int, float} or call.args[0].value < 0):
            return False
    if len(calls) != 3 or calls[0] != calls[2] or not set(words(calls[2])) & {"fail", "failure"}:
        return False
    resolved = imported_test_class(query, source, test, start.value, subject)
    return bool(resolved and trial_transition_seen(*resolved, calls[2], calls[1], check.left.attr, phase))


def failed_trial_group(query, revision, scope, claim, definitions):
    _, phase, _ = claim
    phase_match = " AND ".join(f'"{term}"' for term in sorted(phase))
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, f"name : ({phase_match})", 17, role="test", unique_symbols=True)
    if len(rows) > 16:
        return []
    query.prepare(os.fsdecode(row[0]) for row in rows)
    matches = []
    for path, blob, _, name, line, _, _ in rows:
        source = query.load(os.fsdecode(path))
        if not source or not source.tree or source.entry.oid != blob:
            continue
        node = definitions(source.tree).get(name)
        if (isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
                and node.lineno <= line <= node.end_lineno and matches_failed_trial(query, source, node, claim)):
            matches.append((name, source, node))
    return matches if len(matches) == 1 else []


def equal_size_mismatch_request(question):
    """Recognize the file-content scenario without choosing a test by name."""
    return re.fullmatch(
        r"\s*(?:show|find|locate)\s+(?:the\s+)?(?P<mechanism>checksum|digest|hash)\s+test\s+"
        r"(?:for|of)\s+(?:two\s+)?same[ -]size\s+files\s+with\s+different\s+(?:bytes|contents?)[.?!]?\s*",
        question, re.I,
    )


def matches_equal_size_mismatch(source, test, mechanism):
    """Check bounded test source for two distinct equal-length file fixtures."""
    imports, _, _ = bindings(source.tree, source.path)
    _, stable, local = bindings(test, source.path)
    fixtures = {arg.arg for arg in (*test.args.posonlyargs, *test.args.args, *test.args.kwonlyargs)}
    body = test.body[int(ast.get_docstring(test) is not None):]
    if test.decorator_list or len(body) != 5:
        return False
    paths = {}
    for statement in body[:2]:
        if (not isinstance(statement, ast.Assign) or len(statement.targets) != 1
                or not isinstance(statement.targets[0], ast.Name) or statement.targets[0].id not in stable):
            return False
        value = statement.value
        if (not isinstance(value, ast.BinOp) or not isinstance(value.op, ast.Div)
                or dotted(value.left) not in fixtures or not isinstance(value.right, ast.Constant)
                or not isinstance(value.right.value, str) or value.right.value in {"", ".", ".."}
                or "/" in value.right.value or "\\" in value.right.value):
            return False
        paths[statement.targets[0].id] = dotted(value.left), value.right.value
    if len(paths) != 2 or len(set(paths.values())) != 2 or len({root for root, _ in paths.values()}) != 1:
        return False
    written = {}
    for statement in body[2:4]:
        if (not isinstance(statement, ast.Expr) or not isinstance(call := statement.value, ast.Call)
                or not isinstance(call.func, ast.Attribute) or call.func.attr != "write_bytes"
                or dotted(call.func.value) not in paths or len(call.args) != 1 or call.keywords
                or not isinstance(call.args[0], ast.Constant) or type(call.args[0].value) is not bytes):
            return False
        written[dotted(call.func.value)] = call.args[0].value
    if written.keys() != paths.keys():
        return False
    first, second = written.values()
    if len(first) != len(second) or first == second:
        return False
    context = body[4]
    if (not isinstance(context, ast.With) or len(context.items) != 1
            or context.items[0].optional_vars is not None or len(context.body) != 1
            or not isinstance(invocation := context.body[0], ast.Expr)
            or not isinstance(call := invocation.value, ast.Call)):
        return False
    entered = context.items[0].context_expr
    if not isinstance(entered, ast.Call) or len(entered.args) != 1 or len(entered.keywords) != 1:
        return False
    head, dot, tail = dotted(entered.func).partition(".")
    if head in local or imports.get(head, "") + dot + tail != "pytest.raises":
        return False
    keyword = entered.keywords[0]
    if (keyword.arg != "match" or not isinstance(keyword.value, ast.Constant)
            or not isinstance(keyword.value.value, str)
            or words(keyword.value.value) != [mechanism, "mismatch"]):
        return False
    head, dot, tail = dotted(call.func).partition(".")
    target = imports.get(head, "") + dot + tail
    return (head in imports and head not in local and mechanism in words(target.rsplit(".", 1)[-1])
            and not call.keywords and len(call.args) == 2
            and {dotted(arg) for arg in call.args} == paths.keys())


def equal_size_mismatch_group(query, revision, scope, mechanism, definitions):
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, f'body : ("{mechanism} mismatch" AND "raises")',
                                 17, role="test", unique_symbols=True)
    if len(rows) > 16:
        return []
    query.prepare(os.fsdecode(row[0]) for row in rows)
    matches = []
    for path, blob, _, name, line, _, _ in rows:
        source = query.load(os.fsdecode(path))
        if not source or not source.tree or source.entry.oid != blob:
            continue
        node = definitions(source.tree).get(name)
        if (isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
                and node.lineno <= line <= node.end_lineno and matches_equal_size_mismatch(source, node, mechanism)):
            matches.append((name, source, node))
    return matches if len(matches) == 1 else []


def prefix_scenario_request(question):
    """Recognize joint implementation and test navigation for a prefix lookalike."""
    match = re.fullmatch(
        r"\s*(?:find|show|locate)\s+(?:the\s+)?(?P<subject>[\w -]+?)\s+implementation"
        r"\s+and\s+(?:its|the)\s+test\s+for\s+(?:a\s+)?"
        r"(?:misleading|lookalike)\s+(?P<input>[\w -]+?)\s+prefix[.?!]?\s*",
        question, re.I,
    )
    if match:
        return set(words(match["subject"])), set(words(match["input"]))
    return None


def exact_membership_input(source, function, terms):
    """Identify the concrete input and membership source without executing Python."""
    inputs = function.args.posonlyargs + function.args.args
    if function.decorator_list or not inputs:
        return None
    argument = inputs[0].arg
    _, stable, local = bindings(function, source.path)
    argument_terms = set(words(argument)) | {"name"} if argument.endswith("_id") else set(words(argument))
    if not terms <= argument_terms or argument not in stable:
        return None
    terminal = function.body[-1]
    if not isinstance(terminal, ast.Return) or not isinstance(check := terminal.value, ast.Compare):
        return None
    if len(check.ops) != 1 or not isinstance(check.ops[0], ast.In) or dotted(check.left) != argument:
        return None
    collection = check.comparators[0]
    statements = function.body[int(ast.get_docstring(function) is not None):-1]
    if isinstance(collection, ast.Name):
        if len(statements) != 1 or not isinstance(statements[0], ast.Assign):
            return None
        collection = assigned_value(function, collection.id, terminal.lineno, source.path)
    elif statements:
        return None
    if isinstance(collection, (ast.Set, ast.List, ast.Tuple)) and all(
        isinstance(item, ast.Constant) and isinstance(item.value, str) for item in collection.elts
    ):
        return "literal", {item.value for item in collection.elts}
    if not isinstance(collection, ast.SetComp) or len(collection.generators) != 1:
        return None
    step = collection.generators[0]
    if (step.is_async or not isinstance(step.target, ast.Name)
            or len(step.ifs) != 1
            or not isinstance(collection.elt, ast.Call) or collection.elt.args or collection.elt.keywords
            or dotted(collection.elt.func) != step.target.id + ".strip"):
        return None
    condition = step.ifs[0]
    if dotted(condition) != step.target.id and ast.dump(condition) != ast.dump(collection.elt):
        return None
    split = step.iter
    if (not isinstance(split, ast.Call) or not isinstance(split.func, ast.Attribute)
            or split.func.attr != "split" or len(split.args) != 1 or split.keywords
            or not isinstance(split.args[0], ast.Constant) or split.args[0].value != ","):
        return None
    env = split.func.value
    imports, _, _ = bindings(source.tree, source.path)
    if not isinstance(env, ast.Call) or not env.args or env.keywords:
        return None
    head, dot, tail = dotted(env.func).partition(".")
    if head in local or imports.get(head, "") + dot + tail != "os.getenv":
        return None
    key = env.args[0]
    if isinstance(key, ast.Name) and key.id in stable:
        defaults = {arg.arg: value for arg, value in zip(function.args.kwonlyargs, function.args.kw_defaults)}
        key = defaults.get(key.id)
    if isinstance(key, ast.Constant) and isinstance(key.value, str):
        return "env", key.value
    return None


def prefix_test(source, function, target, constraint):
    """Find a bound positive membership assertion and an extended-name denial."""
    imports, _, _ = bindings(source.tree, source.path)
    _, stable, local = bindings(function, source.path)
    mode, values = constraint
    allowed = values if mode == "literal" else set()
    seen = set()
    for statement in function.body[int(ast.get_docstring(function) is not None):]:
        if mode == "env" and isinstance(statement, ast.Expr) and isinstance(call := statement.value, ast.Call):
            if (dotted(call.func) == "monkeypatch.setenv" and "monkeypatch" in stable
                    and any(arg.arg == "monkeypatch" for arg in function.args.args)
                    and len(call.args) == 2 and not call.keywords
                    and all(isinstance(arg, ast.Constant) and isinstance(arg.value, str) for arg in call.args)
                    and call.args[0].value == values):
                allowed = {item.strip() for item in call.args[1].value.split(",") if item}
                seen.clear()
                continue
            return False
        if not isinstance(statement, ast.Assert):
            return False
        check = statement.test
        if (isinstance(check, ast.Compare) and len(check.ops) == 1 and isinstance(check.ops[0], ast.Is)
                and isinstance(check.comparators[0], ast.Constant) and type(check.comparators[0].value) is bool):
            call, accepted = check.left, check.comparators[0].value
        elif isinstance(check, ast.UnaryOp) and isinstance(check.op, ast.Not):
            call, accepted = check.operand, False
        else:
            continue
        if (not isinstance(call, ast.Call) or len(call.args) != 1 or call.keywords
                or not isinstance(value := call.args[0], ast.Constant) or not isinstance(value.value, str)):
            continue
        head, dot, tail = dotted(call.func).partition(".")
        if head in local or imports.get(head, "") + dot + tail != target:
            continue
        candidate = value.value
        if accepted and candidate in allowed:
            seen.add(candidate)
        if not accepted and candidate not in allowed and any(
            candidate != original and candidate.startswith(original) for original in seen
        ):
            return True
    return False


def prefix_scenario_group(query, revision, scope, request, definitions):
    subject, terms = request
    if not subject or not terms:
        return []
    match = " AND ".join(f'"{word}"' for word in sorted(subject))
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        definitions_found = ranked_candidates(db, params, f"name : ({match})", 9, role="implementation",
                                              unique_symbols=True)
    if len(definitions_found) > 8:
        return []
    matches = []
    for path, blob, _, name, line, _, _ in definitions_found:
        path = os.fsdecode(path)
        source = query.load(path)
        if not source or not source.tree or source.entry.oid != blob:
            continue
        node = definitions(source.tree).get(name)
        if (not isinstance(node, ast.FunctionDef) or node not in source.tree.body
                or not node.lineno <= line <= node.end_lineno or node.name not in bindings(source.tree, source.path)[1]):
            continue
        constraint = exact_membership_input(source, node, terms)
        if constraint is not None:
            matches.append((name, source, node, constraint))
    if len(matches) != 1:
        return []
    name, implementation, node, constraint = matches[0]
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, f'body : "{name}" AND body : "assert"', 17,
                                 role="test", unique_symbols=True)
    if len(rows) > 16:
        return []
    query.prepare(os.fsdecode(row[0]) for row in rows)
    target = f"{module_name(str(implementation.path))}.{name}"
    tests = []
    for path, blob, _, symbol, line, _, _ in rows:
        source = query.load(os.fsdecode(path))
        if not source or not source.tree or source.entry.oid != blob:
            continue
        test = definitions(source.tree).get(symbol)
        if (isinstance(test, ast.FunctionDef) and test.name.startswith("test_")
                and test.lineno <= line <= test.end_lineno and prefix_test(source, test, target, constraint)):
            tests.append((symbol, source, test))
    return [(name, implementation, node), tests[0]] if len(tests) == 1 else []
