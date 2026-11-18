"""Bounded candidate spans derived from assertions and values supplied by shortlisted tests."""

import ast
import os
import re
from pathlib import PurePosixPath
from .assertions import constructor_from_owner
from .guards import asserted_messages
from .mutation_candidates import expected_call
from .pairing import test_functions
from .pairing import bindings, dotted, local_nodes, tokens
from .receivers import imported_class
from .owner_candidates import from_module


def dependency_span(fn, key, lines, topic):
    returns = [s.value for s in fn.body if isinstance(s, ast.Return)]
    if len(returns) != 1 or not isinstance(returns[0], ast.Dict):
        return None
    expressions = [
        v
        for k, v in zip(returns[0].keys, returns[0].values)
        if isinstance(k, ast.Constant) and k.value == key
    ]
    if len(expressions) != 1:
        return None
    stable = bindings(fn, PurePosixPath())[1]
    assignments = {
        s.targets[0].id: s
        for s in fn.body
        if isinstance(s, ast.Assign)
        and len(s.targets) == 1
        and isinstance(s.targets[0], ast.Name)
        and s.targets[0].id in stable
    }
    pending = expressions.copy()
    used = set()
    anchors = []
    while pending and len(used) < 24:
        value = pending.pop()
        for n in ast.walk(value):
            if isinstance(n, ast.Name) and n.id in assignments and n.id not in used:
                stmt = assignments[n.id]
                if stmt.end_lineno >= value.lineno:
                    continue
                used.add(n.id)
                anchors.append(stmt.lineno)
                pending.append(stmt.value)
    if pending or not anchors:
        return None
    candidates = []
    for start in anchors:
        inside = [i for i in anchors if start <= i < start + 12]
        end = max(inside)
        relevance = len(tokens(" ".join(lines[i - 1] for i in inside)) & topic)
        candidates.append((len(inside), relevance, start - end, start, end))
    _, _, _, start, end = max(candidates)
    return start, end


def compared_returns(sources, path, src, test, topic):
    stable = bindings(test, path)[1]
    assigned = {
        s.targets[0].id: s.value
        for s in test.body
        if isinstance(s, ast.Assign)
        and len(s.targets) == 1
        and isinstance(s.targets[0], ast.Name)
        and s.targets[0].id in stable
        and isinstance(s.value, ast.Call)
    }
    for check in test.body:
        if not isinstance(check, ast.Assert):
            continue
        subs = [
            n
            for n in ast.walk(check.test)
            if isinstance(n, ast.Subscript)
            and isinstance(n.value, ast.Name)
            and n.value.id in assigned
            and isinstance(n.slice, ast.Constant)
            and isinstance(n.slice.value, str)
        ]
        if (
            len(subs) != 2
            or subs[0].value.id == subs[1].value.id
            or subs[0].slice.value != subs[1].slice.value
        ):
            continue
        calls = [assigned[s.value.id] for s in subs]
        name = dotted(calls[0].func)
        if (
            name != dotted(calls[1].func)
            or name not in src[3]
            or name in bindings(test, path)[2]
        ):
            continue
        if max(c.end_lineno for c in calls) >= check.lineno:
            continue
        resolved = sources.resolve(src[3][name])
        if not resolved:
            continue
        ip, oid, body, fn = resolved
        span = dependency_span(fn, subs[0].slice.value, body, topic)
        if not span:
            continue
        start, end = span
        yield (
            (
                os.fsencode(path),
                src[0],
                "text",
                test.name,
                check.lineno,
                check.lineno,
                src[1][check.lineno - 1],
            ),
            (
                os.fsencode(ip),
                oid,
                "text",
                fn.name,
                start,
                end,
                "\n".join(body[start - 1 : end]),
            ),
        )


def exception_observations(sources, path, src, test, topic, lookup):
    if src[3].get("pytest") != "pytest" or "pytest" in bindings(test, path)[2]:
        return
    for call, exc, msg in asserted_messages(test, lines=src[1], quoted=True):
        name = dotted(call.func)
        if (
            name not in src[3]
            or name in bindings(test, path)[2]
            or not ("'" in msg or '"' in msg)
        ):
            continue
        owner = imported_class(sources, src[3][name])
        if owner:
            pair = constructor_from_owner(
                sources, path, owner[0], owner[1].name, topic, lookup
            )
            if pair:
                yield (pair[:2], pair[2])
    for ctx in test.body:
        if not isinstance(ctx, ast.With):
            continue
        candidate = expected_call(src, path, test, ctx, sources)
        if not candidate:
            continue
        (ip, data, fn), exc, msg = candidate
        if msg:
            continue
        call = ctx.body[0].value
        literals = {
            arg.value
            for arg in call.args
            if isinstance(arg, ast.Constant)
            and isinstance(arg.value, str)
            and len(arg.value) >= 4
            and tokens(arg.value) & topic
        }
        if not literals:
            continue
        for n in local_nodes(fn):
            if (
                not isinstance(n, ast.Raise)
                or not isinstance(n.exc, ast.Call)
                or dotted(n.exc.func) != exc
            ):
                continue
            if not any(
                v in lit.value
                for arg in n.exc.args
                for lit in ast.walk(arg)
                if isinstance(lit, ast.Constant) and isinstance(lit.value, str)
                for v in literals
            ):
                continue
            i = n.lineno
            yield (
                (
                    (
                        os.fsencode(path),
                        src[0],
                        "text",
                        test.name,
                        call.lineno,
                        call.lineno,
                        src[1][call.lineno - 1],
                    ),
                    (os.fsencode(ip), data[0], "text", fn.name, i, i, data[1][i - 1]),
                ),
                None,
            )


