"""Bound source evidence for transformations of a scoped function's return."""

import ast
import re

from .extract import direct_definitions
from .pairing import bindings, dotted


def scoped_return_request(question):
    prefix = re.match(r"\s*in\s+`(?P<name>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)`\s*,\s*", question, re.I)
    if not prefix:
        return None
    text = question[prefix.end():]
    if re.search(r"\b(?:not|never|without)\b", text, re.I):
        return None
    suffix = re.fullmatch(
        r"\s*(?:which|what|show|find|locate)\s+(?:[\w-]+\s+){0,9}"
        r"append(?:s|ing)?\s+(?P<quote>`?)(?P<suffix>\.[A-Za-z0-9_-]{1,24})(?P=quote)\s+to\s+"
        r"(?:(?:the|its)\s+)?(?:file\s+|path\s+)?name[.?!,]?\s*",
        text, re.I,
    )
    if suffix:
        return prefix["name"], "path_suffix", suffix["suffix"]
    timestamp = re.fullmatch(
        r"\s*(?:which|what|show|find|locate)\s+(?:the\s+)?UTC\s+timestamp\s+(?:helper|function)\s+"
        r"(?:belongs to\s+(?P<module>\w+)\s+and\s+|that\s+)?"
        r"(?:remove[sd]?|clear[sd]?|strips?)\s+(?:the\s+)?microseconds[.?!]?\s*",
        text, re.I,
    )
    if timestamp:
        return prefix["name"], "utc_precision", timestamp["module"] or ""
    return None


def _path_suffix(source, function, expr, expected, imports, locally_bound, stable):
    if (not isinstance(expr, ast.Call) or not isinstance(expr.func, ast.Attribute)
            or expr.func.attr != "with_name" or len(expr.args) != 1 or expr.keywords):
        return []
    operand = dotted(expr.func.value)
    parameters = function.args.posonlyargs + function.args.args + function.args.kwonlyargs
    if not any(arg.arg == operand and arg.arg in stable
               and _imported(arg.annotation, imports) == "pathlib.Path" for arg in parameters):
        return []
    name = operand + ".name"
    rendered = expr.args[0]
    if (isinstance(rendered, ast.JoinedStr) and len(rendered.values) == 2
            and isinstance(base := rendered.values[0], ast.FormattedValue) and dotted(base.value) == name
            and base.conversion == -1 and base.format_spec is None):
        suffix = rendered.values[1]
        if isinstance(suffix, ast.FormattedValue):
            if suffix.conversion != -1 or suffix.format_spec is not None:
                return []
            suffix = suffix.value
    elif isinstance(rendered, ast.BinOp) and isinstance(rendered.op, ast.Add) and dotted(rendered.left) == name:
        suffix = rendered.right
    else:
        return []
    if isinstance(suffix, ast.Constant) and suffix.value == expected:
        return [(function.name, source, function)]
    if not isinstance(suffix, ast.Name) or suffix.id in locally_bound:
        return []
    if suffix.id not in bindings(source.tree, source.path)[1]:
        return []
    for statement in source.tree.body:
        if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and dotted(statement.targets[0]) == suffix.id
                and isinstance(statement.value, ast.Constant) and statement.value.value == expected):
            return [(function.name, source, function), (suffix.id, source, statement)]
    return []


def _imported(node, imports):
    head, dot, rest = dotted(node).partition(".")
    return imports[head] + dot + rest if head in imports else ""


def _isoformat_input(node):
    if (isinstance(node, ast.Call) and not node.args and not node.keywords
            and isinstance(node.func, ast.Attribute) and node.func.attr == "isoformat"):
        return node.func.value
    return None


def utc_value(node, imported_target, *, allow_isoformat=True):
    if allow_isoformat and (original := _isoformat_input(node)) is not None:
        node = original
    if not isinstance(node, ast.Call) or imported_target(node.func) != "datetime.datetime.now":
        return False
    zone = node.args[0] if len(node.args) == 1 and not node.keywords else None
    if not node.args and len(node.keywords) == 1 and node.keywords[0].arg == "tz":
        zone = node.keywords[0].value
    return imported_target(zone) in {"datetime.timezone.utc", "datetime.UTC"}


