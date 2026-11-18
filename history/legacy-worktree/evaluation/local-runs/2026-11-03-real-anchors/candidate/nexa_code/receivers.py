"""Find diagnostic evidence for a method called on a factory result in a test."""

import ast
import os
import re
from collections import deque
from pathlib import PurePosixPath

from .assertions import diagnostic_path
from .guards import asserted_messages
from .pairing import test_functions, module_redirect
from .pairing import bindings, dotted, implementation_anchor, local_nodes, tokens


# A nearby negative test should only displace a normal-path result for a failure question.
FAILURE_QUERY = re.compile(
    r"\b(?:reject\w*|refus\w*|fail\w*|invalid\w*|mismatch\w*|error\w*|"
    r"rais(?:e|es|ed|ing)|exception\w*|unsafe|forbid\w*|prevent\w*|stop(?:s|ped)?|"
    r"guard\w*|violat\w*|den(?:y|ies|ied)|objects? to)\b", re.IGNORECASE
)


def term_overlap(source, query):
    words = tokens(source)
    forms = set(words)
    for word in words:
        if word.endswith("y"):
            forms.add(word[:-1] + "ie")  # tokens("retries") removes the final s.
        elif len(word) == 4 and word.endswith("s"):
            forms.add(word[:-1])  # Pair short plurals such as rows with row.
    return forms & query


def shortlisted_tests(sources, rows, limit=12):
    paths = dict.fromkeys(PurePosixPath(os.fsdecode(row[0])) for row in rows[:limit])
    for path in paths:
        if not path.name.startswith("test_") or path.suffix != ".py":
            continue
        source = sources.load(path)
        if source:
            for test in test_functions(source[2]):
                if isinstance(test, ast.FunctionDef) and test.name.startswith("test_"):
                    yield path, source, test


def unique_best(matches):
    best = sorted(matches, key=lambda item: -item[0])
    if best and (len(best) == 1 or best[0][0] > best[1][0]):
        return best[0][1:]
    return None


def assigned_value(fn, name, before, path):
    if name not in bindings(fn, path)[1]:
        return None
    for stmt in fn.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and stmt.end_lineno < before:
            if dotted(stmt.targets[0]) == name:
                return stmt.value
    return None


def imported_class(sources, target, *, follow_export=True, seen=()):
    if target in seen or len(seen) >= 5:
        return None
    module, _, name = target.rpartition(".")
    stem = PurePosixPath(*module.split("."))
    if not module:
        return None
    paths = [p for p in (stem.with_suffix(".py"), stem / "__init__.py") if sources.load(p)]
    if len(paths) != 1:
        return None
    path = paths[0]
    _, _, tree, _, stable, _ = sources.load(path)
    if route := module_redirect(tree, path):
        return imported_class(sources, route[0] + "." + name, seen=(*seen, target))
    if name in stable:
        for cls in tree.body:
            if isinstance(cls, ast.ClassDef) and cls.name == name:
                return path, cls
    if follow_export and path.name == "__init__.py":
        exported = sources.load(path)[3].get(name) or lazy_target(tree, path, name)
        if exported:
            return imported_class(sources, exported, seen=(*seen, target))
    return None



