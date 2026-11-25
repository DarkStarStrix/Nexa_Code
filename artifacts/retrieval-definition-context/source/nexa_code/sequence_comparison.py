"""Find both statically bound strategies for a sequence-partition comparison."""

import ast
import os
import re

from ._version import __version__
from .extract import direct_definitions, words
from .navigation import Stop, target_for_call
from .pairing import bindings, dotted, local_nodes
from .prepared_source import PreparedQuery
from .query_intent import operation_prose
from .receivers import assigned_value, replaced_method
from .retrieval import call_candidate_paths, ranked_candidates, revision_snapshot


_PARTITION = re.compile(r"(?P<label>[A-Za-z][A-Za-z0-9 -]{0,49})\s+partition(?:ing)?", re.I)


def _terms(text):
    return {words(term)[-1] for term in words(text)}


def _call(node, name, arity):
    return (isinstance(node, ast.Call) and dotted(node.func) == name
            and len(node.args) == arity and not node.keywords)


def _method(owner, name, source):
    result = direct_definitions(owner).get(name)
    if (isinstance(result, ast.FunctionDef) and result.args.args
            and result.args.args[0].arg == "self" and name in bindings(owner, source.path)[1]):
        return result
    return None


def _writes(owner, field):
    return sum(
        isinstance(item, ast.Attribute) and isinstance(item.ctx, (ast.Store, ast.Del))
        and dotted(item) == field
        for method in owner.body if isinstance(method, ast.FunctionDef)
        for item in local_nodes(method)
    )


def _stride_span(source, owner):
    init, iterator, length = (_method(owner, name, source) for name in ("__init__", "__iter__", "__len__"))
    if not all((init, iterator, length)) or any(fn.decorator_list for fn in (init, iterator, length)):
        return None
    module_names = bindings(source.tree, source.path)[2]
    if {"range", "len", "iter"} & (module_names | bindings(init, source.path)[2]
                                    | bindings(iterator, source.path)[2] | bindings(length, source.path)[2]):
        return None
    if len(iterator.body) != 1 or len(length.body) != 1:
        return None
    i, n = iterator.body[0], length.body[0]
    if not (isinstance(i, ast.Return) and _call(i.value, "iter", 1)
            and isinstance(n, ast.Return) and _call(n.value, "len", 1)):
        return None
    field = dotted(i.value.args[0])
    if not field.startswith("self.") or dotted(n.value.args[0]) != field or _writes(owner, field) != 1:
        return None
    params = {a.arg for a in init.args.args[1:]}
    for statement in init.body:
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and dotted(statement.targets[0]) == field and _call(statement.value, "range", 3)):
            first, stop, step = statement.value.args
            if (_call(stop, "len", 1) and {dotted(first), dotted(step), dotted(stop.args[0])} <= params
                    and len({dotted(first), dotted(step), dotted(stop.args[0])}) == 3):
                return owner.lineno, max(init.end_lineno, iterator.end_lineno, length.end_lineno)
    return None


def _ordered_extent(expr, extent, source):
    if _call(expr, "list", 1):
        expr = expr.args[0]
    if _call(expr, "range", 1):
        return dotted(expr.args[0]) == extent
    if (not isinstance(expr, ast.Call) or expr.args or expr.keywords
            or not isinstance(expr.func, ast.Attribute) or expr.func.attr != "tolist"
            or not isinstance(shuffled := expr.func.value, ast.Call) or not shuffled.args
            or not isinstance(shuffled.func, ast.Attribute) or shuffled.func.attr != "randperm"):
        return False
    module = dotted(shuffled.func.value)
    return (bindings(source.tree, source.path)[0].get(module) == "torch"
            and dotted(shuffled.args[0]) == extent)


