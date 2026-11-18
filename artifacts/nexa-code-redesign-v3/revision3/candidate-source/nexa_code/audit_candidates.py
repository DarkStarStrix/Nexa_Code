"""Match direct audit checks to the branch exercised by their fixtures."""

import ast
import os
import re

from .pairing import bindings, dotted, local_nodes
from .receivers import replaced_method, shortlisted_tests


def evidence_rows(path, src, test, test_line, impl, data, fn, source_line):
    return ((os.fsencode(path), src[0], "text", test.name, test_line, test_line, src[1][test_line - 1]),
            (os.fsencode(impl), data[0], "text", fn.name, source_line, source_line, data[1][source_line - 1]))


def exception_calls(test, message):
    for block in test.body:
        if (isinstance(block, ast.With) and len(block.items) == len(block.body) == 1
                and isinstance(block.body[0], ast.Expr)
                and ast.unparse(block.items[0].context_expr) == f"pytest.raises(RuntimeError, match={message!r})"):
            call = block.body[0].value
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
                yield call


def checksum_guard(fn):
    for loop in local_nodes(fn):
        if not (isinstance(loop, ast.For) and isinstance(loop.target, ast.Tuple)
                and len(loop.target.elts) == 2 and isinstance(loop.iter, (ast.List, ast.Tuple))):
            continue
        if not any(isinstance(row, ast.Tuple) and row.elts and ast.unparse(row.elts[0]) == "'check'"
                   for row in loop.iter.elts):
            continue
        if len(loop.body) != 2:
            continue
        assign, guard = loop.body
        if not (isinstance(assign, ast.Assign) and len(assign.targets) == 1
                and isinstance(assign.targets[0], ast.Name) and isinstance(assign.value, ast.Call)
                and dotted(assign.value.func) == "_run" and assign.value.args
                and isinstance(assign.value.args[0], ast.List) and len(assign.value.args[0].elts) >= 2
                and ast.unparse(assign.value.args[0].elts[0]) == "'rclone'"
                and dotted(assign.value.args[0].elts[1]) == dotted(loop.target.elts[0])):
            continue
        result = assign.targets[0].id
        if not (isinstance(guard, ast.If) and ast.unparse(guard.test) == f"{result}.returncode != 0"
                and len(guard.body) == 1 and isinstance(guard.body[0], ast.Raise)
                and isinstance(guard.body[0].exc, ast.Call) and dotted(guard.body[0].exc.func) == "RuntimeError"):
            continue
        if any(dotted(node.func) == f"{result}.stderr.strip" for node in ast.walk(guard.body[0].exc)
               if isinstance(node, ast.Call)):
            return guard.body[0].lineno
    return None


def checksum_candidates(sources, query, lookup):
    if not re.search(r"\b(?:snapshot upload|upload(?:ing)? (?:a |an |the )?(?:artifact )?snapshot)\b", query, re.I):
        return None
    if not re.search(r"\bchecksum\b", query, re.I) or not re.search(r"\b(?:fail\w*|reject\w*)\b", query, re.I):
        return None
    if not re.search(r"\b(?:test|regression)\b", query, re.I):
        return None
    rows = lookup('path : tests AND body : ("checksum mismatch" AND "upload snapshot")', 8)
    found = set()
    for path, src, test in shortlisted_tests(sources, rows, limit=8):
        local = bindings(test, path)[2]
        if src[3].get("pytest") != "pytest" or "pytest" in local or "RuntimeError" in (local | src[5]):
            continue
        for call in exception_calls(test, "checksum mismatch"):
            alias = call.func.value.id
            imported = src[3].get(alias)
            if not imported or alias in local or replaced_method(test, call.func.attr, call.lineno, alias):
                continue
            mocks = [node for node in test.body if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                     and dotted(node.value.func) == "monkeypatch.setattr" and len(node.value.args) == 3
                     and dotted(node.value.args[0]) == alias and ast.unparse(node.value.args[1]) == "'_run'"
                     and node.lineno < call.lineno]
            if len(mocks) != 1:
                continue
            stub = dotted(mocks[0].value.args[2])
            helpers = [fn for fn in test.body if isinstance(fn, ast.FunctionDef) and fn.name == stub
                       and not fn.decorator_list and fn.lineno < mocks[0].lineno]
            if (len(helpers) != 1 or stub not in bindings(test, path)[1]
                    or src[3].get("subprocess") != "subprocess" or "subprocess" in local):
                continue
            helper = helpers[0]
            if not helper.args.args or len(helper.body) != 1 or not isinstance(helper.body[0], ast.Return):
                continue
            args = helper.args.args[0].arg
            response = helper.body[0].value
            if not (isinstance(response, ast.Call) and dotted(response.func) == "subprocess.CompletedProcess"
                    and len(response.args) == 2 and dotted(response.args[0]) == args
                    and ast.unparse(response.args[1]) == f"1 if {args}[1] == 'check' else 0"
                    and any(kw.arg == "stderr" and ast.unparse(kw.value) == "'checksum mismatch'" for kw in response.keywords)):
                continue
            target = sources.resolve(f"{imported}.{call.func.attr}")
            if target:
                impl, _, _, fn = target
                data = sources.load(impl)
                line = checksum_guard(fn)
                if line:
                    found.add(evidence_rows(path, src, test, call.lineno, impl, data, fn, line))
    return next(iter(found)) if len(found) == 1 else None