def registered_callback_guards(sources, path, src, test, topic):
    """Cite a registered callable's required-key guard; runtime dispatch stays unverified."""
    if not topic & {"guard", "error", "requires", "missing", "reject", "rejected", "exception"}:
        return
    imports, stable, local = bindings(test, path)
    if src[3].get("pytest") != "pytest" or "pytest" in local:
        return
    for call, exc, message in asserted_messages(test, lines=src[1]):
        if not message or not tokens(message) & topic:
            continue
        registries = {k.value.id for k in call.keywords if isinstance(k.value, ast.Name) and k.value.id in stable}
        for stmt in test.body:
            entry = stmt.value if isinstance(stmt, ast.Expr) else None
            if not (isinstance(entry, ast.Call) and stmt.end_lineno < call.lineno
                    and len(entry.args) == 1 and not entry.keywords
                    and dotted(entry.args[0]) in registries):
                continue
            name = dotted(entry.func)
            if name not in src[3] or name in local:
                continue
            resolved = from_module(sources, src[3][name])
            if not resolved:
                continue
            ip, data, registration = resolved
            oid, lines = data[:2]
            module = ".".join(ip.with_suffix("").parts)
            requested = {n.id for n in ast.walk(call) if isinstance(n, ast.Name) and n.id not in local}
            keys = {src[3][name].removeprefix(module + ".") for name in requested & src[3].keys()
                    if src[3][name].startswith(module + ".")}
            for decorated in local_nodes(registration):
                if not (isinstance(decorated, ast.Call) and isinstance(decorated.func, ast.Call)
                        and len(decorated.args) == 1 and isinstance(decorated.args[0], ast.Name)
                        and not decorated.keywords and decorated.func.args
                        and dotted(decorated.func.args[0]) in keys & data[4]):
                    continue
                callback = dotted(decorated.args[0])
                fns = [fn for fn in data[2].body if isinstance(fn, ast.FunctionDef)
                       and fn.name == callback and fn.name in data[4] and not fn.decorator_list]
                if len(fns) != 1:
                    continue
                guard_functions = [fns[0]]
                callback_local = bindings(fns[0], ip)[2]
                called = {dotted(n.func) for n in local_nodes(fns[0]) if isinstance(n, ast.Call)}
                guard_functions.extend(fn for fn in data[2].body if isinstance(fn, ast.FunctionDef)
                                       and not fn.decorator_list and fn.name in called & data[4]
                                       and fn.name not in callback_local and fn is not fns[0])
                for guard in (node for fn in guard_functions for node in local_nodes(fn)):
                    if (isinstance(guard, ast.Raise) and isinstance(guard.exc, ast.Call)
                            and dotted(guard.exc.func) == exc and guard.exc.args
                            and message in ast.unparse(guard.exc.args[0])):
                        n = guard.lineno
                        yield ((os.fsencode(path), src[0], "text", test.name, call.lineno, call.lineno, src[1][call.lineno-1]),
                               (os.fsencode(ip), oid, "text", callback, n, n, lines[n-1]))
                for loop in local_nodes(fns[0]):
                    if not (isinstance(loop, ast.For) and isinstance(loop.target, ast.Name)
                            and isinstance(loop.iter, (ast.Tuple, ast.List))
                            and all(isinstance(n, ast.Constant) and isinstance(n.value, str) for n in loop.iter.elts)
                            and message in {n.value for n in loop.iter.elts}):
                        continue
                    key = loop.target.id
                    for condition in loop.body:
                        if not (isinstance(condition, ast.If) and isinstance(condition.test, ast.Compare)
                                and len(condition.test.ops) == 1 and isinstance(condition.test.ops[0], ast.NotIn)
                                and dotted(condition.test.left) == key and len(condition.body) == 1):
                            continue
                        guard = condition.body[0]
                        if not (isinstance(guard, ast.Raise) and isinstance(guard.exc, ast.Call)
                                and dotted(guard.exc.func) == exc
                                and any(isinstance(n, ast.FormattedValue) and dotted(n.value) == key
                                        for n in ast.walk(guard.exc))):
                            continue
                        n = guard.lineno
                        yield ((os.fsencode(path), src[0], "text", test.name, call.lineno, call.lineno, src[1][call.lineno-1]),
                               (os.fsencode(ip), oid, "text", callback, n, n, lines[n-1]))


def asserted_numeric_helper(sources, path, src, test, topic):
    """Follow an asserted numeric dictionary field through one named helper call."""
    from .pairing import implementation_anchor
    for check in test.body:
        if not (isinstance(check, ast.Assert) and isinstance(check.test, ast.Compare)
                and len(check.test.ops) == 1 and isinstance(check.test.ops[0], (ast.Gt, ast.GtE, ast.Lt, ast.LtE))
                and isinstance(check.test.comparators[0], ast.Constant)
                and type(check.test.comparators[0].value) in (int, float)):
            continue
        value = check.test.left
        if not (isinstance(value, ast.Subscript) and isinstance(value.slice, ast.Constant)
                and isinstance(value.slice.value, str) and tokens(value.slice.value) & topic):
            continue
        key = value.slice.value
        while isinstance(value, ast.Subscript):
            value = value.value
        if not isinstance(value, ast.Name):
            continue
        assignments = [n for n in test.body if isinstance(n, ast.Assign) and len(n.targets) == 1
                       and dotted(n.targets[0]) == value.id and n.end_lineno < check.lineno]
        if not assignments:
            continue
        assignment = assignments[-1]
        if any(isinstance(n, ast.Name) and n.id == value.id and isinstance(n.ctx, (ast.Store, ast.Del))
               and assignment.end_lineno < n.lineno < check.lineno for n in local_nodes(test)):
            continue
        call = assignment.value
        name = dotted(call.func) if isinstance(call, ast.Call) else ""
        if name not in src[3] or name in bindings(test, path)[2]:
            continue
        resolved = sources.resolve(src[3][name])
        if not resolved:
            continue
        ip, oid, lines, fn = resolved
        data = sources.load(ip)
        stable = bindings(fn, ip)[1]
        nodes = list(local_nodes(fn))
        writes = {n.targets[0].id: n for n in nodes if isinstance(n, ast.Assign) and len(n.targets) == 1
                  and isinstance(n.targets[0], ast.Name) and n.targets[0].id in stable}
        helpers = {}
        for dictionary in nodes:
            if not isinstance(dictionary, ast.Dict):
                continue
            for field, expression in zip(dictionary.keys, dictionary.values):
                if not isinstance(field, ast.Constant) or field.value != key:
                    continue
                if isinstance(expression, ast.Name) and expression.id in writes:
                    writer = writes[expression.id]
                    if writer.end_lineno >= dictionary.lineno:
                        continue
                    expression = writer.value
                if not isinstance(expression, ast.Call) or not isinstance(expression.func, ast.Name):
                    continue
                helper_name = expression.func.id
                if helper_name in bindings(fn, ip)[2] or helper_name not in data[4]:
                    continue
                definitions = [n for n in data[2].body if isinstance(n, ast.FunctionDef)
                               and n.name == helper_name and not n.decorator_list]
                if len(definitions) != 1:
                    continue
                target = (ip, oid, lines, definitions[0])
                scored = implementation_anchor(target, topic, tokens(key), (set(), set()))
                if scored:
                    helpers[helper_name] = scored[0]
        if len(helpers) == 1:
            yield ((os.fsencode(path), src[0], "text", test.name, check.lineno, check.lineno, src[1][check.lineno-1]),
                   next(iter(helpers.values())))