def static_export_table(tree, path):
    """Recognize a literal export table consumed only by its declared loader."""
    imports, stable, names = bindings(tree, path)
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "__getattr__"]
    if len(fns) != 1 or "__getattr__" not in stable:
        return None
    fn = fns[0]
    local = bindings(fn, path)[2]
    if fn.decorator_list or len(fn.args.args) != 1 or {"getattr", "globals"} & (names | local):
        return None
    param = fn.args.args[0].arg
    body = fn.body[int(ast.get_docstring(fn) is not None):]
    if len(body) not in (3, 4) or not isinstance(body[0], ast.Try):
        return None
    block = body[0]
    if block.orelse or block.finalbody or len(block.body) != 1 or len(block.handlers) != 1:
        return None
    handler = block.handlers[0]
    if dotted(handler.type) != "KeyError" or len(handler.body) != 1 or not isinstance(handler.body[0], ast.Raise):
        return None
    assign = block.body[0]
    if not (isinstance(assign, ast.Assign) and len(assign.targets) == 1
            and isinstance(assign.targets[0], ast.Tuple) and len(assign.targets[0].elts) == 2
            and isinstance(assign.value, ast.Subscript) and dotted(assign.value.slice) == param):
        return None
    module, attr = map(dotted, assign.targets[0].elts)
    table = dotted(assign.value.value)
    if not all(x.isidentifier() for x in (module, attr, table)) or table not in stable or table in local:
        return None
    maps = [n.value for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))
            and any(dotted(t) == table for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))]
    if len(maps) != 1 or not isinstance(maps[0], ast.Dict):
        return None
    try:
        values = ast.literal_eval(maps[0])
    except (ValueError, TypeError, SyntaxError):
        return None
    if len(values) != len(maps[0].keys):
        return None
    if not all(isinstance(key, str) and isinstance(value, tuple) and len(value) == 2
               and all(isinstance(x, str) for x in value)
               and all(part.isidentifier() for part in value[0].split('.')) and value[1].isidentifier()
               for key, value in values.items()):
        return None
    load = body[1]
    if not (isinstance(load, ast.Assign) and len(load.targets) == 1 and isinstance(load.targets[0], ast.Name)):
        return None
    result = dotted(load.targets[0])
    call = load.value
    if not (isinstance(call, ast.Call) and dotted(call.func) == "getattr" and len(call.args) == 2 and not call.keywords
            and dotted(call.args[1]) == attr and isinstance(call.args[0], ast.Call)):
        return None
    loader = call.args[0]
    if (imports.get(dotted(loader.func)) != "importlib.import_module" or dotted(loader.func) in local
            or len(loader.args) != 1 or loader.keywords or dotted(loader.args[0]) != module):
        return None
    if not isinstance(body[-1], ast.Return) or dotted(body[-1].value) != result:
        return None
    if len(body) == 4 and ast.unparse(body[2]) != f"globals()[{param}] = {result}":
        return None
    if not {module,attr,result,param} <= bindings(fn,path)[1]:
        return None
    allowed = {id(assign.value.value)}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
                and dotted(node.value.func) == "sorted" and "sorted" not in names
                and len(node.value.args) == 1 and dotted(node.value.args[0]) == table and not node.value.keywords):
            allowed.add(id(node.value.args[0]))
    if any(isinstance(n,ast.Name) and n.id == table and isinstance(n.ctx,ast.Load) and id(n) not in allowed
           for n in ast.walk(tree)):
        return None
    return values


def table_export_target(tree, path, symbol):
    table = static_export_table(tree, path)
    return ".".join(table[symbol]) if table is not None and symbol in table else None


def module_attribute_safe(tree, path, name, module, *, literal_collections=False):
    """Recognize an absent package attribute or an explicit same-module export."""
    imports, stable, names = bindings(tree, path)
    if name in names:
        return imports.get(name) == module
    if "__getattr__" not in names:
        return True
    table = static_export_table(tree, path)
    if table is not None:
        return name not in table
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "__getattr__"]
    if len(fns) != 1 or "__getattr__" not in stable:
        return False
    fn = fns[0]
    local_imports, local_stable, local_names = bindings(fn, path)
    if fn.decorator_list or len(fn.args.args) != 1 or fn.args.vararg or fn.args.kwarg:
        return False
    param = fn.args.args[0].arg
    if param not in local_stable or "AttributeError" in names | local_names:
        return False

    def condition(node):
        if not (isinstance(node, ast.Compare) and dotted(node.left) == param and len(node.ops) == 1):
            return None
        literal = node.comparators[0]
        if isinstance(literal, ast.Name):
            if not literal_collections:
                return None
            if literal.id in local_names or literal.id not in stable:
                return None
            declarations = [stmt for stmt in tree.body if isinstance(stmt, ast.Assign)
                            and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name)
                            and stmt.targets[0].id == literal.id]
            if len(declarations) != 1:
                return None
            declaration = declarations[0]
            allowed = {id(declaration.targets[0])}
            for comparison in ast.walk(fn):
                if (isinstance(comparison, ast.Compare) and dotted(comparison.left) == param
                        and len(comparison.ops) == 1 and isinstance(comparison.ops[0], ast.In)
                        and len(comparison.comparators) == 1):
                    allowed.add(id(comparison.comparators[0]))
            if any(isinstance(ref, ast.Name) and ref.id == literal.id and id(ref) not in allowed
                   for ref in ast.walk(tree)):
                return None
            literal = declaration.value
        try:
            value = ast.literal_eval(literal)
        except (ValueError, TypeError, SyntaxError):
            return None
        if isinstance(node.ops[0], ast.Eq) and isinstance(value, str):
            return name == value
        if isinstance(node.ops[0], ast.In) and isinstance(value, (tuple, list, set)) and all(isinstance(v, str) for v in value):
            return name in value
        return None

    pending = list(fn.body[int(ast.get_docstring(fn) is not None):])
    while pending:
        stmt = pending.pop(0)
        if isinstance(stmt, ast.If):
            chosen = condition(stmt.test)
            if chosen is None:
                return False
            pending = list(stmt.body if chosen else stmt.orelse) + pending
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
            continue
        elif isinstance(stmt, ast.Raise):
            return isinstance(stmt.exc, ast.Call) and dotted(stmt.exc.func) == "AttributeError"
        elif isinstance(stmt, ast.Return):
            value = stmt.value
            if isinstance(value, ast.IfExp):
                chosen = condition(value.test)
                if chosen is None:
                    return False
                value = value.body if chosen else value.orelse
            return local_imports.get(dotted(value), imports.get(dotted(value))) == module
        else:
            return False
    return False