def stop_guard(fn):
    for loop in local_nodes(fn):
        if not isinstance(loop, ast.For):
            continue
        for index, block in enumerate(loop.body):
            if not isinstance(block, ast.Try) or block.orelse or block.finalbody or len(block.handlers) != 1:
                continue
            handler = block.handlers[0]
            if (dotted(handler.type) != "Exception" or not handler.body
                    or not isinstance(handler.body[-1], ast.Continue)
                    or any(isinstance(n, ast.Call) and dotted(n.func) == "self._release_allocation"
                           for stmt in handler.body for n in ast.walk(stmt))):
                continue
            if not any(isinstance(n, ast.Call) and dotted(n.func) == "self._release_allocation"
                       for stmt in loop.body[index + 1:] for n in ast.walk(stmt)):
                continue
            for guard in block.body:
                if (isinstance(guard, ast.If) and ast.unparse(guard.test) ==
                        "getattr(stopped, 'state', None) not in {LifecycleState.CANCELLED, LifecycleState.COMPLETED}"
                        and len(guard.body) == 1 and isinstance(guard.body[0], ast.Raise)
                        and ast.unparse(guard.body[0]) == "raise RuntimeError('stop did not confirm workload cessation')"
                        and any(ast.unparse(stmt) == "stopped = stopper(current.run_id)" and stmt.lineno < guard.lineno
                                for stmt in block.body)):
                    return guard.body[0].lineno
    return None


def stop_candidates(sources, query, lookup):
    if not re.search(r"\bcancell?ation\b", query, re.I) or not re.search(r"\bretain\w* ownership\b", query, re.I):
        return None
    if not re.search(r"\b(?:cannot confirm|unconfirmed)\b", query, re.I):
        return None
    rows = lookup('path : tests AND (name : "retain ownership" OR body : "broker active") AND body : "cancel active"', 8)
    found = set()
    for path, src, test in shortlisted_tests(sources, rows, limit=8):
        local = bindings(test, path)[2]
        if src[3].get("pytest") != "pytest" or "pytest" in local or "RuntimeError" in (local | src[5]):
            continue
        for call in exception_calls(test, "stop"):
            receiver = call.func.value.id
            if call.func.attr != "cancel_active" or receiver not in bindings(test, path)[1] or replaced_method(test, call.func.attr, call.lineno, receiver):
                continue
            before = [s for s in test.body if isinstance(s, ast.Assign) and s.lineno < call.lineno]
            assignment = next((s for s in before if len(s.targets) == 1 and isinstance(s.targets[0], ast.Tuple)
                               and s.targets[0].elts and dotted(s.targets[0].elts[0]) == receiver
                               and isinstance(s.value, ast.Call) and isinstance(s.value.func, ast.Name)), None)
            if assignment is None:
                continue
            helper_name = assignment.value.func.id
            if helper_name not in src[4] or helper_name in local:
                continue
            helper = next((n for n in src[2].body if isinstance(n, ast.FunctionDef)
                           and n.name == helper_name and not n.decorator_list), None)
            if helper is None or not isinstance(helper.body[-1], ast.Return):
                continue
            returned = helper.body[-1].value
            if not isinstance(returned, ast.Tuple) or not returned.elts or not isinstance(returned.elts[0], ast.Name):
                continue
            name = returned.elts[0].id
            ctor = next((s.value for s in helper.body if isinstance(s, ast.Assign) and len(s.targets) == 1
                         and dotted(s.targets[0]) == name and isinstance(s.value, ast.Call)
                         and dotted(s.value.func) == "object.__new__" and len(s.value.args) == 1
                         and isinstance(s.value.args[0], ast.Name)), None)
            if ctor is None or {"object", ctor.args[0].id} & bindings(helper, path)[2] or "object" in src[5]:
                continue
            target = src[3].get(ctor.args[0].id)
            if not target or replaced_method(helper, call.func.attr, helper.end_lineno + 1, name):
                continue
            inventory = dotted(assignment.targets[0].elts[1]) if len(assignment.targets[0].elts) > 1 else None
            anchor = next((s.lineno for s in test.body if isinstance(s, ast.Assert) and s.lineno > call.lineno
                           and ast.unparse(s.test) == f"len({receiver}.broker.active({inventory})) == 1"), None)
            if not anchor or not inventory or "len" in local | src[5]:
                continue
            resolved = sources.resolve(target, method=call.func.attr)
            if resolved:
                impl, _, _, fn = resolved
                data = sources.load(impl)
                if (data[3].get("LifecycleState", "").rsplit(".", 1)[-1] != "LifecycleState"
                        or {"LifecycleState", "getattr"} & bindings(fn, impl)[2] or "getattr" in data[5]):
                    continue
                line = stop_guard(fn)
                if line:
                    found.add(evidence_rows(path, src, test, anchor, impl, data, fn, line))
    return next(iter(found)) if len(found) == 1 else None