def removed_path_candidates(sources, path, src, test, topic):
    """Link an absent-path assertion to a preceding imported removal candidate."""
    if not topic & {"cleanup", "remove", "removed", "removal", "recursively", "delete", "deletion"}:
        return
    stable = bindings(test, path)[1]
    derived = {}
    for stmt in test.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            value = stmt.value
            if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Div) and isinstance(value.left, ast.Name):
                if stmt.targets[0].id in stable:
                    derived[stmt.targets[0].id] = (value.left.id, stmt.lineno)
        if not (isinstance(stmt, ast.Assert) and isinstance(stmt.test, ast.UnaryOp)
                and isinstance(stmt.test.op, ast.Not) and isinstance(stmt.test.operand, ast.Call)):
            continue
        check = stmt.test.operand
        if check.args or check.keywords or not isinstance(check.func, ast.Attribute) or check.func.attr != "exists":
            continue
        if not isinstance(check.func.value, ast.Name) or check.func.value.id not in derived:
            continue
        root, start = derived[check.func.value.id]
        candidates = []
        for prior in test.body:
            if not start < prior.lineno < stmt.lineno or not isinstance(prior, ast.Expr) or not isinstance(prior.value, ast.Call):
                continue
            call = prior.value
            name = dotted(call.func)
            if name not in src[3] or name in bindings(test, path)[2]:
                continue
            if not any(isinstance(a, ast.Name) and a.id == root for a in call.args):
                continue
            target = sources.resolve(src[3][name])
            if not target:
                continue
            ip, oid, lines, fn = target
            data = sources.load(ip)
            deletes = [n for n in local_nodes(fn) if isinstance(n, ast.Call)
                       and (data[3].get(dotted(n.func).split(".")[0], "") + ("." + dotted(n.func).split(".", 1)[1] if "." in dotted(n.func) else "")) in {"shutil.rmtree", "os.unlink", "os.remove"}]
            if len(deletes) == 1:
                n = deletes[0].lineno
                candidates.append((os.fsencode(ip), oid, "text", fn.name, n, n, lines[n-1]))
        if len(candidates) == 1:
            yield ((os.fsencode(path), src[0], "text", test.name, stmt.lineno, stmt.lineno, src[1][stmt.lineno-1]), candidates[0])
            return


def roundtrip_candidates(sources, path, src, test, topic):
    """Return candidate transforms of an argument asserted after an inverse operation."""
    from .block_candidates import called_definition
    local = bindings(test, path)[2]
    for check in test.body:
        if not (isinstance(check, ast.Assert) and isinstance(check.test, ast.Compare)
                and len(check.test.ops) == 1 and isinstance(check.test.ops[0], ast.Eq)
                and isinstance(check.test.left, ast.Call)
                and len(check.test.comparators) == 1 and isinstance(check.test.comparators[0], ast.Name)):
            continue
        inverse = dotted(check.test.left.func)
        prefix = inverse.split(".")[0]
        library = src[3].get(prefix)
        argument = check.test.comparators[0].id
        if not library or prefix in local or "." not in inverse:
            continue
        pairs = []
        for stmt in test.body:
            if stmt.lineno >= check.lineno or not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
                continue
            call = stmt.value
            positions = [i for i,a in enumerate(call.args) if isinstance(a, ast.Name) and a.id == argument]
            if len(positions) != 1:
                continue
            resolved = called_definition(sources, src, path, test, local, call)
            if not resolved:
                continue
            ip, data, fn = resolved
            params = fn.args.posonlyargs + fn.args.args
            offset = int(isinstance(call.func, ast.Attribute))
            index = positions[0] + offset
            if index >= len(params):
                continue
            param = params[index].arg
            matches = []
            for node in local_nodes(fn):
                if not isinstance(node, ast.Call):
                    continue
                name = dotted(node.func)
                owner = name.split(".")[0]
                if data[3].get(owner) != library or owner in bindings(fn, ip)[2]:
                    continue
                if any(isinstance(a, ast.Name) and a.id == param for a in node.args):
                    matches.append(node)
            if len(matches) == 1:
                n = matches[0].lineno
                pairs.append(((os.fsencode(path), src[0], "text", test.name, check.lineno, check.lineno, src[1][check.lineno-1]),
                              (os.fsencode(ip), data[0], "text", fn.name, n, n, data[1][n-1])))
        if len(pairs) == 1:
            yield pairs[0]


def endpoint_fields(sources, path, src, test, topic):
    """Connect a client response assertion with a literal route/response-field declaration."""
    if not topic & {"field", "boolean", "expose", "exposes", "exposed"}:
        return
    stable = bindings(test, path)[1]
    assigned = {n.targets[0].id: n.value for n in test.body if isinstance(n, ast.Assign)
                and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id in stable}
    for check in test.body:
        if not (isinstance(check, ast.Assert) and isinstance(check.test, ast.Compare)
                and len(check.test.ops) == 1 and isinstance(check.test.ops[0], (ast.Is, ast.Eq))
                and isinstance(check.test.comparators[0], ast.Constant)
                and type(check.test.comparators[0].value) is bool):
            continue
        for sub in ast.walk(check.test):
            if not (isinstance(sub, ast.Subscript) and isinstance(sub.slice, ast.Constant)
                    and isinstance(sub.slice.value, str) and isinstance(sub.value, ast.Call)
                    and not sub.value.args and not sub.value.keywords
                    and isinstance(sub.value.func, ast.Attribute) and sub.value.func.attr == "json"
                    and isinstance(sub.value.func.value, ast.Name)):
                continue
            request = assigned.get(sub.value.func.value.id)
            if not (isinstance(request, ast.Call) and isinstance(request.func, ast.Attribute)
                    and request.func.attr == "get" and isinstance(request.func.value, ast.Name)
                    and len(request.args) == 1 and isinstance(request.args[0], ast.Constant)
                    and isinstance(request.args[0].value, str)):
                continue
            client = assigned.get(request.func.value.id)
            if not (isinstance(client, ast.Call) and src[3].get(dotted(client.func)) == "fastapi.testclient.TestClient"
                    and len(client.args) == 1 and isinstance(client.args[0], ast.Attribute)
                    and client.args[0].attr == "app" and isinstance(client.args[0].value, ast.Name)):
                continue
            server = assigned.get(client.args[0].value.id)
            if not isinstance(server, ast.Call):
                continue
            target = src[3].get(dotted(server.func))
            found = imported_class(sources, target) if target else None
            if not found:
                continue
            ip, cls = found
            data = sources.load(ip)
            matches = []
            for method in cls.body:
                if not isinstance(method, ast.FunctionDef):
                    continue
                for fn in method.body:
                    if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    routes = [d for d in fn.decorator_list if isinstance(d, ast.Call)
                              and dotted(d.func) == "self.app.get" and len(d.args) == 1
                              and isinstance(d.args[0], ast.Constant) and d.args[0].value == request.args[0].value]
                    if len(routes) != 1:
                        continue
                    for ret in fn.body:
                        if not isinstance(ret, ast.Return) or not isinstance(ret.value, ast.Dict):
                            continue
                        for key in ret.value.keys:
                            if isinstance(key, ast.Constant) and key.value == sub.slice.value:
                                n = key.lineno
                                matches.append((os.fsencode(ip), data[0], "text", fn.name, n, n, data[1][n-1]))
            if len(matches) == 1:
                yield ((os.fsencode(path), src[0], "text", test.name, check.lineno, check.lineno, src[1][check.lineno-1]), matches[0])


