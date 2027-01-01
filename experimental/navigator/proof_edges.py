"""Review specific Python citation boundaries without changing the cited lines."""

import ast
import re

from experimental.decision_context import _merge


def _edges(tree, spans, cited, visible, terms, check_time):
    starts = {a: i for i, a, _ in spans}
    ends = {b: i for i, _, b in spans}
    for count, node in enumerate(ast.walk(tree)):
        if not count % 256:
            check_time()
        # Only bind direct statements. A nested handler or function can own
        # a different failure path inside the same outer source range.
        if isinstance(node, ast.ExceptHandler) and node.lineno not in cited:
            for item in node.body:
                if item.lineno in cited:
                    yield cited[item.lineno], "exception_handler", node.lineno
                    break
        if not isinstance(node, ast.stmt):
            continue
        a, b = node.lineno, node.end_lineno
        if isinstance(node, ast.ClassDef) and a not in cited:
            for item in node.body:
                if isinstance(item, ast.AnnAssign) and item.lineno in cited:
                    yield cited[item.lineno], "field_owner", a
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.Return)) and a < b:
            # An element alone does not identify the variable being assigned.
            if a not in cited and not isinstance(node, ast.Return):
                for start, i in starts.items():
                    if a < start <= b:
                        yield i, "enclosing_assignment", a
            # Match only literals already shown to the agent in the same
            # statement. Never use a proposed claim to probe hidden values.
            if node.value and isinstance(
                node.value, (ast.Dict, ast.Set, ast.List, ast.Tuple)
            ):
                members = (
                    node.value.keys
                    if isinstance(node.value, ast.Dict)
                    else node.value.elts
                )
                partial = next((i for i, lo, hi in spans if lo <= b and hi >= a), None)
                if partial is not None:
                    for member in members:
                        if (
                            isinstance(member, ast.Constant)
                            and isinstance(member.value, str)
                            and member.end_lineno == member.lineno
                            and member.lineno in visible
                            and member.lineno not in cited
                            and member.value.casefold() in terms
                        ):
                            yield partial, "named_literal", member.lineno
        if isinstance(node, (ast.If, ast.For, ast.While, ast.With)):
            first = node.body[0].lineno
            if first - 1 in ends and first not in cited and first > a:
                yield ends[first - 1], "branch_body", first
        previous = ends.get(a - 1)
        if previous is None or a in cited:
            continue
        if isinstance(node, ast.Raise):
            yield previous, "raise", a
        elif (
            isinstance(node, ast.Return)
            and isinstance(node.value, ast.Name)
            and node.value.lineno in visible
            and node.value.id.casefold() in terms
        ):
            yield previous, "return", a
        elif a + 1 in starts or a + 2 in starts:
            if isinstance(node, (ast.If, ast.Expr, ast.Return)):
                yield previous, "between_ranges", a


def review_boundaries(session, citations, claim):
    """Each lead references a returned citation by zero-based index, never a new path."""
    opened = {}
    _merge(opened, session.opened_rows, session.scope)
    groups = {}
    for i, (path, a, b) in enumerate(citations):
        if path.endswith(".py"):
            groups.setdefault(path, []).append((i, a, b))
    terms = set(re.findall(r"(?<!\w)\.?\w{3,}", claim.casefold()))
    leads = {}
    unavailable = []
    for path, spans in groups.items():
        session.check_time()
        src = session.q.origin(path, spans[0][1], python=False)
        if src.tree is None:
            unavailable.append(spans[0][0])
            continue
        cited = {n: i for i, a, b in spans for n in range(a, b + 1)}
        visible = {n for p, n in opened if p == path}
        for i, kind, line in _edges(
            src.tree, spans, cited, visible, terms, session.check_time
        ):
            leads.setdefault(
                (path, line),
                dict(citation=i, reason=kind, line=line, opened=line in visible),
            )
            if len(leads) > 4:
                break
        if len(leads) > 4:
            break
    return dict(
        leads=list(leads.values())[:4], truncated=len(leads) > 4, unparsed=unavailable
    )
