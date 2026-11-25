"""Bind grid validation and a derived count to the field a typed caller uses."""

import ast
import re

from .extract import direct_definitions, module_name, words
from .pairing import bindings, dotted, local_nodes
from .receivers import assigned_value
from .retrieval import call_candidate_paths, revision_snapshot


_ALGORITHM = re.compile(r'\b(?P<algorithm>[A-Za-z]\w*)\s+(?:(?:function|field)\s+)?evaluations?\s+(?:count|total)\b', re.I)
_GRID_TERMS = {'grid', 'time', 'temporal', 'sample', 'sampling', 'uniform', 'step'}


def grid_count_request(parts, clauses):
    if len(parts) != 2 or len(clauses) != 2:
        return None
    (first_ops, first_terms, first_names), (second_ops, _, second_names) = clauses
    if first_names or second_names or first_ops != {'validate'} or second_ops != {'compute'} or 'grid' not in first_terms:
        return None
    owners = first_terms - _GRID_TERMS
    algorithm = _ALGORITHM.search(parts[1])
    if owners and algorithm:
        return owners, algorithm['algorithm'].lower()
    return None


def qualified(name, imports):
    root, dot, tail = name.partition('.')
    return imports.get(root, root) + dot + tail


def plan_fields(source, owner):
    imports, stable, module_names = bindings(source.tree, source.path)
    if owner.bases or owner.keywords or owner.name not in stable or len(owner.decorator_list) != 1:
        return ()
    decorator, = owner.decorator_list
    if (not isinstance(decorator, ast.Call) or qualified(dotted(decorator.func), imports) != 'dataclasses.dataclass'
            or decorator.args or not any(kw.arg == 'frozen' and isinstance(kw.value, ast.Constant)
                                        and kw.value.value is True for kw in decorator.keywords)
            or any(kw.arg not in {'frozen', 'slots'} for kw in decorator.keywords)):
        return ()
    if {'__init__', '__new__', '__post_init__', '__getattr__', '__getattribute__'} & bindings(owner, source.path)[2]:
        return ()
    fields = []
    for stmt in owner.body:
        if isinstance(stmt, ast.AnnAssign):
            annotation = typed_annotation(stmt.annotation)
            if (not isinstance(stmt.target, ast.Name) or annotation not in {'int', 'float', 'str', 'bool'}
                    or annotation in module_names
                    or stmt.value is not None and not isinstance(stmt.value, ast.Constant)):
                return ()
            fields.append(stmt.target.id)
    return tuple(fields) if len(set(fields)) == len(fields) else ()


def scaled_field(source, getter):
    if (list(map(dotted, getter.decorator_list)) != ['property'] or 'property' in bindings(source.tree, source.path)[2]
            or len(getter.args.args) != 1 or len(getter.body) != 1
            or not isinstance(getter.body[0], ast.Return)
            or not isinstance(value := getter.body[0].value, ast.BinOp) or not isinstance(value.op, ast.Mult)):
        return None
    receiver = getter.args.args[0].arg
    for attribute, constant in ((value.left, value.right), (value.right, value.left)):
        if (isinstance(attribute, ast.Attribute) and dotted(attribute.value) == receiver
                and isinstance(constant, ast.Constant) and type(constant.value) is int and 1 <= constant.value <= 64):
            return attribute.attr, constant.value
    return None


def constructor_field(source, factory, fields, field):
    if (list(map(dotted, factory.decorator_list)) != ['classmethod'] or not factory.args.args
            or not isinstance(factory.body[-1], ast.Return)
            or not isinstance(ctor := factory.body[-1].value, ast.Call)):
        return None
    receiver = factory.args.args[0].arg
    _, stable, _ = bindings(factory, source.path)
    if (receiver not in stable or dotted(ctor.func) != receiver or 'classmethod' in bindings(source.tree, source.path)[2]
            or any(keyword.arg is None for keyword in ctor.keywords) or any(isinstance(arg, ast.Starred) for arg in ctor.args)):
        return None
    positional = dict(zip(fields, ctor.args))
    return next((k.value for k in ctor.keywords if k.arg == field), positional.get(field))