def called_method_helpers(sources, path, src, test, topic):
    """Candidate one-hop helpers from an asserted result of a resolved class method."""
    from .block_candidates import called_definition
    from .pairing import implementation_anchor
    local = bindings(test, path)[2]
    for stmt in test.body:
        if not (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name)
                and isinstance(stmt.value, ast.Call) and isinstance(stmt.value.func, ast.Attribute)):
            continue
        result_name = stmt.targets[0].id
        if result_name not in bindings(test, path)[1]:
            continue
        checks = [n for n in test.body if isinstance(n, ast.Assert) and n.lineno > stmt.end_lineno
                  and any(isinstance(v, ast.Name) and v.id == result_name for v in ast.walk(n.test))]
        if not checks:
            continue
        target = called_definition(sources, src, path, test, local, stmt.value)
        if not target:
            continue
        ip, data, method = target
        classes = [n for n in data[2].body if isinstance(n, ast.ClassDef) and method in n.body
                   and not n.decorator_list and not n.bases and not n.keywords]
        if len(classes) != 1:
            continue
        cls = classes[0]
        methods = {fn.name: fn for fn in cls.body if isinstance(fn, ast.FunctionDef)
                   and not fn.decorator_list and fn.name in bindings(cls, ip)[1]}
        fields = {n.attr for check in checks for n in ast.walk(check.test)
                  if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                  and n.value.id == result_name and n.attr in topic}
        roots = [method]
        receiver = stmt.value.func.value
        if fields and isinstance(receiver, ast.Call) and "__init__" in methods:
            roots.append(methods["__init__"])
        pending = [(fn, 0) for fn in roots]
        names = set()
        while pending and len(names) < 8:
            current, depth = pending.pop(0)
            if depth >= (2 if fields else 1):
                continue
            for node in local_nodes(current):
                if not isinstance(node, ast.Call):
                    continue
                name = dotted(node.func)
                if name.startswith("self.") and name.count(".") == 1:
                    target_name = name.split(".")[1]
                    if target_name in methods and target_name not in names:
                        names.add(target_name)
                        pending.append((methods[target_name], depth+1))
        candidates = []
        for helper in cls.body:
            if not isinstance(helper, ast.FunctionDef) or helper.name not in names or helper.decorator_list:
                continue
            shared = tokens(" ".join(data[1][helper.lineno-1:helper.end_lineno])) & topic
            if len(shared) < 3:
                continue
            scored = implementation_anchor((ip,data[0],data[1],helper),topic,tokens(ast.unparse(checks[-1])),(set(),set()))
            if scored:
                fields_out = [(kw, ret) for ret in local_nodes(helper) if isinstance(ret, ast.Return)
                              and isinstance(ret.value, ast.Call) for kw in ret.value.keywords if kw.arg in fields]
                if len(fields_out) == 1:
                    line = fields_out[0][0].value.lineno
                    hit = (os.fsencode(ip),data[0],"text",helper.name,line,line,data[1][line-1])
                    candidates.append((len(shared)+4, scored[1], hit))
                else:
                    candidates.append((len(shared), scored[1], scored[0]))
        candidates.sort(key=lambda x:x[:2],reverse=True)
        if candidates and (len(candidates)==1 or candidates[0][:2]>candidates[1][:2]):
            check = checks[-1]
            yield ((os.fsencode(path),src[0],"text",test.name,check.lineno,check.lineno,src[1][check.lineno-1]),candidates[0][2])



def captured_command_options(sources, path, src, test, topic, query):
    """Candidate option declarations linked by a captured-command assertion."""
    from .block_candidates import called_definition
    local = bindings(test, path)[2]
    for check in test.body:
        if not (isinstance(check, ast.Assert) and isinstance(check.test, ast.Compare)
                and len(check.test.ops) == 1 and isinstance(check.test.ops[0], ast.Eq)
                and isinstance(check.test.left, ast.Name)):
            continue
        capture = check.test.left.id
        try:
            expected = ast.literal_eval(check.test.comparators[0])
        except (ValueError, TypeError, SyntaxError):
            continue
        if not (isinstance(expected, list) and len(expected) == 1 and isinstance(expected[0], list)
                and all(isinstance(x, str) for x in expected[0])):
            continue
        options = {x for x in expected[0] if x.startswith("--") and x[2:] in re.findall(r"[a-z][a-z0-9_-]*", query.lower())}
        if len(options) != 1:
            continue
        option = next(iter(options))
        patches = [n for n in local_nodes(test) if isinstance(n, ast.Call)
                   and dotted(n.func) == "monkeypatch.setattr" and len(n.args) == 3
                   and isinstance(n.args[1], ast.Constant) and n.args[1].value == "run"
                   and isinstance(n.args[2], ast.Lambda) and n.lineno < check.lineno
                   and any(isinstance(a, ast.Call) and dotted(a.func) == capture + ".append"
                           for a in ast.walk(n.args[2]))]
        if len(patches) != 1 or "monkeypatch" not in {a.arg for a in test.args.args}:
            continue
        for assertion in test.body:
            if not isinstance(assertion, ast.Assert) or not patches[0].lineno < assertion.lineno < check.lineno:
                continue
            for call in (n for n in ast.walk(assertion.test) if isinstance(n, ast.Call)):
                target = called_definition(sources, src, path, test, local, call)
                if not target or not isinstance(call.func, ast.Attribute):
                    continue
                if dotted(patches[0].args[0]) != dotted(call.func.value) + ".subprocess":
                    continue
                ip, data, fn = target
                if not any(isinstance(n, ast.Call) and dotted(n.func) == "subprocess.run"
                           for n in local_nodes(fn)) or data[3].get("subprocess") != "subprocess":
                    continue
                matches = [n for n in local_nodes(fn) if isinstance(n, ast.Tuple) and len(n.elts) == 2
                           and isinstance(n.elts[0], ast.Attribute) and isinstance(n.elts[1], ast.Constant)
                           and n.elts[1].value == option]
                if len(matches) == 1:
                    n = matches[0].lineno
                    yield ((os.fsencode(path),src[0],"text",test.name,check.lineno,check.lineno,src[1][check.lineno-1]),
                           (os.fsencode(ip),data[0],"text",fn.name,n,n,data[1][n-1]))


