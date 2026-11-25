"""Conservative checks for explicit actions contradicted by selected candidates."""

import ast
from hashlib import algorithms_guaranteed
import os
from pathlib import PurePosixPath
import re

from .extract import words
from .pairing import bindings, dotted, local_nodes, tokens
from .source_operations import operation_words
from .receivers import assigned_value


_FIXED_LENGTH_DIGESTS = {"hashlib." + name for name in algorithms_guaranteed if not name.startswith("shake_")}


def receiver_field(value, receiver):
    if isinstance(value, ast.Attribute) and dotted(value.value) == receiver:
        return value.attr
    return None


def rejects_owned_field(method, receiver):
    """Require a rejection predicate over the receiver's own fields."""
    return any(
        isinstance(guard, ast.If)
        and any(isinstance(statement, ast.Raise) for statement in guard.body)
        and any(receiver_field(value, receiver) for value in ast.walk(guard.test))
        for guard in method.body
    )


def rejects_dangling_reference(source, method, receiver):
    """Check that one receiver collection supplies keys used to validate another."""
    _, stable, local = bindings(method, source.path)
    module_names = bindings(source.tree, source.path)[2]
    nodes = tuple(local_nodes(method))
    if any(isinstance(node, (ast.Break, ast.Continue, ast.Return)) for node in nodes):
        return False
    references = [node for node in nodes if isinstance(node, ast.Name)]
    for offset, statement in enumerate(method.body):
        if (not isinstance(statement, (ast.Assign, ast.AnnAssign))
                or not isinstance(target := (statement.target if isinstance(statement, ast.AnnAssign)
                                             else statement.targets[0]), ast.Name)
                or isinstance(statement, ast.Assign) and len(statement.targets) != 1
                or target.id not in stable):
            continue
        key = target.id
        value = statement.value
        tail = method.body[offset + 1:]
        allowed = set()
        if isinstance(value, ast.SetComp) and len(value.generators) == 1:
            clause, = value.generators
            origin = receiver_field(clause.iter, receiver)
            if (not isinstance(clause.target, ast.Name) or clause.target.id not in stable
                    or clause.ifs or clause.is_async or not receiver_field(value.elt, clause.target.id)):
                continue
        elif (isinstance(value, ast.Call) and dotted(value.func) == "set" and not value.args
              and not value.keywords and "set" not in module_names | local):
            if not tail or not isinstance(collect := tail[0], ast.For) or not isinstance(collect.target, ast.Name):
                continue
            origin = receiver_field(collect.iter, receiver)
            adds = [action.value for action in collect.body if isinstance(action, ast.Expr)
                    and isinstance(action.value, ast.Call) and dotted(action.value.func) == key + ".add"
                    and len(action.value.args) == 1 and not action.value.keywords
                    and receiver_field(action.value.args[0], collect.target.id)]
            if len(adds) != 1 or collect.target.id not in stable:
                continue
            allowed.add(adds[0].func.value)
            tail = tail[1:]
        else:
            continue
        if not origin:
            continue
        # Membership reads cannot extend, replace, or leak the set.
        allowed.update(node.comparators[0] for node in nodes
                       if isinstance(node, ast.Compare) and len(node.ops) == 1
                       and isinstance(node.ops[0], (ast.In, ast.NotIn))
                       and dotted(node.comparators[0]) == key)
        if any(node.id == key and isinstance(node.ctx, ast.Load) and node not in allowed
               for node in references):
            continue
        for loop in tail:
            if (not isinstance(loop, ast.For) or not isinstance(loop.target, ast.Name)
                    or loop.target.id not in stable or not (collection := receiver_field(loop.iter, receiver))
                    or collection == origin):
                continue
            for guard in loop.body:
                if (isinstance(guard, ast.If) and isinstance(test := guard.test, ast.Compare)
                        and len(test.ops) == 1 and isinstance(test.ops[0], ast.NotIn)
                        and receiver_field(test.left, loop.target.id) and dotted(test.comparators[0]) == key
                        and len(guard.body) == 1 and isinstance(guard.body[0], ast.Raise)):
                    return True
    return False


def physical_jsonl_lines_request(question):
    """Recognize a paired question about skipped blanks and syntax coordinates."""
    return all(re.search(pattern, question, re.I) for pattern in (
        r"\b(?:JSONL|JSON\s+Lines)\b",
        r"\b(?:blank|empty|whitespace-only)\s+(?:(?:JSONL|JSON\s+Lines)\s+)?lines?\b",
        r"\b(?:syntax|decod(?:e|ing)|pars(?:e|ing))\s+errors?\b",
        r"\b(?:physical|original|input(?:\s+file)?)\s+line\s+numbers?\b",
    ))