def guarded_spacing(source, factory, fields, field):
    """Require one stored integer quotient and the guard that checks its rounding."""
    count = constructor_field(source, factory, fields, field)
    if not isinstance(count, ast.Name):
        return None
    rounded = assigned_value(factory, count.id, factory.body[-1].lineno, source.path)
    imports, _, module_names = bindings(source.tree, source.path)
    _, stable, local = bindings(factory, source.path)
    if {'int', 'round'} & (module_names | local) or not unary_call(rounded, 'int'):
        return None
    rounding = rounded.args[0]
    if not unary_call(rounding, 'round') or not isinstance(ratio := rounding.args[0], ast.Name):
        return None
    fraction = assigned_value(factory, ratio.id, rounded.lineno, source.path)
    if (not isinstance(fraction, ast.BinOp) or not isinstance(fraction.op, ast.Div)
            or not isinstance(span := fraction.left, ast.BinOp) or not isinstance(span.op, ast.Sub)
            or not all(isinstance(node, ast.Name) for node in (span.left, span.right, fraction.right))):
        return None
    params = {arg.arg for arg in (*factory.args.posonlyargs, *factory.args.args, *factory.args.kwonlyargs)} & stable
    start, stop, spacing = span.right.id, span.left.id, fraction.right.id
    if len({start, stop, spacing}) != 3 or not {start, stop, spacing} <= params:
        return None
    checks = set()
    for stmt in factory.body[:-1]:
        if isinstance(stmt, (ast.Return, ast.Raise)):
            return None
        if not (isinstance(stmt, ast.If) and isinstance(stmt.body[0], ast.Raise)):
            continue
        test = stmt.test
        if stmt.lineno < fraction.lineno and upper_not_greater(test, stop, start):
            checks.add('order')
        if stmt.lineno < fraction.lineno and upper_not_greater(test, spacing, None):
            checks.add('positive')
        alternatives = test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or) else [test]
        for item in alternatives:
            if (stmt.lineno > rounded.lineno and isinstance(item, ast.UnaryOp) and isinstance(item.op, ast.Not)
                    and isinstance(call := item.operand, ast.Call) and len(call.args) == 2
                    and dotted(call.func).split('.')[0] not in local
                    and qualified(dotted(call.func), imports) == 'math.isclose'
                    and {dotted(arg) for arg in call.args} == {ratio.id, count.id}):
                checks.add('integral')
    return spacing if checks == {'order', 'positive', 'integral'} else None


def unary_call(node, name):
    return isinstance(node, ast.Call) and dotted(node.func) == name and len(node.args) == 1 and not node.keywords


def upper_not_greater(node, upper, lower):
    if not isinstance(node, ast.Compare) or len(node.ops) != 1 or not isinstance(node.ops[0], (ast.LtE, ast.GtE)):
        return False
    left, right = (node.left, node.comparators[0]) if isinstance(node.ops[0], ast.LtE) else (node.comparators[0], node.left)
    return dotted(left) == upper and (dotted(right) == lower if lower is not None else
                                      isinstance(right, ast.Constant) and type(right.value) in (int, float) and right.value == 0)


def typed_annotation(expr):
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.BitOr):
        if isinstance(expr.right, ast.Constant) and expr.right.value is None:
            expr = expr.left
    return dotted(expr)


def callback_stages(loop, count):
    """Find a sequence of direct calls to one callback used by the next stage."""
    stages = []
    for stmt in loop.body:
        if isinstance(stmt, (ast.For, ast.While, ast.If, ast.Try, ast.With, ast.Break, ast.Continue, ast.Return, ast.Raise)):
            return False
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name)
                and isinstance(stmt.value, ast.Call)):
            stages.append((stmt.targets[0].id, stmt.value, stmt))
    for i, (_, first, _) in enumerate(stages):
        family = dotted(first.func)
        if not family:
            continue
        calls = [(name, call, stmt) for name, call, stmt in stages[i:] if dotted(call.func) == family]
        if len(calls) != count or any(dotted(call.func) == family for _, call, _ in stages[:i]):
            continue
        if sum(isinstance(node, ast.Call) and dotted(node.func) == family for stmt in loop.body for node in ast.walk(stmt)) != count:
            continue
        if not all(previous in {node.id for node in ast.walk(call) if isinstance(node, ast.Name)}
                   for (previous, _, _), (_, call, _) in zip(calls, calls[1:])):
            continue
        used_inputs = {node.id for arg in first.args for node in ast.walk(arg) if isinstance(node, ast.Name)}
        last_name, _, last = calls[-1]
        for stmt in loop.body[loop.body.index(last) + 1:]:
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target] if isinstance(stmt, ast.AugAssign) else []
            if (len(targets) == 1 and dotted(targets[0]) in used_inputs
                    and any(isinstance(node, ast.Name) and node.id == last_name for node in ast.walk(stmt.value))):
                return True
    return False