def imported_candidate(sources, target):
    resolved = sources.resolve(target)
    if not resolved:
        module, _, symbol = target.rpartition(".")
        parent, _, child = module.rpartition(".")
        pp = PurePosixPath(*parent.split(".")) / "__init__.py"
        package = sources.load(pp)
        if not package or not package[2].body:
            return None
        last = package[2].body[-1]
        if not (isinstance(last, ast.Assign) and len(last.targets) == 1
                and isinstance(last.targets[0], ast.Subscript)
                and dotted(last.targets[0].value) == "sys.modules"
                and dotted(last.targets[0].slice) == "__name__"
                and isinstance(last.value, ast.Name) and package[3].get("sys") == "sys"
                and last.value.id in package[3]):
            return None
        resolved = sources.resolve(package[3][last.value.id] + "." + child + "." + symbol)
    if not resolved:
        return None
    return resolved


def returned_mapping_field(sources, path, src, test, topic):
    """Candidate nested mapping values returned by a locally imported function."""
    imports, stable, local = bindings(test, path)
    for check in test.body:
        if not (isinstance(check, ast.Assert) and isinstance(check.test, ast.Compare)
                and len(check.test.ops) == 1 and isinstance(check.test.ops[0], ast.Eq)):
            continue
        expr = check.test.left
        keys = []
        while isinstance(expr, ast.Subscript) and isinstance(expr.slice, ast.Constant) and isinstance(expr.slice.value, str):
            keys.insert(0, expr.slice.value)
            expr = expr.value
        if not keys or not isinstance(expr, ast.Name) or expr.id not in stable or not tokens(keys[-1]) & topic:
            continue
        assignments = [n for n in test.body if isinstance(n, ast.Assign) and len(n.targets) == 1
                       and dotted(n.targets[0]) == expr.id and n.end_lineno < check.lineno and isinstance(n.value, ast.Call)]
        if len(assignments) != 1:
            continue
        call = assignments[0].value
        if not isinstance(call.func, ast.Name) or call.func.id not in imports:
            continue
        target = imports[call.func.id]
        resolved = imported_candidate(sources, target)
        if not resolved:
            continue
        ip, oid, lines, fn = resolved
        returns = [n for n in local_nodes(fn) if isinstance(n, ast.Return)]
        if len(returns) != 1 or returns[0] is not fn.body[-1]:
            continue
        value = returns[0].value
        fn_stable = bindings(fn, ip)[1]
        for key in keys:
            if isinstance(value, ast.Name) and value.id in fn_stable:
                bound = [n.value for n in fn.body if isinstance(n, ast.Assign) and len(n.targets) == 1
                         and dotted(n.targets[0]) == value.id and n.lineno < returns[0].lineno]
                value = bound[0] if len(bound) == 1 else None
            if not isinstance(value, ast.Dict):
                value = None
                break
            matches = [v for k,v in zip(value.keys,value.values) if isinstance(k,ast.Constant) and k.value == key]
            value = matches[0] if len(matches) == 1 else None
        if value is not None:
            n = value.lineno
            yield ((os.fsencode(path),src[0],"text",test.name,check.lineno,check.lineno,src[1][check.lineno-1]),
                   (os.fsencode(ip),oid,"text",fn.name,n,n,lines[n-1]))


def configured_branch_candidates(sources, rows, topic):
    matches = {}
    for row in rows[:6]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if not path.name.startswith("test_") or path.suffix != ".py":
            continue
        src = sources.load(path)
        if not src:
            continue
        for test in test_functions(src[2]):
            if not test.lineno <= row[4] <= test.end_lineno:
                continue
            imports, stable, _ = bindings(test, path)
            assignments = {n.targets[0].id:n.value for n in test.body if isinstance(n, ast.Assign)
                           and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)
                           and n.targets[0].id in stable and isinstance(n.value,ast.Call)}
            for check in test.body:
                if not (isinstance(check,ast.Assert) and isinstance(check.test,ast.UnaryOp)
                        and isinstance(check.test.op,ast.Not)):
                    continue
                used = {n.id for n in ast.walk(check.test) if isinstance(n,ast.Name)}
                for result in used & assignments.keys():
                    call = assignments[result]
                    if dotted(call.func) not in imports:
                        continue
                    config_names = {n.id for n in call.args if isinstance(n,ast.Name)} & assignments.keys()
                    fields = {kw.arg for name in config_names for kw in assignments[name].keywords
                              if kw.arg and isinstance(kw.value,ast.Constant) and kw.value.value is True
                              and tokens(kw.arg) & topic}
                    if not fields:
                        continue
                    target = imported_candidate(sources, imports[dotted(call.func)])
                    if not target:
                        continue
                    ip, oid, lines, fn = target
                    data = sources.load(ip)
                    local_names = bindings(fn,ip)[2]
                    helpers = {dotted(n.func) for n in local_nodes(fn) if isinstance(n,ast.Call)} & data[3].keys() - local_names
                    for name in helpers:
                        resolved = sources.resolve(data[3][name])
                        if not resolved:
                            continue
                        hp, ho, hl, hf = resolved
                        for branch in local_nodes(hf):
                            if not (isinstance(branch,ast.If) and isinstance(branch.test,ast.Attribute)
                                    and branch.test.attr in fields and len(branch.body)==1
                                    and isinstance(branch.body[0],ast.Assign)):
                                continue
                            statement = branch.body[0]
                            pair=((os.fsencode(path),src[0],"text",test.name,check.lineno,check.lineno,src[1][check.lineno-1]),
                                  (os.fsencode(hp),ho,"text",hf.name,statement.lineno,statement.lineno,hl[statement.lineno-1]))
                            matches[pair] = pair
    return next(iter(matches.values())) if len(matches)==1 else None