def reports_physical_jsonl_lines(source, function):
    """Find a blank skip and syntax diagnostic tied to one enumerated input."""
    imports, _, module_names = bindings(source.tree, source.path)
    _, stable, local = bindings(function, source.path)
    if "enumerate" in module_names | local:
        return False

    def imported(expression, expected):
        head, dot, tail = dotted(expression).partition(".")
        return head not in local and imports.get(head, "") + dot + tail == expected

    for opened in function.body:
        if not isinstance(opened, ast.With) or len(opened.items) != 1:
            continue
        item = opened.items[0]
        handle = dotted(item.optional_vars)
        context = item.context_expr
        if handle not in stable or not isinstance(context, ast.Call):
            continue
        opened_by = context.func
        if not ((dotted(opened_by) == "open" and "open" not in module_names | local)
                or (isinstance(opened_by, ast.Attribute) and opened_by.attr == "open"
                    and isinstance(opened_by.value, ast.Call)
                    and imported(opened_by.value.func, "pathlib.Path"))):
            continue
        for loop in opened.body:
            if (not isinstance(loop, ast.For) or not isinstance(loop.target, ast.Tuple)
                    or len(loop.target.elts) != 2 or not all(isinstance(node, ast.Name) for node in loop.target.elts)):
                continue
            counter, line = [node.id for node in loop.target.elts]
            iteration = loop.iter
            if (counter not in stable or not isinstance(iteration, ast.Call)
                    or dotted(iteration.func) != "enumerate" or not iteration.args
                    or dotted(iteration.args[0]) != handle):
                continue
            offset = None
            if len(iteration.args) == 2 and not iteration.keywords:
                offset = iteration.args[1]
            if len(iteration.args) == 1 and len(iteration.keywords) == 1 and iteration.keywords[0].arg == "start":
                offset = iteration.keywords[0].value
            if not isinstance(offset, ast.Constant) or type(offset.value) is not int or offset.value != 1:
                continue
            if len(loop.body) < 3:
                continue
            strip, blank, decoding = loop.body[:3]
            if (not isinstance(strip, ast.Assign) or len(strip.targets) != 1 or dotted(strip.targets[0]) != line
                    or not isinstance(strip.value, ast.Call) or dotted(strip.value.func) != line + ".strip"
                    or strip.value.args or strip.value.keywords):
                continue
            if (not isinstance(blank, ast.If) or blank.orelse or len(blank.body) != 1
                    or not isinstance(blank.body[0], ast.Continue) or not isinstance(blank.test, ast.UnaryOp)
                    or not isinstance(blank.test.op, ast.Not) or dotted(blank.test.operand) != line):
                continue
            if (not isinstance(decoding, ast.Try) or len(decoding.body) != 1
                    or not isinstance(parse := decoding.body[0], ast.Assign)
                    or not isinstance(parse.value, ast.Call) or not imported(parse.value.func, "json.loads")
                    or len(parse.value.args) != 1 or dotted(parse.value.args[0]) != line or parse.value.keywords):
                continue
            for handler in decoding.handlers:
                if not imported(handler.type, "json.JSONDecodeError") or len(handler.body) != 1:
                    continue
                reported = handler.body[0]
                if isinstance(reported, ast.Return):
                    payload = reported.value
                elif isinstance(reported, ast.Raise):
                    payload = reported.exc
                else:
                    continue
                fields = [payload]
                if isinstance(payload, ast.Call):
                    fields = [*payload.args, *(kw.value for kw in payload.keywords)]
                for field in fields:
                    messages = field.elts if isinstance(field, (ast.List, ast.Tuple)) else (field,)
                    for message in messages:
                        if isinstance(message, ast.JoinedStr) and any(
                            isinstance(part, ast.FormattedValue) and dotted(part.value) == counter
                            and part.format_spec is None
                            for part in message.values
                        ) and any(isinstance(part, ast.Constant) and "line" in tokens(str(part.value))
                                  for part in message.values):
                            return True
    return False


def unbuffered_json_lines_request(question):
    """Recognize an explicit no-retention requirement inside a named Python file."""
    return re.fullmatch(
        r"\s*(?:find|show|locate)\s+(?:the\s+)?streaming\s+(?:JSONL|JSON\s+lines)\s+"
        r"(?:validator|validation routine)\s+(?:here\s+)?(?:that\s+)?"
        r"(?:never\s+retains|does\s+not\s+retain)\s+(?:decoded|parsed)\s+"
        r"(?:records|rows)\s+in\s+memory\s*:\s*`?(?P<path>[A-Za-z0-9_./-]+\.py)`?[.?!]?\s*",
        question, re.I,
    )