def _utc_precision(expr, imports):
    normalized = False
    if (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute)
            and expr.func.attr == "replace" and not expr.keywords and len(expr.args) == 2
            and all(isinstance(arg, ast.Constant) for arg in expr.args)
            and [arg.value for arg in expr.args] == ["+00:00", "Z"]):
        expr = expr.func.value
        normalized = True
    if (original := _isoformat_input(expr)) is not None:
        expr = original
    elif normalized:
        return False
    if (not isinstance(expr, ast.Call) or expr.args or len(expr.keywords) != 1
            or not isinstance(expr.func, ast.Attribute) or expr.func.attr != "replace"):
        return False
    keyword, = expr.keywords
    return (keyword.arg == "microsecond" and isinstance(keyword.value, ast.Constant)
            and type(keyword.value.value) is int and keyword.value.value == 0
            and utc_value(expr.func.value, lambda node: _imported(node, imports), allow_isoformat=False))


def scoped_return_group(query, path, plan):
    name, kind, value = plan
    source = query.load(path)
    if not source or not source.tree:
        return []
    function = direct_definitions(source.tree).get(name)
    imports, module_stable, _ = bindings(source.tree, source.path)
    if (not isinstance(function, ast.FunctionDef) or function not in source.tree.body
            or function.name not in module_stable or function.decorator_list):
        return []
    body = function.body[int(ast.get_docstring(function) is not None):]
    if len(body) != 1 or not isinstance(body[0], ast.Return):
        return []
    _, stable, local_names = bindings(function, source.path)
    if kind == "path_suffix":
        return _path_suffix(source, function, body[0].value, value, imports, local_names, stable)
    usable_imports = {name: target for name, target in imports.items() if name not in local_names}
    if (not value or source.path.stem.lower() == value.lower()) and _utc_precision(body[0].value, usable_imports):
        return [(name, source, function)]
    return []


_RETURNED_VALUE = re.compile(
    r"\s*(?:which|what)\s+(?:(?:function|method|helper|routine|code)\s+)?"
    r"returns?\s+(?P<value>[^,;?.]+?)(?:\s+for\s+(?P<scope>[^,;?.]+))?[?.]?\s*",
    re.I,
)


def returned_value_request(question, terms):
    """Separate a requested result from the subject that locates its owner."""
    if re.search(r"\b(?:and|or|when|if|unless|not|without|before|after)\b", question, re.I):
        return ()
    match = _RETURNED_VALUE.fullmatch(question)
    if not match:
        return ()
    value = frozenset(terms(match["value"]))
    scope = frozenset(terms(match["scope"])) if match["scope"] else frozenset()
    return (value, scope) if len(value) >= 2 and (match["scope"] is None or scope) else ()


def returned_value_terms(node, tokenize):
    """Follow simple local assignments to the value that leaves the function."""
    names = {}
    for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
        names[argument.arg] = frozenset(tokenize(argument.arg))

    def value(expression):
        if isinstance(expression, ast.Name):
            return names.get(expression.id, frozenset())
        if isinstance(expression, ast.Attribute):
            return frozenset(tokenize(dotted(expression)))
        if isinstance(expression, ast.Call):
            return frozenset(tokenize(dotted(expression.func)))
        if isinstance(expression, ast.Dict):
            return frozenset().union(*(
                tokenize(key.value) for key in expression.keys
                if isinstance(key, ast.Constant) and isinstance(key.value, str)
            ))
        return frozenset()

    for statement in node.body[int(ast.get_docstring(node) is not None):]:
        if isinstance(statement, ast.Return):
            return value(statement.value)
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target, = statement.targets
        elif isinstance(statement, ast.AnnAssign):
            target = statement.target
        else:
            break
        if not isinstance(target, ast.Name):
            break
        names[target.id] = value(statement.value)
    return frozenset()


def returned_value_group(ranked, plan, tokenize, title_terms, path_terms):
    """Choose a unique, bound definition that returns the requested result."""
    requested, scope = plan
    witnesses = []
    for (path, name), (_, source, node, subject, _) in ranked:
        if not requested <= subject or not scope <= title_terms(name) | path_terms(path):
            continue
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or node.decorator_list:
            continue
        if not requested <= returned_value_terms(node, tokenize):
            continue
        owner_name = name.rpartition(".")[0]
        owner = direct_definitions(source.tree).get(owner_name) if owner_name else source.tree
        if not isinstance(owner, (ast.Module, ast.ClassDef)) or node not in owner.body:
            continue
        if node.name not in bindings(owner, source.path)[1]:
            continue
        if owner_name and (owner not in source.tree.body or owner.name not in bindings(source.tree, source.path)[1]):
            continue
        witnesses.append((name, source, node))
        if len(witnesses) > 1:
            return ()
    return tuple(witnesses)