def declared_script_candidate(sources, rows, topic):
    candidates = {}
    for row in rows[:3]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if not path.name.startswith("test_"):
            continue
        src = sources.load(path)
        if not src:
            continue
        declarations = {}
        for stmt in src[2].body:
            if not (isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name)
                    and stmt.targets[0].id in src[4] and isinstance(stmt.value,ast.BinOp)
                    and isinstance(stmt.value.op,ast.Div) and isinstance(stmt.value.right,ast.Constant)
                    and isinstance(stmt.value.right.value,str)):
                continue
            target = PurePosixPath(stmt.value.right.value)
            if target.is_absolute() or ".." in target.parts or target.suffix not in {".sh", ".bash"}:
                continue
            declarations[stmt.targets[0].id] = target
        for test in test_functions(src[2]):
            if not test.lineno <= row[4] <= test.end_lineno:
                continue
            local = bindings(test,path)[2]
            references = {dotted(n.value) for n in ast.walk(test) if isinstance(n,ast.FormattedValue)}
            for name in references & declarations.keys() - local:
                target = declarations[name]
                spans = sources.db.execute("""SELECT v.oid,s.start,s.end,s.body FROM variants v
                    JOIN members m ON m.variant=v.id JOIN spans s ON s.key=v.key JOIN blobs b ON b.key=v.key
                    WHERE m.snapshot=? AND substr(v.path,1,length(?))=? AND v.path=?
                    AND s.kind='text' AND b.state='ok' ORDER BY s.start""",(*sources.params,os.fsencode(target))).fetchall()
                checks = [n for n in test.body if isinstance(n,ast.Assert)]
                if not spans or not checks:
                    continue
                check = max(checks,key=lambda n:len(tokens(ast.unparse(n.test)) & topic))
                scored=[]
                for oid,start,end,body in spans:
                    words=tokens(body)
                    overlap={q for q in topic if len(q)>=3 and any(w==q or len(q)>=5 and w.startswith(q) for w in words)}
                    preserve = any(w.startswith("preserv") for w in topic)
                    boost = 3 if preserve and "continue" in words and "if" in body and any(w.startswith("alias") for w in words) else 0
                    scored.append((len(overlap)+boost,oid,start,end,body))
                scored.sort(key=lambda x:x[0],reverse=True)
                if not scored[0][0] or len(scored)>1 and scored[0][0]==scored[1][0]:
                    continue
                _,oid,start,end,body=scored[0]
                pair=((os.fsencode(path),src[0],"text",test.name,check.lineno,check.lineno,src[1][check.lineno-1]),
                      (os.fsencode(target),oid,"text","",start,end,body))
                candidates[pair]=pair
    return next(iter(candidates.values())) if len(candidates)==1 else None

def observation_candidates(sources, rows, topic, lookup, query=""):
    found = {}
    # Search test scopes in the leading file. Admit a candidate only when the
    # assertion supplies a reproducible connection to a specific source value.
    for p in list(dict.fromkeys(PurePosixPath(os.fsdecode(r[0])) for r in rows[:3])):
        if not p.name.startswith("test_") or p.suffix != ".py":
            continue
        src = sources.load(p)
        if not src:
            continue
        for test in test_functions(src[2]):
            if not isinstance(test, ast.FunctionDef) or not test.name.startswith(
                "test_"
            ):
                continue
            shared = topic & tokens(str(p) + " " + test.name)
            if shared and query:
                for pair in captured_command_options(sources, p, src, test, topic, query):
                    found[pair] = (len(shared), None)
            if len(shared) < 2:
                continue
            for pair in returned_mapping_field(sources, p, src, test, topic):
                found[pair] = (len(shared), None)
            for pair in called_method_helpers(sources, p, src, test, topic):
                found[pair] = (len(shared), None)
            for pair in endpoint_fields(sources, p, src, test, topic):
                found[pair] = (len(shared), None)
            for pair in roundtrip_candidates(sources, p, src, test, topic):
                found[pair] = (len(shared), None)
            for pair in removed_path_candidates(sources, p, src, test, topic):
                found[pair] = (len(shared), None)
            for pair in asserted_numeric_helper(sources, p, src, test, topic):
                found[pair] = (len(shared), None)
            for pair in registered_callback_guards(sources, p, src, test, topic):
                found[pair] = (len(shared), None)
            for pair in selected_inputs(sources, p, src, test, topic):
                found[pair] = (len(shared), None)
            for pair in compared_returns(sources, p, src, test, topic):
                found[pair] = (len(shared), None)
            for pair, proof in exception_observations(
                sources, p, src, test, topic, lookup
            ):
                found[tuple(pair)] = (len(shared), proof)
    order = sorted(found, key=lambda p: found[p][0], reverse=True)
    if order and (len(order) == 1 or found[order[0]][0] > found[order[1]][0]):
        return order[0], found[order[0]][1]
    return None, None