def buffers_decoded_records(source, function):
    """Check that per-line JSON decoding fills a list passed to a batch consumer."""
    imports, _, _ = bindings(source.tree, source.path)
    _, stable, local = bindings(function, source.path)

    def decode(call):
        if not isinstance(call, ast.Call):
            return False
        head, dot, tail = dotted(call.func).partition(".")
        return head not in local and imports.get(head, "") + dot + tail == "json.loads"

    body = function.body
    if not isinstance(body[-1], ast.Return) or not isinstance(consumer := body[-1].value, ast.Call):
        return False
    passed = {dotted(node) for node in (*consumer.args, *(arg.value for arg in consumer.keywords))}
    initialized = {}
    for stmt in body[:-1]:
        if isinstance(stmt, ast.AnnAssign):
            target = stmt.target
            value = stmt.value
        elif isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
            value = stmt.value
        else:
            continue
        if (isinstance(target, ast.Name) and target.id in stable & passed
                and isinstance(value, ast.List) and not value.elts):
            initialized[target.id] = stmt.lineno
    if not initialized:
        return False

    for stmt in body[:-1]:
        if not isinstance(stmt, ast.With):
            continue
        for loop in stmt.body:
            if not isinstance(loop, ast.For):
                continue
            decoded = set()
            for statement in loop.body:
                if isinstance(statement, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                    break
                candidates = statement.body if isinstance(statement, ast.Try) else [statement]
                for item in candidates:
                    if (isinstance(item, ast.Assign) and len(item.targets) == 1
                            and isinstance(item.targets[0], ast.Name) and item.targets[0].id in stable
                            and decode(item.value)):
                        decoded.add(item.targets[0].id)
                if (isinstance(statement, ast.Expr) and isinstance(call := statement.value, ast.Call)
                        and isinstance(call.func, ast.Attribute) and call.func.attr == "append"
                        and initialized.get(dotted(call.func.value), stmt.lineno) < stmt.lineno
                        and len(call.args) == 1 and not call.keywords and dotted(call.args[0]) in decoded):
                    return True
    return False


def independent_prefix_request(question):
    """Extract a named unconditional rejection of strings with a literal prefix."""
    return re.fullmatch(
        r"\s*(?:show|find|locate)\s+`?(?P<name>[A-Za-z_]\w*(?:\.\w+)*)`?\s+"
        r"(?:rejecting|refusing)\s+(?:any|all)\s+`?(?P<prefix>[A-Za-z0-9_-]+)`?[ -]prefixed\s+"
        r"(?P<item>[A-Za-z_]\w*)\s+regardless\s+of\s+(?:(?:its|their|the)\s+)?"
        r"`?(?P<excluded>[A-Za-z_]\w*)`?(?:\s+score)?[.?!]?\s*",
        question,
        re.I,
    )


def rejects_independent_prefix(source, function, prefix, item, excluded):
    """Require a direct prefix guard on an input and an immediate rejection."""
    _, _, module_names = bindings(source.tree, source.path)
    _, stable, local = bindings(function, source.path)
    parameters = {arg.arg for arg in (*function.args.posonlyargs, *function.args.args,
                                     *function.args.kwonlyargs)}
    inputs = {name for name in parameters & stable if excluded not in name}

    def guard_input(condition):
        if (isinstance(condition, ast.Call) and dotted(condition.func) == "any"
                and "any" not in local | module_names and len(condition.args) == 1
                and not condition.keywords and isinstance(generator := condition.args[0], ast.GeneratorExp)
                and len(generator.generators) == 1):
            step = generator.generators[0]
            if (not step.is_async and not step.ifs and isinstance(step.target, ast.Name)
                    and dotted(step.iter) in inputs):
                return generator.elt, step.target.id
        if isinstance(condition, ast.Call) and isinstance(condition.func, ast.Attribute):
            input_name = dotted(condition.func.value)
            if input_name in inputs:
                return condition, input_name
        return None

    def matches_prefix(candidate):
        if candidate is None:
            return False
        call, name = candidate
        return (name in {item, item.removesuffix("s")} and isinstance(call, ast.Call)
                and dotted(call.func) == name + ".startswith" and len(call.args) == 1
                and not call.keywords and isinstance(call.args[0], ast.Constant)
                and call.args[0].value == prefix)

    def rejects(outcome):
        if isinstance(outcome, ast.Raise):
            return True
        if not isinstance(outcome, ast.Return):
            return False
        value = outcome.value
        if isinstance(value, ast.Tuple) and value.elts:
            value = value.elts[0]
        return isinstance(value, ast.Constant) and value.value is False

    for statement in function.body:
        if (isinstance(statement, ast.If) and len(statement.body) == 1
                and matches_prefix(guard_input(statement.test)) and rejects(statement.body[0])):
            return True
        prior = ast.Module(body=[statement], type_ignores=[])
        if any(isinstance(line, (ast.Return, ast.Raise)) for line in local_nodes(prior)):
            break
    return False


def post_copy_digest_request(question):
    """Bind a post-copy digest lookup to a named source operation."""
    return re.fullmatch(
        r"\s*in\s+`?(?P<name>[A-Za-z_]\w*(?:\.\w+)*)`?\s*,\s+"
        r"(?:within\s+[\w -]+,\s+)?"
        r"(?:show|find|locate)\s+(?:the\s+)?(?:digest|hash|checksum)\s+"
        r"(?:verification|validation|check)\s+(?:performed\s+)?"
        r"after\s+(?:(?P<each>each)\s+|the\s+)?(?:[\w-]+\s+){0,3}cop(?:y|ies)[.?!]?\s*",
        question,
        re.I,
    )


def verifies_copied_digest(source, function, *, each):
    """Find bound copy, destination read, digest, and mismatch rejection in order."""
    imports, _, module_names = bindings(source.tree, source.path)
    _, stable, local = bindings(function, source.path)

    def call_target(call):
        if not isinstance(call, ast.Call):
            return ""
        head, dot, tail = dotted(call.func).partition(".")
        return imports[head] + dot + tail if head in imports and head not in local else ""

    def binary_read(call, destination):
        if not isinstance(call, ast.Call) or call.keywords:
            return False
        if dotted(call.func) == "open" and "open" not in local | module_names:
            return (len(call.args) == 2 and dotted(call.args[0]) == destination
                    and isinstance(call.args[1], ast.Constant) and call.args[1].value == "rb")
        return (dotted(call.func) == destination + ".open" and len(call.args) == 1
                and isinstance(call.args[0], ast.Constant) and call.args[0].value == "rb")

    def digest_binding(statement, destination):
        if not isinstance(statement, ast.With) or len(statement.items) != 1 or len(statement.body) != 1:
            return None
        context = statement.items[0]
        handle = dotted(context.optional_vars)
        if handle not in stable or not binary_read(context.context_expr, destination):
            return None
        assignment = statement.body[0]
        if not isinstance(assignment, ast.Assign) or len(assignment.targets) != 1:
            return None
        result = dotted(assignment.targets[0])
        call = assignment.value
        if (result not in stable or not isinstance(call, ast.Call) or call.args or call.keywords
                or not isinstance(call.func, ast.Attribute) or call.func.attr != "hexdigest"):
            return None
        digest = call.func.value
        if (call_target(digest) != "hashlib.file_digest" or len(digest.args) != 2
                or digest.keywords or dotted(digest.args[0]) != handle
                or not isinstance(digest.args[1], ast.Constant) or not isinstance(digest.args[1].value, str)):
            return None
        return result

    def checks(statements):
        for copy_stmt, digest_stmt, guard in zip(statements, statements[1:], statements[2:]):
            if not isinstance(copy_stmt, ast.Expr):
                continue
            call = copy_stmt.value
            if call_target(call) not in {"shutil.copyfile", "shutil.copy2"} or len(call.args) != 2 or call.keywords:
                continue
            destination = dotted(call.args[1])
            if destination not in stable or destination == dotted(call.args[0]):
                continue
            digest = digest_binding(digest_stmt, destination)
            if not digest or not isinstance(guard, ast.If) or len(guard.body) != 1:
                continue
            condition = guard.test
            if (not isinstance(condition, ast.Compare) or len(condition.ops) != 1
                    or not isinstance(condition.ops[0], ast.NotEq) or not isinstance(guard.body[0], ast.Raise)):
                continue
            operands = (dotted(condition.left), dotted(condition.comparators[0]))
            if digest in operands and any(value and value not in {digest, destination} for value in operands):
                return True
        return False

    if not each and checks(function.body):
        return True
    return any(isinstance(stmt, ast.For) and checks(stmt.body) for stmt in function.body)


def callable_threshold_request(question):
    """Extract a numeric rejection bound requested inside an explicit signature."""
    return re.fullmatch(
        r"\s*(?:show|find|locate)\s+[^?;]+?\s+(?:in|inside|within)\s+"
        r"`?(?P<name>[A-Za-z_]\w*(?:\.\w+)*)\(\s*(?P<parameters>\w+(?:\s*,\s*\w+)*)?\s*\)`?"
        r"\s+that\s+rejects\s+(?:the\s+)?(?P<quantity>[A-Za-z][\w -]*?)\s+"
        r"(?P<direction>above|below)\s+(?P<bound>[+-]?(?:\d{1,32}(?:\.\d{1,32})?|\.\d{1,32}))[.?!]?\s*",
        question,
        re.I,
    )


def rejection_comparisons(function, direction, *, require_raise=False):
    """Yield value and bound from direct strict comparisons that reject the value."""
    expected = ast.Gt if direction == "above" else ast.Lt
    reversed_op = ast.Lt if direction == "above" else ast.Gt
    for statement in function.body:
        if isinstance(statement, (ast.Return, ast.Raise)):
            break
        if not isinstance(statement, ast.If) or len(statement.body) != 1:
            continue
        rejection = statement.body[0]
        if not (isinstance(rejection, ast.Raise) or
                (not require_raise and isinstance(rejection, ast.Return) and isinstance(rejection.value, ast.Constant)
                 and rejection.value.value is False)):
            continue
        comparison = statement.test
        if not isinstance(comparison, ast.Compare) or len(comparison.ops) != 1:
            continue
        left, right = comparison.left, comparison.comparators[0]
        if isinstance(comparison.ops[0], expected):
            yield left, right
        elif isinstance(comparison.ops[0], reversed_op):
            yield right, left


def rejects_numeric_bound(function, quantity, direction, bound, words):
    """Require an exact executable threshold and a rejection on its true branch."""
    for value, threshold in rejection_comparisons(function, direction):
        try:
            literal = ast.literal_eval(threshold)
        except (TypeError, ValueError):
            continue
        if type(literal) in {int, float} and literal == bound and quantity <= set(words(dotted(value))):
            return True
    return False


def validator_bound_request(question):
    """Recognize a named schema-field validator and a nonliteral limit."""
    return re.fullmatch(
        r"\s*(?:show|find|locate)\s+(?:the\s+)?(?P<field>[\w -]+?)\s+validator\s+"
        r"(?:in|on|for)\s+`?(?P<owner>[A-Za-z_]\w*)`?\s+"
        r"(?:rejecting|that\s+rejects)\s+(?:(?:a|an|the)\s+)?(?:positive\s+)?"
        r"(?P<quantity>[\w -]+?)\s+(?P<direction>above|below|larger\s+than|smaller\s+than)\s+"
        r"(?:the\s+)?(?P<bound>[A-Za-z][\w -]*?)(?:\s+(?:allows?|permits?))?[.?!]?\s*",
        question, re.I,
    )


def bounded_field_validator(source, owner, field, quantity, bound, direction, words):
    """Bind decorator fields to a rejection based on the incoming validated value."""
    imports, _, _ = bindings(source.tree, source.path)
    _, _, class_names = bindings(owner, source.path)
    candidates = []
    for method in owner.body:
        if not isinstance(method, ast.FunctionDef):
            continue
        decorators = []
        for decorator in method.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue
            head, dot, tail = dotted(decorator.func).partition(".")
            if head not in class_names and imports.get(head, "") + dot + tail == "pydantic.field_validator":
                decorators.append(decorator)
        if len(decorators) != 1:
            continue
        value_terms = [set(words(arg.value)) for arg in decorators[0].args
                       if isinstance(arg, ast.Constant) and isinstance(arg.value, str)]
        if not any(field <= terms for terms in value_terms) or not any(quantity <= terms for terms in value_terms):
            continue
        positional = [arg.arg for arg in (*method.args.posonlyargs, *method.args.args)]
        validated = positional[1:] if positional[:1] in (["self"], ["cls"]) else positional
        stable = bindings(method, source.path)[1]
        if not validated or validated[0] not in stable:
            continue
        bound_inputs = stable & (set(positional) | {arg.arg for arg in method.args.kwonlyargs})
        bound_inputs.discard(validated[0])
        for value, threshold in rejection_comparisons(method, direction, require_raise=True):
            dependency = dotted(threshold)
            if (dotted(value) == validated[0] and dependency.split(".", 1)[0] in bound_inputs
                    and bound <= set(words(dependency))):
                candidates.append((owner.name + "." + method.name, source, method))
                break
    return candidates if len(candidates) == 1 else []


def member_set_comparison(question):
    """Recognize an explicit request for a named member-set check."""
    return re.fullmatch(
        r"\s*(?:show|find|locate)\s+`?(?P<name>[A-Za-z_]\w*(?:\.\w+)*)`?\s+"
        r"(?:verifying|checking|requiring)\s+(?:the\s+)?(?:identical|same|equal)\s+sets\s+of\s+"
        r"(?P<members>[\w ]+?)(?:\s+when\s+`?(?P<flag>[A-Za-z_]\w*)\s*=\s*True`?)?[.?!]?\s*",
        question, re.I,
    )


def compares_set_members(tree, fn, path, members, flag, words):
    """Check membership equality in a supported validation or return statement."""
    _, _, module_names = bindings(tree, path)
    _, _, local = bindings(fn, path)

    def operand(value):
        if isinstance(value, ast.SetComp):
            return value
        if (isinstance(value, ast.Call) and dotted(value.func) == "set"
                and "set" not in module_names | local and len(value.args) == 1
                and not value.keywords):
            return value.args[0]
        return None

    def terms(value):
        result = set(words(ast.unparse(value)))
        return result | {term + "s" for term in result}

    def check(expr, op):
        if not isinstance(expr, ast.Compare) or len(expr.ops) != 1 or not isinstance(expr.ops[0], op):
            return False
        left, right = operand(expr.left), operand(expr.comparators[0])
        return (left is not None and right is not None and ast.dump(left) != ast.dump(right)
                and members <= terms(left) and members <= terms(right))

    def validation(statements):
        for stmt in statements:
            if isinstance(stmt, ast.Assert) and check(stmt.test, ast.Eq):
                return True
            if isinstance(stmt, ast.If) and check(stmt.test, ast.NotEq):
                if stmt.body and isinstance(stmt.body[0], ast.Raise):
                    return True
            if isinstance(stmt, ast.Return):
                return check(stmt.value, ast.Eq)
        return False

    if flag is None:
        return validation(fn.body)
    for stmt in fn.body:
        if isinstance(stmt, (ast.Return, ast.Raise)):
            break
        if isinstance(stmt, ast.If) and dotted(stmt.test).rsplit(".", 1)[-1] == flag:
            if validation(stmt.body):
                return True
    return False


def existing_key_replacement(question):
    replacement = re.search(
        r"\b(?:replac(?:e[sd]?|ing)|overwrit(?:e[sd]?|ing))\s+(?:the\s+)?"
        r"`?(?P<field>[A-Za-z_]\w*)`?\s+(?:when|if)\s+(?P<condition>[^,;?.!]+)[.?!]?\s*$",
        question, re.I,
    )
    if replacement and re.search(r"\b(?:already|again|existing|duplicate)\b", replacement["condition"], re.I):
        return replacement
    return None


def verifies_signature(node, path, trusted_signer, words):
    """Recognize an explicit signature call and a linked trust-store lookup."""
    def named(value, name):
        return name in words(dotted(value))

    def from_trust_store(value, line):
        if isinstance(value, ast.Name):
            value = assigned_value(node, value.id, line, path)
        if not isinstance(value, ast.Subscript):
            return False
        store = set(words(dotted(value.value)))
        return "trusted" in store and bool(store & {"signer", "key", "certificate"})

    for call in local_nodes(node):
        if not isinstance(call, ast.Call):
            continue
        name = call.func.attr if isinstance(call.func, ast.Attribute) else dotted(call.func)
        if name not in {"verify", "verify_signature", "validate_signature", "check_signature"}:
            continue
        if not (any(named(value, "signature") for value in call.args)
                or any(kw.arg == "signature" and not isinstance(kw.value, ast.Constant)
                       for kw in call.keywords)):
            continue
        operands = [*call.args, *(kw.value for kw in call.keywords)]
        if isinstance(call.func, ast.Attribute):
            operands.append(call.func.value)
        if not trusted_signer or any(from_trust_store(value, call.lineno) for value in operands):
            return True
    return False


def appends_json_lines(tree, node, path, validate):
    """Check append mode and a newline-terminated write of the validated record."""
    contexts = [stmt for stmt in node.body if isinstance(stmt, ast.With) and len(stmt.items) == 1]
    if not contexts:
        return False
    imports, _, module_names = bindings(tree, path)
    _, stable, local = bindings(node, path)

    def imported(call):
        if not isinstance(call, ast.Call):
            return ""
        head, dot, tail = dotted(call.func).partition(".")
        return imports[head] + dot + tail if head in imports and head not in local else ""

    def writes(statements, handle, loop_record=None):
        validated = set()
        serialized_records = {}
        for stmt in statements:
            if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                break
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and imported(stmt.value) == "dataclasses.asdict":
                name = dotted(stmt.targets[0])
                if name in stable and len(stmt.value.args) == 1 and not stmt.value.keywords:
                    serialized_records[name] = dotted(stmt.value.args[0])
            if not isinstance(stmt, ast.Expr) or not isinstance(call := stmt.value, ast.Call):
                continue
            if isinstance(call.func, ast.Attribute) and call.func.attr == "validate" and not call.args and not call.keywords:
                validated.add(dotted(call.func.value))
            if dotted(call.func) != handle + ".write" or len(call.args) != 1 or call.keywords:
                continue
            line = call.args[0]
            if not (isinstance(line, ast.BinOp) and isinstance(line.op, ast.Add)
                    and isinstance(line.right, ast.Constant) and line.right.value == "\n"
                    and imported(line.left) == "json.dumps" and len(line.left.args) == 1):
                continue
            record = dotted(line.left.args[0])
            record = serialized_records.get(record, record)
            if record and (loop_record is None or record == loop_record) and (not validate or record in validated):
                return True
        return False

    for stmt in contexts:
        item = stmt.items[0]
        handle, opened = dotted(item.optional_vars), item.context_expr
        if not isinstance(opened, ast.Call) or not handle or handle not in stable:
            continue
        receiver_open = isinstance(opened.func, ast.Attribute) and opened.func.attr == "open"
        builtin_open = dotted(opened.func) == "open" and "open" not in local | module_names
        if not (receiver_open or builtin_open):
            continue
        mode_arg = 0 if receiver_open else 1
        mode = opened.args[mode_arg] if len(opened.args) > mode_arg else next(
            (kw.value for kw in opened.keywords if kw.arg == "mode"), None,
        )
        if not isinstance(mode, ast.Constant) or mode.value not in ("a", "at", "a+", "at+", "a+t"):
            continue
        if writes(stmt.body, handle):
            return True
        for loop in stmt.body:
            if isinstance(loop, ast.For) and isinstance(loop.target, ast.Name) and loop.target.id in stable:
                if writes(loop.body, handle, loop.target.id):
                    return True
    return False


def writes_existing_key(node, field):
    """Require a matching field write on a path reachable for an existing key."""
    boundaries = (ast.Return, ast.Raise, ast.If, ast.Try, ast.Match, ast.For,
                  ast.AsyncFor, ast.While, ast.With, ast.AsyncWith)

    def keys(statements):
        for stmt in statements:
            if isinstance(stmt, boundaries):
                break
            if isinstance(stmt, ast.Assign):
                targets = stmt.targets
            elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                targets = (stmt.target,)
            else:
                continue
            for target in targets:
                if isinstance(target, ast.Attribute) and target.attr == field and isinstance(target.value, ast.Subscript):
                    yield ast.dump(target.value.value), ast.dump(target.value.slice)
                if isinstance(target, ast.Subscript):
                    value = stmt.value
                    matches = (
                        isinstance(value, ast.Dict)
                        and any(isinstance(key, ast.Constant) and key.value == field for key in value.keys)
                    ) or (
                        isinstance(value, ast.Call) and any(kw.arg == field for kw in value.keywords)
                    )
                    if matches:
                        yield ast.dump(target.value), ast.dump(target.slice)

    if next(keys(node.body), None) is not None:
        return True
    for stmt in node.body:
        if not isinstance(stmt, boundaries):
            continue
        if not isinstance(stmt, ast.If) or not isinstance(stmt.test, ast.Compare) or len(stmt.test.ops) != 1:
            break
        op = stmt.test.ops[0]
        if not isinstance(op, (ast.In, ast.NotIn)):
            break
        guarded_key = ast.dump(stmt.test.comparators[0]), ast.dump(stmt.test.left)
        existing = stmt.body if isinstance(op, ast.In) else stmt.orelse
        return guarded_key in keys(existing)
    return False


def descriptor_sync_scope(question):
    """Recognize an explicit file-and-parent fsync request."""
    return bool(re.search(
        r"\b(?:os\.)?fsync`?\s+(?:both\s+)?(?:the\s+)?file\s+and\s+"
        r"(?:its\s+|the\s+)?parent\s+directory\b",
        question, re.I,
    ))


def syncs_file_and_parent(tree, node, path):
    """Find direct stdlib fsync calls on a file and its parent's descriptors."""
    imports, _, _ = bindings(tree, path)
    _, stable, local = bindings(node, path)

    def os_call(call, method):
        if not isinstance(call, ast.Call) or not call.args or call.keywords:
            return False
        head, dot, tail = dotted(call.func).partition(".")
        target = imports.get(head, "")
        return head not in local and target + dot + tail == "os." + method

    def sync_argument(stmt):
        if isinstance(stmt, ast.Expr) and os_call(stmt.value, "fsync") and len(stmt.value.args) == 1:
            return stmt.value.args[0]
        return None

    files = set()
    for index, stmt in enumerate(node.body):
        if isinstance(stmt, (ast.Return, ast.Raise)):
            break
        if isinstance(stmt, ast.With) and len(stmt.items) == 1:
            item = stmt.items[0]
            opened, handle = item.context_expr, item.optional_vars
            if (isinstance(handle, ast.Name) and handle.id in stable and
                    isinstance(opened, ast.Call) and isinstance(opened.func, ast.Attribute)
                    and opened.func.attr == "open" and isinstance(opened.func.value, ast.Name)
                    and opened.func.value.id in stable):
                for line in stmt.body:
                    if isinstance(line, (ast.Return, ast.Raise)):
                        break
                    arg = sync_argument(line)
                    if (isinstance(arg, ast.Call) and dotted(arg.func) == handle.id + ".fileno"
                            and not arg.args and not arg.keywords):
                        files.add(opened.func.value.id)
        if not (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id in stable
                and os_call(stmt.value, "open") and len(stmt.value.args) >= 2):
            continue
        parent = stmt.value.args[0]
        if not (isinstance(parent, ast.Attribute) and parent.attr == "parent"
                and isinstance(parent.value, ast.Name) and parent.value.id in files):
            continue
        following = node.body[index + 1:index + 2]
        if following and isinstance(following[0], ast.Try):
            following = following[0].body[:1]
        if following and dotted(sync_argument(following[0])) == stmt.targets[0].id:
            return True
    return False


def source_action_requirements(question):
    """Compile executable relationships asserted explicitly in source requests."""
    method = re.search(r"\bby (?:calling|invoking) (?:its|their) `?([A-Za-z_]\w*)`? method\b", question, re.I)
    failure = re.search(
        r"\b(?:exception|error)\s+(?:raised|thrown)\s+(?:when|if)\s+"
        r"`?([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)`?(?:\(\))?\s+fails?[.?!]?\s*$",
        question, re.I,
    )
    rollback = bool(re.search(r"\brollback\b[^?;]{0,180}\b(?:if|when|after)\b", question, re.I))
    rejection = re.search(
        r"\b(?:rejects?|refuses?)\s+([^?;]{1,72}?)\s+before\s+([a-z]+ing)\b",
        question, re.I,
    )
    before = ()
    if rejection and (operations := operation_words(rejection[2])):
        terms = set(words(rejection[1])) - {"a", "an", "the", "any"}
        if terms:
            before = (terms, operations)
    return (method[1] if method else "", failure[1] if failure else "", rollback, before)


def source_data_requirements(question):
    """Distinguish named executable inputs from incidental subject matches."""
    technique = re.search(r"(?i:\busing\s+)`?([A-Z][A-Za-z0-9_]+)`?[.?!]?\s*$", question)
    document = re.search(
        r"(?i:\bagainst\s+(?:a|an|the)\s+)([A-Z][A-Za-z0-9_]*(?:\s+[A-Z][A-Za-z0-9_]*){0,3})"
        r"(?i:\s+(?:document|schema))[.?!]?\s*$", question,
    )
    empty = re.search(
        r"\b(?:rejects?|refuses?)\s+(?:an?\s+)?empty\s+`?([A-Za-z_]\w*)`?"
        r"\s+(?:mapping|dict(?:ionary)?|list|collection|sequence)\b", question, re.I,
    )
    selector = re.search(
        r"\b(?:select|choose|choos|selecting)\w*\b[^?;]{1,100}\bbased on\s+(?:its|the)\s+"
        r"`?([A-Za-z_]\w*)`?\s+(?:argument|parameter)[.?!]?\s*$", question, re.I,
    )
    named = (document[1], "document") if document else (technique[1], "technique") if technique else ()
    return named, empty[1] if empty else "", selector[1] if selector else ""


def _reachable_statements(body):
    for stmt in body:
        yield stmt
        if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            break


_PRODUCED_TYPE = re.compile(
    r"\b(?i:produc(?:e[sd]?|ing))\s+(?:(?i:an?\s+))?"
    r"(?:`(?P<quoted>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)`|"
    r"(?P<bare>(?:[A-Za-z_]\w*\.)*[A-Z][a-z0-9]+[A-Z]\w*))"
    r"(?=\s|[.?!,;]|$)"
)


def producer_requirements(question):
    match = _PRODUCED_TYPE.search(question)
    if not match:
        return "", ""
    action = re.search(
        r"\b(?:calls?|invokes?|runs?|executes?)\s+(?:an?\s+|the\s+)?"
        r"`?([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)`?\s+to\s+$",
        question[:match.start()], re.I,
    )
    return match["quoted"] or match["bare"], action[1] if action else ""


def returns_constructed_type(source, node, requested_type, input_callable):
    """Require a returned construction, with stable class or import binding."""
    imports, stable, names = bindings(source.tree, source.path)
    _, local_stable, local_names = bindings(node, source.path)
    if not stable or any(
        isinstance(item, (ast.Global, ast.Nonlocal)) for item in local_nodes(node)
    ):
        return False
    local_classes = {
        item.name for item in source.tree.body
        if isinstance(item, ast.ClassDef) and item.name in stable and not item.decorator_list
    }
    expected = words(requested_type)
    constructed = set()
    input_values = set()

    def evaluates_input(value):
        if not isinstance(value, ast.Call):
            return False
        name = dotted(value.func)
        return name == input_callable or ("." not in input_callable and name.endswith("." + input_callable))

    def constructor(value):
        if not isinstance(value, ast.Call):
            return False
        head, _, suffix = dotted(value.func).partition(".")
        if head in local_names or head not in names:
            return False
        if head in imports:
            target = ".".join(filter(None, (imports[head], suffix)))
        elif head in local_classes and not suffix:
            target = head
        else:
            return False
        target = target if "." in requested_type else target.rsplit(".", 1)[-1]
        if words(target) != expected:
            return False
        return not input_callable or any(
            evaluates_input(argument) or dotted(argument) in input_values
            for argument in (*value.args, *(kw.value for kw in value.keywords))
        )

    for stmt in _reachable_statements(node.body):
        if isinstance(stmt, ast.Return):
            return constructor(stmt.value) or dotted(stmt.value) in constructed
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(target := stmt.targets[0], ast.Name) and target.id in local_stable):
            if input_callable and evaluates_input(stmt.value):
                input_values.add(target.id)
            if constructor(stmt.value):
                constructed.add(target.id)
    return False


