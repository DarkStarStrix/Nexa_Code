"""Locate caller-facing exception outcomes in committed source."""

import ast
import builtins
import re

from .pairing import bindings, local_nodes


_FAILURE_CONDITION = re.compile(r"\b(?:when|if|after)\s+(?P<condition>[^,;:?!]+)[,;:]", re.I)
_CALLER_OUTCOME = re.compile(
    r"\b(?:receiv\w*|propagat\w*|escap\w*|re-?rais\w*|reach\w*)\b|\b(?:caller|directly)\b",
    re.I,
)


def exception_subject(question, request):
    """Keep the failed operation as the subject of a caller-outcome request."""
    condition = _FAILURE_CONDITION.search(question)
    if not condition:
        return {}
    outcome = question[condition.end():]
    if not re.search(r"\bexceptions?\b", outcome, re.I) or not _CALLER_OUTCOME.search(outcome):
        return {}
    prose = condition["condition"]
    if not re.search(r"\b(?:fail\w*|exhaust\w*|raises?|errors?)\b", prose, re.I):
        return {}
    _, _, topics, _ = request(prose)
    subjects = {term: {term} for term in topics if not term.startswith(("fail", "exhaust")) and term != "all"}
    # Preserve both readings of an ambiguous plural. This is query-only and
    # does not alter tokenization of previously built indexes.
    for word in re.findall(r"\b([a-z]{2,})ies\b", prose.lower()):
        if word + "ie" in subjects:
            subjects[word + "ie"].add(word + "y")
    return subjects


def _handler_raises(body, guards=()):
    for stmt in body:
        if isinstance(stmt, ast.Raise):
            yield stmt, guards
            break
        if isinstance(stmt, ast.If):
            test = ast.dump(stmt.test)
            yield from _handler_raises(stmt.body, (*guards, (test, True)))
            yield from _handler_raises(stmt.orelse, (*guards, (test, False)))
        if isinstance(stmt, (ast.Return, ast.Break, ast.Continue)):
            break


def _caller_handlers(body):
    """Yield handlers whose raises do not cross an unverified suppression boundary."""
    for stmt in body:
        if isinstance(stmt, ast.Try):
            if not stmt.finalbody:
                yield from stmt.handlers
                # A try's handlers cannot catch an exception from its else.
                yield from _caller_handlers(stmt.orelse)
        elif isinstance(stmt, (ast.If, ast.For, ast.AsyncFor, ast.While)):
            yield from _caller_handlers(stmt.body)
            yield from _caller_handlers(stmt.orelse)
        if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            break


def exception_outcome(source, node):
    """Recognize a re-raise or an explicitly chained local exception wrapper."""
    if node.decorator_list:
        return None
    if any(isinstance(item, (ast.Try, ast.TryStar)) and item.finalbody for item in local_nodes(node)):
        return None
    handlers = tuple(_caller_handlers(node.body))
    if not handlers:
        return None
    _, stable, bound = bindings(node, source.path)
    outcomes = []
    for handler in handlers:
        caught = handler.name
        if not caught or caught not in stable:
            continue
        for raised, guards in _handler_raises(handler.body):
            exc = raised.exc
            if raised.cause is None and (exc is None or isinstance(exc, ast.Name) and exc.id == caught):
                outcomes.append((None, handler, raised, guards))
            elif (isinstance(exc, ast.Call) and isinstance(exc.func, ast.Name)
                  and exc.func.id not in bound and isinstance(raised.cause, ast.Name)
                  and raised.cause.id == caught):
                _, module_stable, module_bound = bindings(source.tree, source.path)
                wrapper = next((cls for cls in source.tree.body
                                if isinstance(cls, ast.ClassDef) and cls.name == exc.func.id
                                and cls.lineno < node.lineno and not cls.decorator_list
                                and cls.name in module_stable), None)
                if (wrapper and not wrapper.keywords and len(wrapper.bases) == 1
                        and isinstance(base := wrapper.bases[0], ast.Name) and base.id not in module_bound
                        and isinstance(base_type := getattr(builtins, base.id, None), type)
                        and issubclass(base_type, BaseException)):
                    outcomes.append((wrapper, handler, raised, guards))
                else:
                    return None
            else:
                return None
    return outcomes[0] if len(outcomes) == 1 else None


def same_outcome(left, right):
    """Allow equivalent synchronous and asynchronous branches in one module."""
    wrapper, handler, raised, guards = left
    other_wrapper, other_handler, other_raised, other_guards = right
    return (wrapper is other_wrapper and guards == other_guards
            and (handler.type is other_handler.type or (
                handler.type is not None and other_handler.type is not None
                and ast.dump(handler.type) == ast.dump(other_handler.type)))
            and ast.dump(raised) == ast.dump(other_raised))