def lazy_target(tree, path, symbol):
    """Recognize an explicit lazy public class only when type and runtime targets agree."""
    imports, stable, _ = bindings(tree, path)
    mapped = table_export_target(tree, path, symbol)
    if mapped:
        return mapped
    if symbol not in stable or "__getattr__" not in stable:
        return None
    declared = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.If) and imports.get(dotted(stmt.test)) == "typing.TYPE_CHECKING":
            declared.update(target for name, target in bindings(stmt, path)[0].items() if name == symbol)
    fn = next((s for s in tree.body if isinstance(s, ast.FunctionDef) and s.name == "__getattr__"), None)
    if not fn or fn.decorator_list or len(fn.args.args) != 1 or len(declared) != 1:
        return None
    param = fn.args.args[0].arg
    if param not in bindings(fn, path)[1]:
        return None
    pending = list(reversed(fn.body[1:] if ast.get_docstring(fn) is not None else fn.body))
    while pending:
        branch = pending.pop()
        if not isinstance(branch, ast.If):
            return None
        cond = branch.test
        if not (isinstance(cond, ast.Compare) and dotted(cond.left) == param and len(cond.ops) == 1):
            return None
        pending.extend(reversed(branch.orelse))
        rhs = cond.comparators[0]
        if isinstance(cond.ops[0], ast.In) and isinstance(rhs, ast.Tuple):
            if all(isinstance(x, ast.Constant) and isinstance(x.value, str) and x.value != symbol for x in rhs.elts):
                continue
        if not (isinstance(cond.ops[0], ast.Eq) and isinstance(rhs, ast.Constant)):
            return None
        if rhs.value != symbol:
            continue
        last = branch.body[-1]
        if not isinstance(last, ast.Return):
            return None
        value = last.value
        if isinstance(value, ast.Name):
            body = branch.body[:-1]
            if len(body) not in (1, 2) or not isinstance(body[0], ast.Assign) or len(body[0].targets) != 1:
                return None
            if dotted(body[0].targets[0]) != value.id or value.id not in bindings(fn, path)[1]:
                return None
            if len(body) == 2 and ast.unparse(body[1]) != f"globals()[{param}] = {value.id}":
                return None
            value = body[0].value
        elif len(branch.body) != 1:
            return None
        if isinstance(value, ast.Attribute) and isinstance(value.value, ast.Call):
            call = value.value
            loader = dotted(call.func)
            if (imports.get(loader) == "importlib.import_module" and loader not in bindings(fn, path)[2]
                    and len(call.args) == 1 and not call.keywords and isinstance(call.args[0], ast.Constant)
                    and isinstance(call.args[0].value, str)):
                actual = f"{call.args[0].value}.{value.attr}"
                if actual in declared:
                    return actual
        return None
    return None


def constructed(sources, expr, source, path, fn):
    if not isinstance(expr, ast.Call):
        return None
    name = dotted(expr.func)
    if name == "object.__new__":
        if (len(expr.args) != 1 or expr.keywords or "object" in source[5]
                or "object" in bindings(fn, path)[2]):
            return None
        name = dotted(expr.args[0])
    elif name.endswith(".__new__"):
        name = name.removesuffix(".__new__")
        if not expr.args or dotted(expr.args[0]) != name:
            return None
    head, _, tail = name.partition(".")
    if head not in source[3] or head in bindings(fn, path)[2]:
        return None
    target = ".".join(filter(None, (source[3][head], tail)))
    cls = imported_class(sources, target)
    if cls:
        return cls
    factory = sources.resolve(target)
    if factory:
        impl, _, _, definition = factory
        annotation = definition.returns
        if isinstance(annotation, ast.Name):
            mod = list(impl.with_suffix("").parts)
            if mod[-1] == "__init__":
                mod.pop()
            return imported_class(sources, ".".join([*mod, annotation.id]))
    return None