def _batch_span(source, owner):
    iterator = _method(owner, "__iter__", source)
    if not iterator or iterator.decorator_list:
        return None
    unstable = bindings(iterator, source.path)[2]
    if {"range", "list", "property"} & (bindings(source.tree, source.path)[2] | unstable):
        return None
    loop = iterator.body[-1]
    if not (isinstance(loop, ast.For) and _call(loop.iter, "range", 2) and len(loop.body) == 2):
        return None
    assignment, emission = loop.body
    if not (isinstance(assignment, ast.Assign) and len(assignment.targets) == 1
            and isinstance(emission, ast.Expr) and isinstance(emission.value, ast.Yield)
            and isinstance(subscript := emission.value.value, ast.Subscript)
            and isinstance(section := subscript.slice, ast.Slice) and section.step is None
            and isinstance(upper := section.upper, ast.BinOp) and isinstance(upper.op, ast.Add)):
        return None
    start = dotted(assignment.targets[0])
    width = dotted(upper.right)
    if (not start or dotted(section.lower) != start or dotted(upper.left) != start
            or not width.startswith("self.") or not isinstance(offset := assignment.value, ast.BinOp)
            or not isinstance(offset.op, ast.Mult) or dotted(offset.right) != width
            or not isinstance(lane := offset.left, ast.BinOp) or not isinstance(lane.op, ast.Add)
            or not isinstance(block := lane.left, ast.BinOp) or not isinstance(block.op, ast.Mult)
            or not dotted(loop.target) or dotted(block.left) != dotted(loop.target)
            or not isinstance(lane.right, ast.Attribute) or dotted(lane.right.value) != "self"):
        return None
    workers = dotted(block.right)
    ceiling = dotted(loop.iter.args[1])
    if not workers.startswith("self.") or not ceiling.startswith("self."):
        return None
    total = _method(owner, ceiling.removeprefix("self."), source)
    if (not total or [dotted(d) for d in total.decorator_list] != ["property"]
            or len(total.body) != 1 or not isinstance(total.body[0], ast.Return)
            or not isinstance(floor := total.body[0].value, ast.BinOp) or not isinstance(floor.op, ast.FloorDiv)
            or not dotted(floor.left).startswith("self.") or _writes(owner, ceiling)
            or not isinstance(product := floor.right, ast.BinOp) or not isinstance(product.op, ast.Mult)
            or {dotted(product.left), dotted(product.right)} != {width, workers}):
        return None
    order = dotted(subscript.value)
    for statement in iterator.body[:-1]:
        if not (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and dotted(statement.targets[0]) == order and order in bindings(iterator, source.path)[1]):
            continue
        value = statement.value
        branches = (value.body, value.orelse) if isinstance(value, ast.IfExp) else (value,)
        if all(_ordered_extent(branch, dotted(floor.left), source) for branch in branches):
            return min(total.decorator_list[0].lineno, iterator.lineno), max(total.end_lineno, iterator.end_lineno)
    return None



_REMAINDER = re.compile(r"\b(?:incomplete|partial|trailing|leftover|remainder)\b", re.I)
_GROUP = re.compile(r"\b(?:batch(?:es)?|chunks?|blocks?|windows?|groups?)\b", re.I)
_DISPOSITION = re.compile(r"\b(?:pad(?:s|ded|ding)?|omit(?:s|ted|ting)?|drop(?:s|ped|ping)?|"
                          r"discard\w*|retain\w*|truncat\w*|handl\w*|treat\w*)\b", re.I)


def batch_remainder_request(question, identifiers):
    """A named sequence owner and a question about its incomplete groups."""
    if len(identifiers) != 1:
        return None
    prose = operation_prose(question)
    if all(pattern.search(prose) for pattern in (_REMAINDER, _GROUP, _DISPOSITION)):
        return identifiers[0]
    return None


def batch_remainder_span(source, owner):
    """Verify the bound and actual emission of whole groups in one iterator."""
    _, stable, _ = bindings(source.tree, source.path)
    _, _, names = bindings(owner, source.path)
    if (owner not in source.tree.body or owner.name not in stable or owner.decorator_list
            or owner.keywords or names & {"__getattribute__", "__getattr__", "__setattr__"}):
        return None
    iterator = _method(owner, "__iter__", source)
    if iterator is None:
        return None
    body = iterator.body[int(ast.get_docstring(iterator) is not None):]
    if (len(body) != 2 or not isinstance(body[0], ast.Assign) or not isinstance(loop := body[1], ast.For)
            or loop.orelse or not _call(loop.iter, "range", 2)):
        return None
    bound = dotted(loop.iter.args[1]).removeprefix("self.")
    if any(replaced_method(source.tree, name, float("inf"), owner.name)
           for name in ("__iter__", bound)):
        return None
    return _batch_span(source, owner)

def _inequality(test, parameters):
    if (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.NotEq)
            and len(test.comparators) == 1 and dotted(test.left) in parameters
            and isinstance(value := test.comparators[0], ast.Constant)
            and type(value.value) is str and value.value):
        return dotted(test.left), value.value
    return None


def _guarded_returns(source):
    for name, node in direct_definitions(source.tree).items():
        if not isinstance(node, ast.FunctionDef) or node.decorator_list:
            continue
        stable = bindings(node, source.path)[1]
        params = {arg.arg for arg in node.args.args} & stable
        # Restrict to straight-line if branches. A preceding rejection makes
        # every following return in the same branch take the opposite mode.
        for block in (node.body, *(stmt.body for stmt in node.body if isinstance(stmt, ast.If))):
            for statement in block:
                if not isinstance(statement, ast.If) or statement.orelse:
                    continue
                end = statement.body[-1]
                if isinstance(end, ast.Return) and isinstance(end.value, ast.Call):
                    if guard := _inequality(statement.test, params):
                        yield name, guard, False, statement.lineno, end
                if len(statement.body) == 1 and isinstance(end, ast.Raise):
                    tests = [statement.test]
                    if isinstance(statement.test, ast.BoolOp) and isinstance(statement.test.op, ast.Or):
                        tests = statement.test.values
                    conditions = [g for test in tests if (g := _inequality(test, params))]
                    final = block[-1]
                    if len(conditions) == 1 and isinstance(final, ast.Return) and isinstance(final.value, ast.Call):
                        yield name, conditions[0], True, block[0].lineno, final


