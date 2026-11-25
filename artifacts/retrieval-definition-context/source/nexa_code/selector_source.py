"""Find source branches that jointly handle named alternatives and conditions."""

import ast
import re

from .extract import words
from .pairing import dotted, local_nodes


_PAIRED_OPTIONS = re.compile(
    r"\b(?:absent|missing)\s+(?P<input>[\w -]+?)\s+(?:treated|handled)\s+for\s+"
    r"`?(?P<first>\w+)`?\s+and\s+`?(?P<second>\w+)`?\s*,\s*"
    r"and\s+what\s+happens\s+(?:if|when)\s+(?:the\s+)?(?P<guard>[\w -]+?)"
    r"\s+is\s+(?P<number>zero|\d+)[.?!]?\s*$",
    re.I,
)


def selector_request(question):
    if match := _PAIRED_OPTIONS.search(question):
        keys = {match["first"], match["second"]}
        if len(keys) == 2:
            return keys, set(words(match["input"])), set(words(match["guard"])), int(
                0 if match["number"].lower() == "zero" else match["number"]
            )
    return None


def _members(test):
    if (isinstance(test, ast.Compare) and len(test.ops) == 1
            and isinstance(test.ops[0], ast.In)
            and isinstance(values := test.comparators[0], (ast.Tuple, ast.List, ast.Set))
            and all(isinstance(v, ast.Constant) and type(v.value) is str for v in values.elts)):
        return {value.value for value in values.elts}
    return set()


def _names(expression):
    return {word for node in ast.walk(expression)
            if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load)
            for word in words(dotted(node))}


def _references(expression):
    return {node.id for node in ast.walk(expression)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}


def _null_default(item, input_terms):
    if not isinstance(item, ast.IfExp):
        return False
    test = item.test
    if (not isinstance(test, ast.Compare) or len(test.ops) != 1
            or not isinstance(test.comparators[0], ast.Constant)
            or test.comparators[0].value is not None or not input_terms <= _names(test.left)):
        return False
    original, default = (item.body, item.orelse) if isinstance(test.ops[0], ast.IsNot) else (item.orelse, item.body)
    return (isinstance(test.ops[0], (ast.Is, ast.IsNot)) and dotted(original)
            and dotted(original) == dotted(test.left)
            and isinstance(default, ast.Constant) and default.value is not None)


def _has_conditions(branch, inputs, guard, number):
    aliases = {}
    defaulted = set()
    for stmt in branch.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            terms = _names(stmt.value)
            references = _references(stmt.value)
            for ref in references:
                terms.update(aliases.get(ref, ()))
            name = stmt.targets[0].id
            aliases[name] = terms
            if (references & defaulted
                    or any(_null_default(node, inputs) for node in ast.walk(stmt.value))):
                defaulted.add(name)
            else:
                defaulted.discard(name)
        if not isinstance(stmt, ast.If):
            continue
        test = stmt.test
        if (not isinstance(test, ast.Compare) or len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq)
                or not isinstance(test.comparators[0], ast.Constant)
                or type(test.comparators[0].value) not in {int, float}
                or test.comparators[0].value != number):
            continue
        terms = _names(test.left)
        references = _references(test.left)
        if not (references & defaulted):
            continue
        for ref in references:
            terms.update(aliases.get(ref, ()))
        if guard <= terms and any(isinstance(item, (ast.Raise, ast.Return)) for item in stmt.body):
            return True
    return False


def shared_selector(node, plan):
    keys, inputs, guard, number = plan
    return any(
        isinstance(branch, ast.If) and keys <= _members(branch.test)
        and _has_conditions(branch, inputs, guard, number)
        for branch in local_nodes(node)
    )