def replaced_method(owner, name, before, receiver):
    for node in local_nodes(owner):
        if getattr(node, "lineno", before) >= before:
            continue
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del)):
            if dotted(node) == f"{receiver}.{name}":
                return True
        if isinstance(node, ast.Call) and dotted(node.func) in {"setattr", "delattr", "monkeypatch.setattr", "monkeypatch.delattr"}:
            if (len(node.args) >= 2 and dotted(node.args[0]) == receiver and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value == name):
                return True
    return False


def receiver_class(sources, expr, test, line, path, method=None):
    source = sources.load(path)
    if isinstance(expr, ast.Name):
        if method and replaced_method(test, method, line, expr.id):
            return None
        value = assigned_value(test, expr.id, line, path)
        if value is None:
            # A test helper can return the receiver as one element of a tuple.
            for stmt in test.body:
                if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1 or stmt.end_lineno >= line:
                    continue
                dest = stmt.targets[0]
                if not isinstance(dest, ast.Tuple) or expr.id not in bindings(test, path)[1]:
                    continue
                for slot, item in enumerate(dest.elts):
                    if dotted(item) == expr.id:
                        return helper_class(sources, source, path, test, stmt.value, slot, len(dest.elts), method)
            return None
        expr = value
    return constructed(sources, expr, source, path, test) or helper_class(sources, source, path, test, expr, method=method)


def helper_class(sources, source, path, test, expr, slot=None, width=None, method=None):
    if not isinstance(expr, ast.Call) or not isinstance(expr.func, ast.Name):
        return None
    name = expr.func.id
    if name not in source[4] or name in bindings(test, path)[2]:
        return None
    for fn in source[2].body:
        if not isinstance(fn, ast.FunctionDef) or fn.name != name or fn.decorator_list:
            continue
        returns = [n for n in local_nodes(fn) if isinstance(n, ast.Return)]
        if len(returns) != 1 or returns[0] is not fn.body[-1]:
            continue
        result = returns[0].value
        if slot is not None:
            if not isinstance(result, ast.Tuple) or len(result.elts) != width:
                continue
            result = result.elts[slot]
        if isinstance(result, ast.Name):
            if method and replaced_method(fn, method, returns[0].lineno, result.id):
                return None
            result = assigned_value(fn, result.id, returns[0].lineno, path)
        return constructed(sources, result, source, path, fn)
    return None