def literal_result_candidates(sources, rows, topic):
    """Match an asserted string to a return in its imported function or regex callback."""
    found = {}
    seen = set()
    for row in rows[:6]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if path.suffix != ".py" or not path.name.startswith("test_"):
            continue
        src = sources.load(path)
        if not src:
            continue
        for test in test_functions(src[2]):
            if not isinstance(test, ast.FunctionDef) or not test.name.startswith(
                "test_"
            ):
                continue
            key = (path, test.lineno)
            if key in seen or not test.lineno <= row[4] <= test.end_lineno:
                continue
            seen.add(key)
            shared = tokens(test.name + " " + str(path)) & topic
            if len(shared) < 2:
                continue
            local = bindings(test, path)[2]
            for stmt in test.body:
                if not (
                    isinstance(stmt, ast.Assert)
                    and isinstance(stmt.test, ast.Compare)
                    and len(stmt.test.ops) == 1
                    and isinstance(stmt.test.ops[0], ast.Eq)
                ):
                    continue
                call, expected = stmt.test.left, stmt.test.comparators[0]
                if not (
                    isinstance(call, ast.Call)
                    and isinstance(expected, ast.Constant)
                    and isinstance(expected.value, str)
                    and len(expected.value) >= 4
                ):
                    continue
                name = dotted(call.func)
                if name not in src[3] or name in local:
                    continue
                target = from_module(sources, src[3][name])
                if not target:
                    continue
                ip, data, fn = target
                nodes = list(local_nodes(fn))
                stable = bindings(fn, ip)[1]
                callbacks = set()
                for node in nodes:
                    if not isinstance(node, ast.Call):
                        continue
                    name = dotted(node.func)
                    if name in stable:
                        callbacks.add(name)
                    head, _, attr = name.partition(".")
                    if (
                        data[3].get(head) == "re"
                        and attr == "sub"
                        and head not in bindings(fn, ip)[2]
                        and len(node.args) >= 2
                    ):
                        callbacks.add(dotted(node.args[1]))
                for helper in fn.body:
                    if (
                        isinstance(helper, ast.FunctionDef)
                        and helper.name in callbacks & stable
                        and not helper.decorator_list
                    ):
                        nodes.extend(local_nodes(helper))
                for node in nodes:
                    if not (
                        isinstance(node, ast.Return)
                        and isinstance(node.value, ast.Constant)
                        and isinstance(node.value.value, str)
                        and len(node.value.value) >= 4
                        and node.value.value in expected.value
                    ):
                        continue
                    pair = (
                        (
                            row[0],
                            src[0],
                            "text",
                            test.name,
                            stmt.lineno,
                            stmt.end_lineno,
                            src[1][stmt.lineno - 1],
                        ),
                        (
                            os.fsencode(ip),
                            data[0],
                            "text",
                            fn.name,
                            node.lineno,
                            node.lineno,
                            data[1][node.lineno - 1],
                        ),
                    )
                    found[pair] = len(shared)
    order = sorted(found, key=found.get, reverse=True)
    if order and (len(order) == 1 or found[order[0]] > found[order[1]]):
        return list(order[0])


def selected_inputs(sources, path, src, test, topic):
    """Locate the input-key read named by a test's asserted source metadata."""
    stable = bindings(test, path)[1]
    assigned = {
        stmt.targets[0].id: stmt.value
        for stmt in test.body
        if isinstance(stmt, ast.Assign)
        and len(stmt.targets) == 1
        and isinstance(stmt.targets[0], ast.Name)
        and stmt.targets[0].id in stable
        and isinstance(stmt.value, ast.Call)
    }
    for check in test.body:
        if not (
            isinstance(check, ast.Assert)
            and isinstance(check.test, ast.Compare)
            and len(check.test.ops) == 1
            and isinstance(check.test.ops[0], ast.Eq)
        ):
            continue
        value, expected = check.test.left, check.test.comparators[0]
        if not (
            isinstance(value, ast.Subscript)
            and isinstance(expected, ast.Constant)
            and isinstance(expected.value, str)
            and len(tokens(expected.value) & topic) >= 2
        ):
            continue
        while isinstance(value, ast.Subscript):
            value = value.value
        if not isinstance(value, ast.Name) or value.id not in assigned:
            continue
        call = assigned[value.id]
        name = dotted(call.func)
        if (
            call.end_lineno >= check.lineno
            or name not in src[3]
            or name in bindings(test, path)[2]
        ):
            continue
        target = from_module(sources, src[3][name])
        if not target:
            continue
        ip, data, fn = target
        inputs = {arg.arg for arg in fn.args.args} & bindings(fn, ip)[1]
        reads = [
            node
            for node in local_nodes(fn)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and dotted(node.func.value) in inputs
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == expected.value
        ]
        if len(reads) != 1:
            continue
        line = reads[0].lineno
        yield (
            (
                os.fsencode(path),
                src[0],
                "text",
                test.name,
                check.lineno,
                check.end_lineno,
                src[1][check.lineno - 1],
            ),
            (os.fsencode(ip), data[0], "text", fn.name, line, line, data[1][line - 1]),
        )


def returned_constructor_candidate(sources, rows, topic):
    if len(rows) < 2:
        return None
    test_rows = [r for r in rows[:2] if PurePosixPath(os.fsdecode(r[0])).name.startswith("test_")]
    source_rows = [r for r in rows[:2] if r not in test_rows]
    if len(test_rows) != 1 or len(source_rows) != 1:
        return None
    tr, sr = test_rows[0], source_rows[0]
    tp, ip = PurePosixPath(os.fsdecode(tr[0])), PurePosixPath(os.fsdecode(sr[0]))
    test_src, src = sources.load(tp), sources.load(ip)
    if not test_src or not src or not any(target.split(".")[0] == ip.parts[0] for target in test_src[3].values()):
        return None
    tests = [n for n in test_functions(test_src[2]) if n.lineno <= tr[4] <= n.end_lineno]
    funcs = [n for n in ast.walk(src[2]) if isinstance(n, ast.FunctionDef) and n.lineno <= sr[4] <= n.end_lineno]
    if len(tests) != 1 or not funcs:
        return None
    test, fn = tests[0], min(funcs, key=lambda n:n.end_lineno-n.lineno)
    returns = [n for n in local_nodes(fn) if isinstance(n, ast.Return)]
    if len(returns) != 1 or returns[0] is not fn.body[-1] or fn.decorator_list:
        return None
    stable = bindings(fn,ip)[1]
    def resolve(value):
        seen = set()
        while isinstance(value, ast.Name) and value.id in stable and value.id not in seen:
            seen.add(value.id)
            assigned = [n.value for n in fn.body if isinstance(n, ast.Assign) and len(n.targets)==1
                        and dotted(n.targets[0])==value.id and n.end_lineno < returns[0].lineno]
            if len(assigned)!=1:
                return None
            value=assigned[0]
        return value
    pairs = set()
    for check in test.body:
        if not (isinstance(check,ast.Assert) and isinstance(check.test,ast.Compare) and len(check.test.ops)==1
                and isinstance(check.test.ops[0],ast.Eq)):
            continue
        expr=check.test.left;fields=[]
        while isinstance(expr,ast.Attribute):
            fields.insert(0,expr.attr);expr=expr.value
        if not fields or not isinstance(expr,ast.Name) or not tokens(fields[-1]) & topic:
            continue
        value=returns[0].value
        for field in fields:
            value=resolve(value)
            if not isinstance(value,ast.Call) or any(kw.arg is None for kw in value.keywords):
                value=None;break
            matching=[kw.value for kw in value.keywords if kw.arg==field]
            value=matching[0] if len(matching)==1 else None
        value=resolve(value)
        if not isinstance(value,ast.IfExp):
            continue
        expected=ast.dump(check.test.comparators[0],include_attributes=False)
        if expected not in {ast.dump(value.body,include_attributes=False),ast.dump(value.orelse,include_attributes=False)}:
            continue
        line=value.test.lineno
        pairs.add(((tr[0],test_src[0],"text",test.name,check.lineno,check.lineno,test_src[1][check.lineno-1]),
                   (sr[0],src[0],"text",fn.name,line,line,src[1][line-1])))
    return next(iter(pairs)) if len(pairs)==1 else None


