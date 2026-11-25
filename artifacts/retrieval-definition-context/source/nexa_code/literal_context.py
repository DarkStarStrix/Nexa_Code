"""Select committed initializers that feed the returned value of a bound helper."""

import ast

from .flow_context import contains_value, flows_to_output
from .navigation import Stop, symbol_origin
from .pairing import bindings, dotted, local_nodes


def literal_initializer(value, source):
    if isinstance(value, ast.Constant):
        return True
    if isinstance(value, (ast.Tuple, ast.List, ast.Set)):
        return len(value.elts) <= 32 and all(
            isinstance(item, ast.Constant) for item in value.elts
        )
    if isinstance(value, ast.Dict):
        return len(value.keys) <= 32 and all(
            isinstance(item, ast.Constant) for item in (*value.keys, *value.values)
        )
    if (
        not isinstance(value, ast.Call)
        or value.keywords
        or len(value.args) not in (1, 2)
    ):
        return False
    imports, _, _ = bindings(source.tree, source.path)
    head, separator, member = dotted(value.func).partition(".")
    if imports.get(head, "") + separator + member != "re.compile":
        return False
    pattern, *flags = value.args
    if not isinstance(pattern, ast.Constant) or type(pattern.value) not in (str, bytes):
        return False
    if not flags:
        return True
    flag = flags[0]
    if isinstance(flag, ast.Constant):
        return type(flag.value) is int
    module, separator, constant = dotted(flag).partition(".")
    return imports.get(module) == "re" and bool(separator) and constant.isupper()


def module_initializer(source, name):
    _, stable, _ = bindings(source.tree, source.path)
    if name not in stable:
        return None
    for stmt in source.tree.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
        elif isinstance(stmt, ast.AnnAssign):
            target = stmt.target
        else:
            continue
        if (
            isinstance(target, ast.Name)
            and target.id == name
            and literal_initializer(stmt.value, source)
        ):
            return stmt
    return None


def influences_result(node, name, stable):
    names = {name}
    if flows_to_output(node.body, names, stable):
        return True
    return any(
        isinstance(item, ast.If)
        and contains_value(item.test, names)
        and any(
            isinstance(exit, (ast.Return, ast.Raise))
            for exit in (*item.body, *item.orelse)
        )
        for item in local_nodes(node)
    )


def helper_initializers(query, helpers):
    """Cite each scoped module declaration at most once."""
    found = {}
    for _, source, node in helpers:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        _, stable, _ = bindings(node, source.path)
        uses = {}
        for item in local_nodes(node):
            if (
                isinstance(item, ast.Name)
                and isinstance(item.ctx, ast.Load)
                and item.id.isupper()
            ):
                uses.setdefault(item.id, item.lineno)
        if len(uses) > 16:
            continue
        for name, line in uses.items():
            if not influences_result(node, name, stable):
                continue
            try:
                origin, symbol = symbol_origin(
                    query, source, node, name, use_line=line, cite_imports=False
                )
            except Stop:
                continue
            if stmt := module_initializer(origin, symbol):
                found.setdefault((origin.path, symbol), (symbol, origin, stmt))
                if len(found) == 6:
                    return list(found.values())
    return list(found.values())