def receiver_assertion(sources, rows, question, pair=None, *, query=""):
    matches = {}
    for path, source, test in shortlisted_tests(sources, rows, 16):
        if source[3].get("pytest") != "pytest":
            continue
        for call, exc, message in asserted_messages(test, lines=source[1]):
            if not isinstance(call.func, ast.Attribute):
                continue
            method = call.func.attr
            topic = tokens(test.name + " " + method + " " + message)
            shared = topic & question
            if len(shared) < 2:
                continue
            if query:
                verb = re.search(r"\b(?:cannot|not|never)\s+([a-z]+)\b", query, re.I)
                if not verb or len(shared - tokens(verb[1]) - {"and", "the", "for", "not"}) < 2:
                    continue
            if "pytest" in bindings(test, path)[2]:
                continue
            receiver = receiver_class(sources, call.func.value, test, call.lineno, path, call.func.attr)
            if not receiver:
                continue
            impl, cls = receiver
            stable = bindings(cls, impl)[1]
            defs = {
                cls.name + "." + fn.name: fn
                for fn in cls.body
                if isinstance(fn, ast.FunctionDef) and fn.name in stable and not fn.decorator_list
            }
            owner = cls.name + "." + method
            data = sources.load(impl)
            located = diagnostic_path(data[2], defs, [owner], message, exc)
            if not located and owner in defs:
                negated = re.search(r"\b(?:cannot|not|never)\s+([a-z]+)\b", query, re.I)
                if negated:
                    guarded = [n.lineno for n in local_nodes(defs[owner])
                        if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call)
                        and dotted(n.exc.func) == exc and n.exc.args
                        and message in ast.unparse(n.exc.args[0])
                        and re.search(r"\bnot\s+" + re.escape(negated[1]) + r"\b", ast.unparse(n.exc.args[0]), re.I)]
                    if len(guarded) == 1:
                        located = guarded[0], (owner,)
            if not located:
                continue
            guard, route = located
            if query:
                negated = re.search(r"\b(?:cannot|not|never)\s+([a-z]+)\b", query, re.I)
                if not negated or not re.search(r"\bnot\s+" + re.escape(negated[1]) + r"\b", data[1][guard - 1], re.I):
                    continue
            detail = term_overlap(data[1][guard - 1] + " " + ast.unparse(call), question)
            if not question & (detail | tokens(cls.name + " " + method + " " + message)):
                continue
            localized = any(
                row[0] == os.fsencode(path) and test.lineno <= row[4] <= test.end_lineno for row in rows[:2]
            )
            setup = pair and pair[2]
            same_test = bool(
                setup
                and setup["test_path"] == str(path)
                and setup["target_path"] == str(impl)
                and test.lineno <= setup["call_line"] <= test.end_lineno
            )
            score = len(shared) * 2 + len(detail & question) + localized + same_test
            line = call.lineno
            testrow = (os.fsencode(path), source[0], "text", test.name, line, line, source[1][line - 1])
            implrow = (os.fsencode(impl), data[0], "text", route[-1], guard, guard, data[1][guard - 1])
            proof = dict(
                test_path=str(path),
                target_path=str(impl),
                assertion_line=line,
                guard_line=guard,
                message=message,
                candidate_route=list(route),
            )
            matches[(path, line, impl, guard)] = (score, testrow, implrow, proof)
    return unique_best(matches.values())


def named_method_pair(sources, rows, query, hints):
    """Prefer a directly named operation when a test calls it and immediately checks its effect."""
    matches = []
    for path, source, test in shortlisted_tests(sources, rows):
        topic = tokens(test.name) & query
        if not topic:
            continue
        for stmt, check in zip(test.body, test.body[1:], strict=False):
            if not isinstance(stmt, ast.Expr) or not isinstance(check, ast.Assert):
                continue
            call = stmt.value
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                continue
            method = call.func.attr
            if method not in query or not isinstance(call.func.value, ast.Name):
                continue
            value = assigned_value(test, call.func.value.id, call.lineno, path)
            if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name):
                continue
            target = source[3].get(value.func.id)
            if not target or value.func.id in bindings(test, path)[2]:
                continue
            resolved = sources.resolve(target, method=method)
            if not resolved:
                continue
            assertion = ast.unparse(check)
            context = tokens(assertion)
            short_names = hints & set(re.findall(r"[^\W_]+", assertion.lower()))
            context |= short_names
            scored = implementation_anchor(resolved, query, context, (set(), set()))
            if not scored:
                continue
            impl, _, _, fn = resolved
            if len(topic | (context & (query | hints))) < 2:
                continue
            score = len(topic) + len(context & (query | hints))
            edge = dict(
                test_path=str(path),
                call_line=call.lineno,
                expression=dotted(call.func),
                target_path=str(impl),
                definition_line=fn.lineno,
                definition_end=fn.end_lineno,
            )
            testrow = (
                os.fsencode(path),
                source[0],
                "text",
                test.name,
                call.lineno,
                call.lineno,
                source[1][call.lineno - 1],
            )
            matches.append((score, testrow, scored[0], edge))
    return unique_best(matches)


def written_keys(cls, entry, keys, path):
    stable = bindings(cls, path)[1]
    methods = {
        fn.name: fn
        for fn in cls.body
        if isinstance(fn, ast.FunctionDef) and not fn.decorator_list and fn.name in stable
    }
    if entry not in methods:
        return {}
    pending = deque([(entry, ())])
    seen = set()
    matches = {}
    while pending:
        name, route = pending.popleft()
        if name in seen or len(route) >= 3:
            continue
        seen.add(name)
        if len(seen) > 16:
            return {}
        route = (*route, name)
        for node in local_nodes(methods[name]):
            if isinstance(node, ast.Dict):
                for key in node.keys:
                    if isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value in keys:
                        matches.setdefault((key.value, key.lineno), route)
            if isinstance(node, ast.Call):
                symbol = dotted(node.func).split(".")
                if len(symbol) == 2 and symbol[0] == "self" and symbol[1] in methods:
                    pending.append((symbol[1], route))
    return matches