def typed_argument_used(fn, name):
    stores = [node for node in local_nodes(fn) if isinstance(node, ast.Name)
              and isinstance(node.ctx, (ast.Store, ast.Del)) and node.id == name]
    if not stores:
        return True
    # Recognize the explicit-argument path of an optional default expression.
    if len(stores) == 1 and fn.args.args:
        receiver = fn.args.args[0].arg
        return any(isinstance(stmt, ast.Assign) and stmt.targets == stores
                   and isinstance(stmt.value, ast.BoolOp) and isinstance(stmt.value.op, ast.Or)
                   and len(stmt.value.values) == 2 and dotted(stmt.value.values[0]) == name
                   and isinstance(stmt.value.values[1], ast.Attribute)
                   and dotted(stmt.value.values[1].value) == receiver for stmt in fn.body)
    return False


def factory_argument(call, factory, name):
    positional = [p.arg for p in (*factory.args.posonlyargs, *factory.args.args)][1:]
    if any(isinstance(arg, ast.Starred) for arg in call.args) or any(kw.arg is None for kw in call.keywords):
        return None
    by_position = dict(zip(positional, call.args))
    return next((kw.value for kw in call.keywords if kw.arg == name), by_position.get(name))


def consuming_loop(source, fn, factory, factory_target, spacing, field, count, algorithm):
    imports, stable, module_names = bindings(source.tree, source.path)
    _, local_stable, local = bindings(fn, source.path)
    if 'range' in module_names | local or fn.decorator_list:
        return False
    params = (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)
    typed = {arg.arg for arg in params if (name := typed_annotation(arg.annotation))
             and name.split('.')[0] in stable and qualified(name, imports).rsplit('.', 1)[-1].lower() == algorithm
             and typed_argument_used(fn, arg.arg)}
    if not typed:
        return False
    plan = None
    for stmt in fn.body:
        if isinstance(stmt, (ast.Return, ast.Raise)):
            break
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name)
                and stmt.targets[0].id in local_stable and isinstance(call := stmt.value, ast.Call)
                and dotted(call.func).split('.')[0] not in local
                and qualified(dotted(call.func), imports) == factory_target):
            # A named solver contributes the grid spacing. For the annotated
            # optional argument, accept the path where the caller supplies it.
            argument = factory_argument(call, factory, spacing)
            if isinstance(argument, ast.Attribute) and dotted(argument.value) in typed:
                plan = stmt.targets[0].id
        if plan and isinstance(stmt, ast.For) and unary_call(stmt.iter, 'range'):
            if dotted(stmt.iter.args[0]) == f'{plan}.{field}' and callback_stages(stmt, count):
                return True
    return False


def bound_grid_count(query, source, owner, algorithm):
    fields = plan_fields(source, owner)
    if not fields:
        return ()
    stable = bindings(owner, source.path)[1]
    methods = [node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name in stable]
    matches = []
    for getter in methods:
        if not {'evaluation', 'count'} & set(words(getter.name)) or not (counter := scaled_field(source, getter)):
            continue
        field, count = counter
        if field not in fields:
            continue
        for factory in methods:
            if not (spacing := guarded_spacing(source, factory, fields, field)):
                continue
            path = str(source.path)
            target = f'{module_name(path)}.{owner.name}.{factory.name}'
            with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
                paths = call_candidate_paths(db, params, factory.name, set())
            query.prepare(paths)
            for path in paths:
                consumer = query.load(path)
                if consumer is None or consumer.tree is None:
                    continue
                for name, fn in direct_definitions(consumer.tree).items():
                    if (isinstance(fn, ast.FunctionDef) and name.count('.') <= 1
                            and consuming_loop(consumer, fn, factory, target, spacing, field, count, algorithm)):
                        matches.append(([(f'{owner.name}.{factory.name}', source, factory),
                                         (f'{owner.name}.{getter.name}', source, getter)], (name, consumer, fn)))
                        if len(matches) > 1:
                            return ()
    return matches[0] if matches else ()