def _constructs(query, source, call, destination, owner):
    try:
        home, target = target_for_call(query, source, call, cite_bindings=False)
        if home.path == destination.path and target is owner:
            return ()
        if home.path != destination.path or not isinstance(target, ast.FunctionDef):
            return None
        final = target.body[-1]
        if not isinstance(final, ast.Return) or not isinstance(final.value, ast.Call):
            return None
        args = [*final.value.args, *(kw.value for kw in final.value.keywords)]
        for arg in args:
            if not isinstance(arg, ast.Name):
                continue
            constructor = assigned_value(target, arg.id, final.lineno, home.path)
            if isinstance(constructor, ast.Call):
                origin, definition = target_for_call(query, home, constructor, cite_bindings=False)
                if origin.path == destination.path and definition is owner:
                    return (home, target)
    except Stop:
        return None
    return None


def sequence_comparison(revision, subjects, scope, max_bytes):
    plans = [_PARTITION.fullmatch(subject) for subject in subjects]
    if not all(plans):
        return None
    labels = [_terms(plan["label"]) for plan in plans]
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        terms = sorted(min(labels, key=len))
        match = "name : (" + " OR ".join(f'"{term}"*' for term in terms) + ")"
        rows = ranked_candidates(db, params, match, 32, "definition", role="implementation",
                                 unique_symbols=True, include_body=False)
    rows = [row for row in rows if "." not in row[3] and any(label <= _terms(row[3]) for label in labels)]
    query = PreparedQuery(revision.config, revision.repo, revision.sha, scope, max_bytes, revision=revision)
    with query.batch_blobs():
        query.prepare(os.fsdecode(row[0]) for row in rows)
        group = _partition_group(query, rows, labels)
    if not group:
        return None
    for source, start, end, symbol, role in group:
        query.add(source, start, role, end)
        query.excerpts[-1].update(symbol=symbol, anchor_line=start)
    return query.finish(
        "source_evidence", "Committed partition implementations and the guarded callers that select them.",
        server_version=__version__, source_mode="committed_snapshot", retrieval_route="compound_source",
        link=None, runtime_verified=False, test_relationship_verified=False,
    )


def _partition_group(query, rows, labels):
    matches = []
    for raw_path, oid, _, name, *_ in rows:
        source = query.load(os.fsdecode(raw_path))
        if source is None or source.tree is None or source.entry.oid != oid:
            continue
        owner = direct_definitions(source.tree).get(name)
        stable = bindings(source.tree, source.path)[1]
        if (not isinstance(owner, ast.ClassDef) or owner not in source.tree.body
                or owner.decorator_list or owner.keywords or owner.name not in stable
                or len(owner.bases) != 1 or not isinstance(base := owner.bases[0], ast.Name)
                or base.id not in stable):
            continue
        own_terms = _terms(owner.name)
        sides = [i for i, label in enumerate(labels) if label <= own_terms]
        if len(sides) != 1 or not (stride := _stride_span(source, owner)):
            continue
        side, = sides
        with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
            paths = call_candidate_paths(db, params, owner.name, set())
        query.prepare(paths)
        for path in paths:
            caller = query.load(path)
            if caller is None or caller.tree is None:
                continue
            guarded = list(_guarded_returns(caller))
            for stride_name, mode, positive, begin, end in guarded:
                if positive or _constructs(query, caller, end.value, source, owner) != ():
                    continue
                for batch_name, other_mode, positive, batch_begin, batch_end in guarded:
                    if (not positive or mode != other_mode
                            or stride_name.rpartition(".")[0] != batch_name.rpartition(".")[0]):
                        continue
                    if not labels[1 - side] & _terms(mode[1]):
                        continue
                    for peer in source.tree.body:
                        if (not isinstance(peer, ast.ClassDef) or peer is owner or peer.decorator_list
                                or peer.keywords or peer.name not in stable
                                or len(peer.bases) != 1 or dotted(peer.bases[0]) != base.id
                                or not labels[1 - side] <= _terms(mode[1] + " " + peer.name)
                                or not (batch := _batch_span(source, peer))):
                            continue
                        wrapper = _constructs(query, caller, batch_end.value, source, peer)
                        if wrapper is None:
                            continue
                        implementations = [(source, *stride, owner.name, "implementation"),
                                           (source, *batch, peer.name, "implementation")]
                        group = [implementations[side], implementations[1 - side],
                                 (caller, begin, end.end_lineno, stride_name, "source_context"),
                                 (caller, batch_begin, batch_end.end_lineno, batch_name, "source_context")]
                        if wrapper:
                            home, fn = wrapper
                            group.append((home, fn.lineno, fn.end_lineno, fn.name, "source_context"))
                        matches.append(group)
                        if len(matches) > 1:
                            return None
    return matches[0] if matches else None