def returned_constructor_method_inputs(source, node):
    """Find receiver method results passed directly to a local constructor."""
    body = node.body[int(ast.get_docstring(node) is not None):]
    positional = node.args.posonlyargs + node.args.args
    if node.decorator_list or not positional or len(body) != 1 or not isinstance(body[0], ast.Return):
        return set()
    value = body[0].value
    if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name):
        return set()
    imports, stable, _ = bindings(source.tree, source.path)
    name = value.func.id
    _, local_stable, local = bindings(node, source.path)
    receiver = positional[0].arg
    if name not in stable or name in local or receiver not in local_stable:
        return set()
    target = next((item for item in source.tree.body
                   if isinstance(item, ast.ClassDef) and item.name == name), None)
    if target is None:
        return set()
    for decorator in target.decorator_list:
        func = decorator.func if isinstance(decorator, ast.Call) else decorator
        if not isinstance(func, ast.Name) or imports.get(func.id) != "dataclasses.dataclass":
            return set()
    return {
        argument.func.attr
        for argument in (*value.args, *(kw.value for kw in value.keywords))
        if isinstance(argument, ast.Call) and isinstance(argument.func, ast.Attribute)
        and isinstance(argument.func.value, ast.Name) and argument.func.value.id == receiver
    }


def _direct_calls(body):
    for stmt in _reachable_statements(body):
        if isinstance(stmt, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)):
            yield from (item for item in local_nodes(ast.Module(body=[stmt])) if isinstance(item, ast.Call))


