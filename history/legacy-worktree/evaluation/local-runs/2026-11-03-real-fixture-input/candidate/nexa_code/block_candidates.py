"""Locate an exception block and a candidate raise in the callable it invokes."""

import ast
import os
from pathlib import PurePosixPath

from .owner_candidates import from_module
from .pairing import bindings, dotted, local_nodes, tokens
from .receivers import assigned_value, imported_class, replaced_method, unique_best


def selected_block(sources, rows, question):
    matches = {}
    inspected = set()
    for row in rows[:6]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if not path.name.startswith("test_") or path.suffix != ".py":
            continue
        src = sources.load(path)
        if not src or src[3].get("pytest") != "pytest":
            continue
        definitions = []
        for node in src[2].body:
            if isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                definitions.extend(node.body)
            else:
                definitions.append(node)
        for test in definitions:
            if not isinstance(test, ast.FunctionDef) or not test.lineno <= row[4] <= test.end_lineno:
                continue
            key = (path, test.lineno)
            if key in inspected:
                continue
            inspected.add(key)
            local = bindings(test, path)[2]
            if not test.name.startswith("test_") or "pytest" in local:
                continue
            for block in local_nodes(test):
                if not isinstance(block, ast.With) or len(block.items) != 1 or len(block.body) != 1:
                    continue
                ctx = block.items[0].context_expr
                call = getattr(block.body[0], "value", None)
                if not (isinstance(ctx, ast.Call) and dotted(ctx.func) == "pytest.raises"
                        and len(ctx.args) == 1 and isinstance(call, ast.Call)):
                    continue
                msg = None
                if ctx.keywords:
                    if len(ctx.keywords) != 1 or ctx.keywords[0].arg != "match":
                        continue
                    literal = ctx.keywords[0].value
                    if not isinstance(literal, ast.Constant) or not isinstance(literal.value, str):
                        continue
                    msg = literal.value
                    if not msg or not all(c.isalnum() or c in " _-=" for c in msg):
                        continue
                # Require either the expected diagnostic or a specific input in the question.
                inputs = {n.value.lower() for n in ast.walk(call) if isinstance(n, ast.Constant)
                          and isinstance(n.value, str) and len(n.value) >= 3}
                mentions = inputs & question
                argument_names = {node.id for nested in ast.walk(call) if isinstance(nested, ast.Call)
                                  for arg in (*nested.args, *(kw.value for kw in nested.keywords))
                                  for node in [arg] if isinstance(node, ast.Name)}
                for helper in test.body:
                    if (not isinstance(helper, ast.FunctionDef) or helper.decorator_list
                            or helper.name not in argument_names & bindings(test, path)[1]
                            or len(helper.body) != 1 or len(helper.args.args) != 1):
                        continue
                    assignment = helper.body[0]
                    if (not isinstance(assignment, ast.Assign) or len(assignment.targets) != 1
                            or not isinstance(assignment.value, ast.Constant)):
                        continue
                    target = assignment.targets[0]
                    fields = set()
                    while isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                        if isinstance(target.slice.value, str):
                            fields.update(tokens(target.slice.value))
                        target = target.value
                    if isinstance(target, ast.Name) and target.id == helper.args.args[0].arg:
                        requested_fields = fields & question
                        if len(requested_fields) >= 2:
                            mentions |= requested_fields
                topic = tokens(test.name + " " + str(path)) & question
                diagnostic_terms = tokens(msg or "")
                diagnostic_requested = any(len(term) >= 3 and term not in {"the", "and", "for", "not"} and (word.startswith(term) or word in {prefix + term + suffix for prefix in ("over", "under") for suffix in ("", "d", "ed")})
                                           for term in diagnostic_terms for word in question)
                repeat = duplicate_requested(question) and repeated_argument(call)
                named_method = isinstance(call.func, ast.Attribute) and call.func.attr in question
                if len(topic) + named_method < 2 or not (diagnostic_requested or mentions or repeat or named_method):
                    continue
                target = called_definition(sources, src, path, test, local, call)
                if not target and isinstance(call.func,ast.Name) and call.func.id in src[4] and call.func.id not in local:
                    wrappers = [node for node in src[2].body if isinstance(node,ast.FunctionDef)
                                and node.name == call.func.id and not node.decorator_list]
                    if len(wrappers)==1:
                        wrapper=wrappers[0]
                        statements=wrapper.body[1:] if ast.get_docstring(wrapper) else wrapper.body
                        if len(statements)==1 and isinstance(statements[0],ast.Return) and isinstance(statements[0].value,ast.Call):
                            forwarded=statements[0].value
                            if (isinstance(forwarded.func,ast.Name) and forwarded.func.id in src[3]
                                    and forwarded.func.id not in bindings(wrapper,path)[2]):
                                target=from_module(sources,src[3][forwarded.func.id])
                if not target:
                    continue
                ip, data, fn = target
                body = list(local_nodes(fn))
                calls = {dotted(n.func) for n in body if isinstance(n, ast.Call)}
                stable = bindings(fn, ip)[1]
                for child in fn.body:
                    if (isinstance(child, ast.FunctionDef) and child.name in calls & stable
                            and not child.decorator_list):
                        body.extend(local_nodes(child))
                if msg and diagnostic_requested:
                    local_names = bindings(fn, ip)[2]
                    for child in data[2].body:
                        if (isinstance(child, ast.FunctionDef) and child.name in calls & data[4]
                                and child.name not in local_names and not child.decorator_list
                                and child is not fn):
                            body.extend(local_nodes(child))
                if msg and diagnostic_requested and isinstance(call.func, ast.Attribute):
                    owners = [cls for cls in data[2].body if isinstance(cls, ast.ClassDef) and fn in cls.body
                              and not cls.bases and not cls.keywords and not cls.decorator_list]
                    if len(owners) == 1 and fn.args.args and fn.args.args[0].arg == "self":
                        cls = owners[0]
                        for child in cls.body:
                            if (isinstance(child, ast.FunctionDef) and not child.decorator_list
                                    and child.name in bindings(cls, ip)[1]
                                    and "self." + child.name in calls
                                    and not replaced_method(fn, child.name, fn.end_lineno + 1, "self")
                                    and not replaced_method(test, child.name, call.lineno, dotted(call.func.value))):
                                body.extend(local_nodes(child))
                conditions = {id(stmt): ast.unparse(node.test) for node in body if isinstance(node, ast.If)
                              for stmt in node.body if isinstance(stmt, ast.Raise)}
                for guard in body:
                    if not (isinstance(guard, ast.Raise) and isinstance(guard.exc, ast.Call) and guard.exc.args):
                        continue
                    raised_name, expected_name = dotted(guard.exc.func), dotted(ctx.args[0])
                    broad_builtin = (expected_name == "Exception" and "Exception" not in local | src[5]
                                     and raised_name in {"ValueError", "TypeError", "RuntimeError", "KeyError", "OSError"}
                                     and raised_name not in data[5] | bindings(fn, ip)[2])
                    if raised_name != expected_name and not broad_builtin:
                        continue
                    message = ast.unparse(guard.exc.args[0])
                    shared = (tokens(message + " " + conditions.get(id(guard), "")) & question) - {"and", "for", "with"}
                    duplicate_guard = repeat and "duplicate" in tokens(message)
                    if not (diagnostic_requested or mentions or duplicate_guard):
                        if not named_method or not ((tokens(message) & question) - {call.func.attr}):
                            continue
                    if msg and msg not in message or not shared:
                        continue
                    score = len(shared) + len(topic) + 3 * (len(mentions) + duplicate_guard)
                    hits = ((row[0], src[0], "text", test.name, call.lineno, call.lineno, src[1][call.lineno-1]),
                            (os.fsencode(ip), data[0], "text", fn.name, guard.lineno, guard.lineno, data[1][guard.lineno-1]))
                    matches[hits] = (score, *hits)
    return unique_best(matches.values())


