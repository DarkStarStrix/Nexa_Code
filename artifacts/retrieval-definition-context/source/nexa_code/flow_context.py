"""Source navigation along a verified helper-to-consumer value binding."""

import ast
import re

from .extract import words
from .navigation import Stop, target_for_call
from .pairing import bindings, local_nodes


_TRACE = re.compile(
    r"\s*(?:trace|follow)\s+(?P<origin>[^;?]+?)\s+into\s+(?P<consumer>[^;?]+?)[.?!]?\s*$",
    re.I,
)
_CONTRAST = re.compile(
    r"\s+and\s+explain\s+how\s+(.+?)\s+differs?\s+from\s+(.+)$", re.I
)
_CONTEXT_WORDS = {
    "a",
    "an",
    "the",
    "of",
    "in",
    "and",
    "for",
    "stage",
    "input",
    "output",
    "creation",
    "generation",
    "building",
    "result",
    "text",
    "data",
    "value",
}


def concept_terms(phrase):
    """Normalize action nouns and their corresponding verb forms for matching."""
    terms = set()
    for word in set(words(phrase)) - _CONTEXT_WORDS:
        if len(word) > 7 and word.endswith("ation"):
            word = word[:-5]
        elif len(word) > 5 and word.endswith("ing"):
            word = word[:-3]
        terms.add(word)
    return terms


def directional_request(question):
    match = _TRACE.fullmatch(question)
    if not match:
        return None
    consumer = match["consumer"]
    contrast = _CONTRAST.search(consumer)
    arms = tuple(concept_terms(arm) for arm in contrast.groups()) if contrast else ()
    if contrast:
        consumer = consumer[: contrast.start()]
    if re.search(r"\band\s+(?:show|find|locate|trace|explain)\b", consumer, re.I):
        return None
    actions = {
        word
        for word in words(match["origin"])
        if len(word) > 6 and word.endswith(("ation", "ing", "ment"))
    }
    origin = (
        concept_terms(" ".join(actions)) if actions else concept_terms(match["origin"])
    )
    destination = concept_terms(consumer)
    return (origin, destination, arms) if origin and destination and all(arms) else None


def term_overlap(left, right):
    return any(
        a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))
        for a in left
        for b in right
    )


def contains_value(expression, names):
    if expression is None:
        return False
    for item in ast.walk(expression):
        if isinstance(item, ast.Lambda):
            return False
        if isinstance(item, ast.comprehension) and any(
            isinstance(t, ast.Name) and t.id in names for t in ast.walk(item.target)
        ):
            return False
    return any(
        isinstance(item, ast.Name)
        and isinstance(item.ctx, ast.Load)
        and item.id in names
        for item in ast.walk(expression)
    )


def flows_to_output(statements, names, stable):
    """Follow stable aliases and emitted values without entering nested callables."""
    names = set(names)
    for item in statements:
        if isinstance(item, (ast.Return, ast.Raise)):
            return isinstance(item, ast.Return) and contains_value(item.value, names)
        if isinstance(item, ast.Expr) and isinstance(
            item.value, (ast.Yield, ast.YieldFrom)
        ):
            if contains_value(item.value.value, names):
                return True
        if isinstance(item, ast.Assign) and len(item.targets) == 1:
            (target,) = item.targets
            if (
                isinstance(target, ast.Name)
                and target.id in stable
                and contains_value(item.value, names)
            ):
                names.add(target.id)
        if isinstance(item, ast.If) and any(
            flows_to_output(branch, names, stable)
            for branch in (item.body, item.orelse)
        ):
            return True
    return False


def contrast_context(source, consumer, requirements):
    if not requirements:
        return []

    def identifiers_in(statements):
        nodes = tuple(local_nodes(ast.Module(body=statements, type_ignores=[])))
        identifiers = {node.id for node in nodes if isinstance(node, ast.Name)}
        identifiers.update(
            node.attr for node in nodes if isinstance(node, ast.Attribute)
        )
        if any(isinstance(node, ast.Slice) for node in nodes):
            identifiers.add("slice")
        return identifiers

    def arm_matches(requirement, terms):
        return all(term_overlap({term}, terms) for term in requirement)

    for index, branch in enumerate(consumer.body):
        if not isinstance(branch, ast.If) or not any(
            isinstance(stmt, ast.Return) for stmt in branch.body
        ):
            continue
        alternative = [*branch.orelse, *consumer.body[index + 1 :]]
        if not alternative:
            continue
        first, second = (
            concept_terms(" ".join(identifiers_in(region)))
            for region in (branch.body, alternative)
        )
        if any(
            arm_matches(requirements[0], left) and arm_matches(requirements[1], right)
            for left, right in ((first, second), (second, first))
        ):
            break
    else:
        return None
    identifiers = identifiers_in(consumer.body)

    _, module_stable, _ = bindings(source.tree, source.path)
    _, _, local = bindings(consumer, source.path)
    result = []
    for stmt in source.tree.body:
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            continue
        (target,) = stmt.targets
        if (
            isinstance(target, ast.Name)
            and target.id.isupper()
            and target.id in identifiers
            and target.id in module_stable - local
            and isinstance(stmt.value, ast.Constant)
            and any(
                term_overlap(concept_terms(target.id), group) for group in requirements
            )
        ):
            result.append((target.id, source, stmt))
    return result


def directional_group(query, source, consumer, qualified_name, plan):
    origin, destination, contrast = plan
    if not term_overlap(concept_terms(qualified_name), destination):
        return []
    _, stable, _ = bindings(consumer, source.path)
    matches = []
    for index, statement in enumerate(consumer.body):
        if isinstance(statement, (ast.Return, ast.Raise)):
            break
        if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
            continue
        (target,) = statement.targets
        if not (
            isinstance(target, ast.Name)
            and target.id in stable
            and isinstance(statement.value, ast.Call)
        ):
            continue
        if not flows_to_output(consumer.body[index + 1 :], {target.id}, stable):
            continue
        try:
            helper_source, helper = target_for_call(
                query, source, statement.value, cite_bindings=False
            )
        except Stop:
            continue
        if (
            not isinstance(helper, (ast.FunctionDef, ast.AsyncFunctionDef))
            or helper is consumer
        ):
            continue
        if term_overlap(concept_terms(helper.name), origin):
            matches.append((helper.name, helper_source, helper))
    context = (
        contrast_context(source, consumer, contrast) if len(matches) == 1 else None
    )
    return (
        [(qualified_name, source, consumer), *matches, *context]
        if context is not None
        else []
    )