def streams_file_digest(source, node):
    """Bind a binary read and repeated digest update to the returned result."""
    if node.decorator_list:
        return False
    statements = node.body[int(ast.get_docstring(node) is not None):]
    if len(statements) != 3:
        return False
    initialize, block, returned = statements
    if (not isinstance(initialize, ast.Assign) or len(initialize.targets) != 1
            or not isinstance(digest := initialize.targets[0], ast.Name)
            or not isinstance(constructor := initialize.value, ast.Call)
            or constructor.args or constructor.keywords):
        return False
    imports, _, module_names = bindings(source.tree, source.path)
    _, stable, locals_ = bindings(node, source.path)
    head, separator, member = dotted(constructor.func).partition(".")
    target = imports.get(head, "") + separator + member
    if head in locals_ or target not in _FIXED_LENGTH_DIGESTS:
        return False
    if not (isinstance(returned, ast.Return) and isinstance(result := returned.value, ast.Call)
            and not result.args and not result.keywords
            and dotted(result.func) in {digest.id + ".hexdigest", digest.id + ".digest"}):
        return False
    if (not isinstance(block, ast.With) or len(block.items) != 1 or len(block.body) != 1
            or not isinstance(handle := block.items[0].optional_vars, ast.Name)
            or not isinstance(opened := block.items[0].context_expr, ast.Call)
            or not isinstance(opened.func, ast.Attribute) or opened.func.attr != "open"
            or len(opened.args) != 1 or opened.keywords
            or not isinstance(opened.args[0], ast.Constant) or opened.args[0].value != "rb"):
        return False
    arguments = {arg.arg for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)}
    filename = dotted(opened.func.value)
    if filename not in arguments & stable:
        return False

    loop = block.body[0]
    if isinstance(loop, ast.For) and not loop.orelse:
        if (not isinstance(chunk := loop.target, ast.Name)
                or not isinstance(iterator := loop.iter, ast.Call) or dotted(iterator.func) != "iter"
                or "iter" in module_names | locals_ or iterator.keywords or len(iterator.args) != 2
                or not isinstance(reader := iterator.args[0], ast.Lambda)
                or any(ast.iter_child_nodes(reader.args))
                or not isinstance(end := iterator.args[1], ast.Constant) or end.value != b""):
            return False
        read = reader.body
    elif (isinstance(loop, ast.While) and not loop.orelse and isinstance(loop.test, ast.NamedExpr)
          and isinstance(chunk := loop.test.target, ast.Name)):
        read = loop.test.value
    else:
        return False
    if len({digest.id, handle.id, chunk.id}) != 3 or not {digest.id, handle.id, chunk.id} <= stable:
        return False
    if not (isinstance(read, ast.Call) and dotted(read.func) == handle.id + ".read"
            and len(read.args) == 1 and not read.keywords):
        return False
    length = read.args[0]
    if isinstance(length, ast.Constant):
        bounded = type(length.value) is int and length.value > 0
    else:
        bounded = (
            isinstance(length, ast.BinOp) and isinstance(length.op, (ast.Mult, ast.LShift))
            and all(isinstance(value, ast.Constant) and type(value.value) is int and value.value > 0
                    for value in (length.left, length.right))
        )
    if not bounded or len(loop.body) != 1:
        return False
    update = loop.body[0]
    return (isinstance(update, ast.Expr) and isinstance(call := update.value, ast.Call)
            and dotted(call.func) == digest.id + ".update" and not call.keywords
            and len(call.args) == 1 and dotted(call.args[0]) == chunk.id)


