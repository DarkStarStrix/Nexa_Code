"""Static navigation for removal guarded by the item's reference state."""

import ast
import re

from .extract import words
from .pairing import dotted, local_nodes


_REMOVAL = re.compile(
    r"\b(?:garbage[- ]collect(?:ion|ing)?|prun(?:e|ing)|delet(?:e|ing|ion)|remov(?:e|ing|al))\b",
    re.I,
)
_LIVENESS = re.compile(
    r"\b(?:unreferenced|orphan(?:ed|s)?|unreachable|reference[- ]free|"
    r"no\s+(?:\w+\s+){0,2}references?\b|no\s+longer\s+referenced|"
    r"without\s+(?:any\s+)?references?)\b",
    re.I,
)
_REFERENCE_TERMS = {"ref", "reference", "referenced", "live", "reachable", "retained"}


def liveness_removal_request(question):
    """Return the subject prose after consuming the explicit operation phrases."""
    if _REMOVAL.search(question) and _LIVENESS.search(question):
        return _LIVENESS.sub(" ", _REMOVAL.sub(" ", question))
    return None


def reference_container(node):
    name = dotted(node).rsplit(".", 1)[-1]
    return bool(set(words(name)) & _REFERENCE_TERMS)


def removal_guard(test):
    """Return the item and the branch in which it has no live reference."""
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return "", False
    (value,) = test.comparators
    (operator,) = test.ops
    if isinstance(operator, (ast.In, ast.NotIn)) and reference_container(value):
        return dotted(test.left), isinstance(operator, ast.NotIn)
    if (
        isinstance(operator, (ast.Eq, ast.NotEq))
        and isinstance(test.left, ast.Subscript)
        and reference_container(test.left.value)
        and isinstance(value, ast.Constant)
        and type(value.value) is int
        and value.value == 0
    ):
        return dotted(test.left.slice), isinstance(operator, ast.Eq)
    return "", False


def removes_item(stmt, item):
    """Require an executable removal of the guarded item, never a name match."""
    if isinstance(stmt, ast.Delete):
        return any(
            isinstance(target, ast.Subscript)
            and not reference_container(target.value)
            and dotted(target.slice) == item
            for target in stmt.targets
        )
    if not isinstance(stmt, ast.Expr) or not isinstance(call := stmt.value, ast.Call):
        return False
    if not isinstance(call.func, ast.Attribute):
        return False
    receiver = dotted(call.func.value)
    if call.func.attr == "unlink" and not call.args:
        return receiver in {item, item.removesuffix(".name"), item.removesuffix(".key")}
    if not reference_container(call.func.value) and call.func.attr in {
        "unlink",
        "remove",
        "delete",
        "rmtree",
        "pop",
        "discard",
    }:
        return bool(call.args and dotted(call.args[0]) == item)
    return False


def guarded_removal(node):
    """Recognize direct guarded deletion and a live-item skip in the same loop."""
    for branch in local_nodes(node):
        if isinstance(branch, ast.If):
            item, absent = removal_guard(branch.test)
            relevant = branch.body if absent else branch.orelse
            if item and relevant and removes_item(relevant[0], item):
                return True
        if isinstance(branch, (ast.For, ast.While)):
            for guard, action in zip(branch.body, branch.body[1:]):
                if (
                    not isinstance(guard, ast.If)
                    or guard.orelse
                    or len(guard.body) != 1
                ):
                    continue
                item, absent = removal_guard(guard.test)
                if (
                    item
                    and not absent
                    and isinstance(guard.body[0], ast.Continue)
                    and removes_item(action, item)
                ):
                    return True
    return False