def duplicate_requested(question):
    return bool(question & {"duplicate", "repeated", "twice"} or {"same", "second"} <= question or {"two", "copie"} <= question or {"two", "sharing", "name"} <= question)


def repeated_argument(call):
    for seq in ast.walk(call):
        if isinstance(seq, (ast.List, ast.Tuple)):
            names = [el.id for el in seq.elts if isinstance(el, ast.Name)]
            if len(names) != len(set(names)):
                return True
    return False


def called_definition(sources, src, path, test, local, call):
    expr = call.func
    if isinstance(expr, ast.Name) and expr.id in src[3] and expr.id not in local:
        target = src[3][expr.id]
        direct = from_module(sources, target)
        if direct:
            return direct
        resolved = sources.resolve(target)
        if resolved:
            path, _, _, definition = resolved
            return path, sources.load(path), definition
        found = imported_class(sources, target)
        if found:
            path, cls = found
            data = sources.load(path)
            members = bindings(cls, path)
            if (not cls.decorator_list and not cls.keywords and len(cls.bases) == 1
                    and data[3].get(dotted(cls.bases[0])) == "pydantic.BaseModel"
                    and not {"__init__", "__new__"} & members[2]):
                validators = []
                for fn in cls.body:
                    if not isinstance(fn, ast.FunctionDef) or len(fn.decorator_list) != 1:
                        continue
                    dec = fn.decorator_list[0]
                    if (isinstance(dec, ast.Call) and data[3].get(dotted(dec.func)) == "pydantic.model_validator"
                            and not dec.args and len(dec.keywords) == 1 and dec.keywords[0].arg == "mode"
                            and isinstance(dec.keywords[0].value, ast.Constant) and dec.keywords[0].value.value == "after"):
                        validators.append(fn)
                if len(validators) == 1:
                    return path, data, validators[0]

            if not cls.decorator_list and not cls.keywords and "__new__" not in members[2] and "__init__" in members[1]:
                for method in cls.body:
                    if isinstance(method, ast.FunctionDef) and method.name == "__init__" and not method.decorator_list:
                        return path, data, method
            # Frozen changes assignment semantics, but preserves generated init/post-init.
            decorator = cls.decorator_list[0] if len(cls.decorator_list) == 1 else None
            if isinstance(decorator, ast.Call):
                if (decorator.args or any(k.arg != "frozen" or not isinstance(k.value, ast.Constant)
                                          or type(k.value.value) is not bool for k in decorator.keywords)):
                    decorator = None
                else:
                    decorator = decorator.func
            if (not cls.bases and not cls.keywords and len(cls.decorator_list) == 1
                    and data[3].get(dotted(decorator)) == "dataclasses.dataclass"
                    and "__init__" not in bindings(cls, path)[2]
                    and "__post_init__" in bindings(cls, path)[1]):
                for method in cls.body:
                    if isinstance(method, ast.FunctionDef) and method.name == "__post_init__" and not method.decorator_list:
                        return path, data, method
        return None
    if not isinstance(expr, ast.Attribute):
        return None
    receiver = expr.value
    if isinstance(receiver, ast.Name) and receiver.id in src[3] and receiver.id not in local:
        if replaced_method(test, expr.attr, call.lineno, receiver.id):
            return None
        from .receivers import module_attribute_safe
        module = src[3][receiver.id]
        stem = PurePosixPath(*module.split("."))
        parent = stem.parent / "__init__.py"
        package = sources.load(parent)
        if package and not module_attribute_safe(package[2], parent, stem.name, module, literal_collections=True):
            return None
        return from_module(sources, module + "." + expr.attr)
    if isinstance(receiver, ast.Name):
        if replaced_method(test, expr.attr, call.lineno, receiver.id):
            return None
        receiver = assigned_value(test, receiver.id, call.lineno, path)
    if not isinstance(receiver, ast.Call):
        return None
    name, _, suffix = dotted(receiver.func).partition(".")
    if name in local or name not in src[3]:
        return None
    target = ".".join(filter(None, (src[3][name], suffix)))
    found = imported_class(sources, target)
    if found:
        path, cls = found
        if expr.attr in bindings(cls, path)[1]:
            for fn in cls.body:
                if isinstance(fn, ast.FunctionDef) and fn.name == expr.attr and not fn.decorator_list:
                    return path, sources.load(path), fn
    return None