def declared_mapping_candidate(sources, rows, topic):
    pairs = set()
    for row in rows[:3]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if not path.name.startswith("test_"):
            continue
        src = sources.load(path)
        if not src:
            continue
        roots = {}
        for stmt in src[2].body:
            if not (isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name)
                    and stmt.targets[0].id in src[4] and isinstance(stmt.value,ast.Call)
                    and src[3].get(dotted(stmt.value.func))=="pathlib.Path" and len(stmt.value.args)==1
                    and not stmt.value.keywords and isinstance(stmt.value.args[0],ast.Constant)
                    and isinstance(stmt.value.args[0].value,str)):
                continue
            roots[stmt.targets[0].id]=PurePosixPath(stmt.value.args[0].value)
        for test in test_functions(src[2]):
            if not test.lineno <= row[4] <= test.end_lineno:
                continue
            stable, local = bindings(test,path)[1:]
            loaded = {}
            for stmt in test.body:
                if not (isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name)
                        and stmt.targets[0].id in stable and isinstance(stmt.value,ast.Call) and len(stmt.value.args)==1):
                    continue
                name=dotted(stmt.value.func); head,_,tail=name.partition(".")
                loader=src[3].get(head,"") + ("."+tail if tail else "")
                read=stmt.value.args[0]
                if head in local or loader not in {"yaml.safe_load","json.loads"} or not isinstance(read,ast.Call):
                    continue
                if not isinstance(read.func,ast.Attribute) or read.func.attr!="read_text":
                    continue
                expr=read.func.value
                if not (isinstance(expr,ast.BinOp) and isinstance(expr.op,ast.Div) and isinstance(expr.left,ast.Name)
                        and expr.left.id in roots and expr.left.id not in local and isinstance(expr.right,ast.Constant)
                        and isinstance(expr.right.value,str)):
                    continue
                target=roots[expr.left.id]/expr.right.value
                if target.is_absolute() or ".." in target.parts or target.suffix not in {".yml",".yaml"}:
                    continue
                loaded[stmt.targets[0].id]=target
            assignments = {stmt.targets[0].id: stmt.value for stmt in test.body
                           if isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name)
                           and stmt.targets[0].id in stable}
            def loaded_dependencies(expr, seen=frozenset()):
                names = {node.id for node in ast.walk(expr) if isinstance(node,ast.Name)}
                found = names & loaded.keys()
                if len(seen) >= 8:
                    return found
                for name in names - seen - loaded.keys():
                    if name in assignments:
                        found |= loaded_dependencies(assignments[name],seen | {name})
                return found
            for check in test.body:
                if not isinstance(check,ast.Assert):
                    continue
                calls=[node for node in ast.walk(check.test) if isinstance(node,ast.Call)
                       and isinstance(node.func,ast.Attribute) and node.func.attr=="startswith"
                       and len(node.args)==1 and isinstance(node.args[0],ast.Constant)
                       and isinstance(node.args[0].value,str) and node.args[0].value]
                deps=loaded_dependencies(check.test)
                if len(calls)!=1 or len(deps)!=1:
                    continue
                target=loaded[next(iter(deps))];literal=calls[0].args[0].value
                spans=sources.db.execute("""SELECT v.oid,s.start,s.body FROM variants v JOIN members m ON m.variant=v.id
                    JOIN spans s ON s.key=v.key JOIN blobs b ON b.key=v.key
                    WHERE m.snapshot=? AND substr(v.path,1,length(?))=? AND v.path=? AND s.kind='text' AND b.state='ok'""",
                    (*sources.params,os.fsencode(target))).fetchall()
                hits={}
                for oid,start,body in spans:
                    for offset,line in enumerate(body.splitlines()):
                        if literal in line:
                            hits[(oid,start+offset,line)]=len((tokens(line)-tokens(literal)) & topic)
                ordered=sorted(hits,key=hits.get,reverse=True)
                if not ordered or hits[ordered[0]]==0 or len(ordered)>1 and hits[ordered[0]]==hits[ordered[1]]:
                    continue
                oid,line,text=ordered[0]
                pairs.add(((row[0],src[0],"text",test.name,check.lineno,check.lineno,src[1][check.lineno-1]),
                           (os.fsencode(target),oid,"text","",line,line,text)))
            for check in test.body:
                if not (isinstance(check,ast.Assert) and isinstance(check.test,ast.Compare) and len(check.test.ops)==1
                        and isinstance(check.test.ops[0],ast.Eq) and isinstance(check.test.comparators[0],ast.Constant)
                        and isinstance(check.test.comparators[0].value,str)):
                    continue
                expr=check.test.left;keys=[]
                while isinstance(expr,ast.Subscript) and isinstance(expr.slice,ast.Constant) and isinstance(expr.slice.value,str):
                    keys.insert(0,expr.slice.value);expr=expr.value
                if not keys or not isinstance(expr,ast.Name) or expr.id not in loaded or not tokens(keys[-1]) & topic:
                    continue
                target=loaded[expr.id];expected=check.test.comparators[0].value
                spans=sources.db.execute("""SELECT v.oid,s.start,s.body FROM variants v JOIN members m ON m.variant=v.id
                    JOIN spans s ON s.key=v.key JOIN blobs b ON b.key=v.key
                    WHERE m.snapshot=? AND substr(v.path,1,length(?))=? AND v.path=? AND s.kind='text' AND b.state='ok'""",
                    (*sources.params,os.fsencode(target))).fetchall()
                hits=set()
                for oid,start,body in spans:
                    for offset,line in enumerate(body.splitlines()):
                        key,sep,value=line.strip().partition(":")
                        if sep and key==keys[-1] and value.strip().strip(chr(34)+chr(39))==expected:
                            hits.add((oid,start+offset,line))
                if len(hits)==1:
                    oid,line,text=next(iter(hits))
                    pairs.add(((row[0],src[0],"text",test.name,check.lineno,check.lineno,src[1][check.lineno-1]),
                               (os.fsencode(target),oid,"text","",line,line,text)))
    return next(iter(pairs)) if len(pairs)==1 else None
