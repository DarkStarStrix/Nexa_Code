"""One-hop source traces for values observed in a Python assertion."""

import ast

from .navigation import FUNCTION, Query, Stop, owner_at, target_for_call
from .pairing import bindings, dotted, local_nodes


def direct_return(q, src, call):
    dest, fn = target_for_call(q, src, call)
    if type(fn) is not ast.FunctionDef or not fn.body or not isinstance(fn.body[-1], ast.Return):
        raise Stop("Call has no plain synchronous terminal return.")
    returns = [n for n in local_nodes(fn) if isinstance(n, (ast.Return, ast.Yield, ast.YieldFrom))]
    if len(returns) != 1:
        raise Stop("Multiple returns or generator dispatch.")
    ret = returns[0]
    q.add(dest, ret.lineno, "return_expression", ret.end_lineno)


def field_origin(q, src, owner, prefix, expr):
    if not isinstance(expr.value, ast.Name) or expr.value.id not in bindings(owner, src.path)[1]:
        raise Stop("Receiver identity is ambiguous.")
    if not prefix:
        raise Stop("No preceding field write.")
    prev = prefix[-1]
    if isinstance(prev, ast.Assign) and len(prev.targets) == 1 and dotted(prev.targets[0]) == dotted(expr):
        q.add(src, prev.lineno, "field_assignment", prev.end_lineno)
        return
    call = getattr(prev, "value", None)
    if not (isinstance(prev, ast.Expr) and isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and dotted(call.func.value) == expr.value.id):
        raise Stop("No adjacent field assignment or call on the observed receiver.")
    q.add(src, call.lineno, "receiver_call")
    dest, fn = target_for_call(q, src, call)
    if type(fn) is not ast.FunctionDef or not fn.args.args:
        raise Stop("Method does not have a supported receiver.")
    # A terminal direct write supplies a candidate without inferring which branch ran.
    last = fn.body[-1]
    field = fn.args.args[0].arg + "." + expr.attr
    if not (isinstance(last, ast.Assign) and len(last.targets) == 1 and dotted(last.targets[0]) == field):
        raise Stop("No terminal direct write to this field.")
    q.add(dest, last.lineno, "candidate_field_write", last.end_lineno)


def trace_value(config, repo, sha, path, line, scope="", max_bytes=8192):
    q = Query(config, repo, sha, scope, max_bytes)
    try:
        src = q.origin(path, line)
        owner = owner_at(src, line)
        checks = [n for n in ast.walk(owner) if isinstance(n, (ast.Assert, ast.Expr))
                  and n.lineno <= line <= n.end_lineno]
        if len(checks) != 1:
            raise Stop("Select one Python assertion or mock assertion.")
        check = checks[0]
        q.add(src, check.lineno, "assertion", check.end_lineno)
        if isinstance(check, ast.Expr):
            call = check.value
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                    and call.func.attr in {"assert_called_with", "assert_called_once_with", "assert_any_call",
                                           "assert_called_once", "assert_not_called"}):
                raise Stop("This expression is not a recognized mock assertion.")
            return q.finish("mock_expectation", "Cites the expected call or arguments. The caller and actual invocation are unverified.")
        expr = check.test
        if isinstance(expr, ast.Compare):
            if len(expr.ops) != 1:
                raise Stop("Chained comparison has multiple observed values.")
            expr = expr.left
        if not isinstance(owner, FUNCTION) or check not in owner.body:
            raise Stop("Only a direct function-body assertion has supported local flow.")
        prefix = owner.body[:owner.body.index(check)]
        if isinstance(expr, ast.Attribute):
            field_origin(q, src, owner, prefix, expr)
        elif isinstance(expr, ast.Call):
            direct_return(q, src, expr)
        elif isinstance(expr, ast.Name):
            if expr.id not in bindings(owner, src.path)[1]:
                raise Stop("Observed name is unbound or rebound.")
            assignments = [s for s in prefix if isinstance(s, ast.Assign) and len(s.targets) == 1
                           and dotted(s.targets[0]) == expr.id]
            if len(assignments) != 1:
                raise Stop("No unique direct local assignment.")
            stmt = assignments[0]
            q.add(src, stmt.lineno, "observed_binding", stmt.end_lineno)
            if isinstance(stmt.value, ast.Call):
                direct_return(q, src, stmt.value)
        else:
            raise Stop("No supported source for this assertion operand.")
        return q.finish("static_value", "One static source for the assertion operand. Runtime values and branch execution are unverified.")
    except Stop as exc:
        return q.finish("unresolved", str(exc))