def _call_resources(call, imports):
    values = [*call.args, *(item.value for item in call.keywords)]
    if isinstance(call.func, ast.Attribute):
        receiver = dotted(call.func.value)
        if receiver and receiver.partition(".")[0] not in imports:
            return {receiver}
    return {name for value in values if (name := dotted(value))}


def _compensates(block, imports):
    active = set().union(*(_call_resources(call, imports) for call in _direct_calls(block.body)))
    if not active:
        return False
    for handler in block.handlers:
        for stmt in _reachable_statements(handler.body):
            if isinstance(stmt, ast.Delete) and any(
                isinstance(target, (ast.Attribute, ast.Subscript)) and dotted(target.value) in active
                for target in stmt.targets
            ):
                return True
        for call in _direct_calls(handler.body):
            target = dotted(call.func).rsplit(".", 1)[-1]
            if (_call_resources(call, imports) & active
                    and (operation_words(target) & {"delete"}
                         or words(target) and words(target)[0] in {"rollback", "restore", "revert", "undo"})):
                return True
    return False


def _named_calls(node, path, tree):
    local_imports, _, names = bindings(node, path)
    module = bindings(tree, path)[0]

    def target(call):
        name = dotted(call.func)
        head, _, tail = name.partition(".")
        if head in names and head not in local_imports:
            return ""
        origin = local_imports.get(head, module.get(head, head))
        return ".".join(filter(None, (origin, tail)))

    return target