def key_assertion(sources, rows, question):
    """Match a subscript read by an assertion to a reachable dictionary construction."""
    if "identifier" in question:
        question = question | {"ids", "id"}
    matches = {}
    for path, source, test in shortlisted_tests(sources, rows):
        topic = term_overlap(test.name, question)
        if len(topic) < 2:
            continue
        uses = {}
        for node in local_nodes(test):
            if isinstance(node, ast.Assert):
                for part in ast.walk(node.test):
                    if isinstance(part, ast.Subscript) and isinstance(part.slice, ast.Constant):
                        key = part.slice.value
                        if isinstance(key, str) and len(key) >= 3 and tokens(key) & question:
                            uses.setdefault(key, []).append(node)
        if not uses:
            continue
        for stmt in test.body:
            if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
                continue
            call = stmt.value
            if not isinstance(call.func, ast.Attribute) or not isinstance(call.func.value, ast.Name):
                continue
            receiver = receiver_class(sources, call.func.value, test, call.lineno, path, call.func.attr)
            if not receiver:
                continue
            impl, cls = receiver
            data = sources.load(impl)
            for (key, line), route in written_keys(cls, call.func.attr, uses, impl).items():
                for check in uses[key]:
                    if check.lineno <= stmt.end_lineno:
                        continue
                    score = len(topic) + len(tokens(key) & question) + len(tokens(ast.unparse(check.test)) & question)
                    testrow = (
                        os.fsencode(path),
                        source[0],
                        "text",
                        test.name,
                        check.lineno,
                        check.lineno,
                        source[1][check.lineno - 1],
                    )
                    implrow = (os.fsencode(impl), data[0], "text", route[-1], line, line, data[1][line - 1])
                    proof = dict(
                        test_path=str(path),
                        target_path=str(impl),
                        assertion_line=check.lineno,
                        guard_line=line,
                        key=key,
                        kind="dictionary_key",
                        candidate_route=list(route),
                    )
                    matches[(path, check.lineno, impl, line)] = (score, testrow, implrow, proof)
    return unique_best(matches.values())


def branch_result(sources, pair, query):
    """Locate a computation selected by a literal in the already resolved test call."""
    test, impl, edge = pair
    if "forwarded_guard" in edge:
        return pair
    src = sources.load(PurePosixPath(edge["test_path"]))
    ip = PurePosixPath(edge["target_path"])
    data = sources.load(ip)
    literals = set()
    owner = next(
        (
            fn
            for fn in src[2].body
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
            and fn.lineno <= edge["call_line"] <= fn.end_lineno
        ),
        None,
    )
    if owner is None:
        return pair
    for call in local_nodes(owner):
        if isinstance(call, ast.Call) and call.lineno == edge["call_line"] and dotted(call.func) == edge["expression"]:
            literals.update(
                n.value
                for n in ast.walk(call)
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(tokens(n.value) & query) >= 2
            )
    if not literals:
        return pair
    lines = set()
    fn = next(
        (
            node
            for node in ast.walk(data[2])
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno == edge["definition_line"]
        ),
        None,
    )
    if fn is None:
        return pair
    body = list(local_nodes(fn))
    invoked = {dotted(node.func) for node in body if isinstance(node, ast.Call)}
    for child in fn.body:
        if (
            isinstance(child, ast.FunctionDef)
            and child.name in invoked
            and child.name in bindings(fn, ip)[1]
            and not child.decorator_list
        ):
            body.extend(local_nodes(child))
    for node in body:
        if not isinstance(node, ast.If) or not edge["definition_line"] <= node.lineno <= edge["definition_end"]:
            continue
        cond = node.test
        if not (
            isinstance(cond, ast.Compare)
            and len(cond.ops) == 1
            and isinstance(cond.ops[0], ast.Eq)
            and isinstance(cond.comparators[0], ast.Constant)
            and cond.comparators[0].value in literals
        ):
            continue
        for stmt in node.body:
            if isinstance(stmt, ast.Return) and isinstance(stmt.value, (ast.Call, ast.BinOp)):
                lines.add(stmt.lineno)
    if len(lines) == 1:
        line = lines.pop()
        return test, (*impl[:4], line, line, data[1][line - 1]), edge
    return pair