def _empty_rejection(source, node, field):
    local_names = bindings(node, source.path)[2]
    shadowed = local_names | bindings(source.tree, source.path)[2]
    inputs = {a.arg for a in (*node.args.args, *node.args.posonlyargs, *node.args.kwonlyargs)}
    targets = {field} if field in inputs else set()
    if "self" in inputs:
        targets.add("self." + field)
    for stmt in _reachable_statements(node.body):
        if not isinstance(stmt, ast.If) or not any(isinstance(item, ast.Raise)
                                                 for item in _reachable_statements(stmt.body)):
            continue
        checks = stmt.test.values if isinstance(stmt.test, ast.BoolOp) and isinstance(stmt.test.op, ast.Or) else [stmt.test]
        for test in checks:
            if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) and dotted(test.operand) in targets:
                return True
            if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
                continue
            for subject, empty in ((test.left, test.comparators[0]), (test.comparators[0], test.left)):
                if dotted(subject) in targets and (
                    isinstance(empty, ast.Dict) and not empty.keys
                    or isinstance(empty, (ast.List, ast.Tuple)) and not empty.elts
                ):
                    return True
                if ("len" not in shadowed and isinstance(subject, ast.Call) and dotted(subject.func) == "len"
                        and len(subject.args) == 1 and not subject.keywords and dotted(subject.args[0]) in targets
                        and isinstance(empty, ast.Constant) and type(empty.value) is int and empty.value == 0):
                    return True
    return False


def _selects_with_argument(source, node, name):
    params = {a.arg for a in (*node.args.args, *node.args.posonlyargs, *node.args.kwonlyargs)}
    if name not in params or name not in bindings(node, source.path)[1]:
        return False

    def selector(value):
        if isinstance(value, ast.Subscript):
            return dotted(value.slice) == name and bool(dotted(value.value))
        if isinstance(value, ast.Call):
            label = set(words(dotted(value.func).rsplit(".", 1)[-1]))
            return bool(label & {"select", "choose", "lookup", "resolve", "for"}) and any(
                dotted(arg) == name for arg in (*value.args, *(kw.value for kw in value.keywords))
            )
        return False

    stable = bindings(node, source.path)[1]
    for offset, stmt in enumerate(_reachable_statements(node.body)):
        if isinstance(stmt, ast.Return):
            return selector(stmt.value)
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(target := stmt.targets[0], ast.Name)
                and target.id in stable and selector(stmt.value)):
            for following in _reachable_statements(node.body[offset + 1:]):
                if (isinstance(following, ast.Return) and following.value is not None
                        and any(isinstance(ref, ast.Name) and ref.id == target.id
                                for ref in local_nodes(ast.Module(body=[following])))):
                    return True
    return False


def _uses_named_mechanism(source, node, label, kind):
    target = _named_calls(node, source.path, source.tree)
    name = "".join(words(label))
    for call in local_nodes(node):
        if not isinstance(call, ast.Call):
            continue
        origin = target(call)
        parts = origin.split(".")
        if kind == "document":
            if (len(call.args) + len(call.keywords) < 2
                    or not operation_words(parts[-1]) & {"validate"}):
                continue
        elif any(kw.arg in {"method", "algorithm", "strategy"} and isinstance(kw.value, ast.Constant)
                 and isinstance(kw.value.value, str) and "".join(words(kw.value.value)) == name
                 for kw in call.keywords):
            return True
        if any(name in {"".join(words(part)), part.lower()} or name in words(part) for part in parts):
            return True
    return False


def satisfies_source_data(source, node, requirements):
    mechanism, empty, selector = requirements
    return (
        (not mechanism or _uses_named_mechanism(source, node, *mechanism))
        and (not empty or _empty_rejection(source, node, empty))
        and (not selector or _selects_with_argument(source, node, selector))
    )


def satisfies_source_actions(source, node, requirements):
    method, failure, rollback, before = requirements
    nodes = tuple(local_nodes(node))
    if method:
        stable = bindings(node, source.path)[1]
        if not any(
            isinstance(loop, ast.For) and isinstance(loop.target, ast.Name)
            and loop.target.id in stable
            and any(dotted(item.func) == f"{loop.target.id}.{method}" for item in _direct_calls(loop.body))
            for loop in nodes
        ):
            return False
    if failure:
        target = _named_calls(node, source.path, source.tree)
        if not any(
            isinstance(block, ast.Try) and not block.finalbody
            and any(target(call) == failure for call in _direct_calls(block.body))
            and any(
                isinstance(stmt, ast.Raise)
                for handler in block.handlers for stmt in _reachable_statements(handler.body)
            )
            for block in nodes
        ):
            return False
    if rollback:
        imports = bindings(source.tree, source.path)[0] | bindings(node, source.path)[0]
        if not any(isinstance(block, ast.Try) and _compensates(block, imports) for block in nodes):
            return False
    if before:
        terms, operations = before
        guarded = False
        for stmt in _reachable_statements(node.body):
            if (isinstance(stmt, ast.If) and any(isinstance(branch, ast.Raise)
                                                for branch in _reachable_statements(stmt.body))):
                predicate = {
                    term for item in ast.walk(stmt.test) if isinstance(item, (ast.Name, ast.Attribute))
                    for term in words(dotted(item))
                }
                guarded |= terms <= predicate
            elif any(operations & operation_words(dotted(call.func)) for call in _direct_calls([stmt])):
                return guarded
        return False
    return True


def unsupported_action(sources, rows, question):
    evidence = tokens(" ".join(row[6] + " " + row[3] for row in rows[:2]))
    replacement = re.search(
        r"\baccept\w*\s+(?:a|an)\s+([a-z ]+?)\s+instead of\b", question, re.I
    )
    destination = re.search(
        r"\bsend\w*\b.*?\bto\s+(?:a|an)\s+([a-z ]+)[?.]?$", question, re.I
    )
    for requirement in (replacement, destination):
        if requirement:
            needed = tokens(requirement[1]) - {"the", "and"}
            if needed and not needed <= evidence:
                return "The selected passages do not establish the requested replacement or destination."
    requested = re.search(
        r"\b(queue|queues|send|sends|open|opens)\s+(?:a|an)\s+"
        r"([a-z]+(?:\s+[a-z]+){0,2}?)(?=\s+(?:when|for|after|before|to)\b|[?.]|$)",
        question,
        re.I,
    )
    if requested:
        action, subject = requested.groups()
        needed = tokens(subject)
        evidence = tokens(" ".join(row[6] + " " + row[3] for row in rows[:2]))
        if needed and not needed <= evidence:
            return "The selected passages do not establish the requested action and its object."
    follows = re.search(
        r"\b(?:follows?|traverses?)\s+(?:file\s+)?symlinks?\b", question, re.I
    )
    if not follows or re.search(
        r"\b(?:not|never|refuse\w*|reject\w*|prevent\w*)\b", question, re.I
    ):
        return None
    for row in rows[:2]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if path.suffix != ".py" or path.name.startswith("test_"):
            continue
        src = sources.load(path)
        if not src:
            continue
        for node in ast.walk(src[2]):
            if not isinstance(node, ast.If) or not row[4] <= node.lineno <= row[5]:
                continue
            terms = (
                node.test.values
                if isinstance(node.test, ast.BoolOp)
                and isinstance(node.test.op, ast.Or)
                else [node.test]
            )
            if (
                any(
                    isinstance(term, ast.Call)
                    and dotted(term.func).endswith(".is_symlink")
                    for term in terms
                )
                and len(node.body) == 1
                and isinstance(node.body[0], ast.Continue)
            ):
                return "The candidate skips symlinks; it does not establish the requested traversal."
    return None
