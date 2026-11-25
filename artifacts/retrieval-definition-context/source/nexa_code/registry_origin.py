"""Follow registry entries from a committed constructor into an importing loader."""

import ast
import re

from .extract import words
from .navigation import Stop, imported, symbol_origin
from .pairing import bindings, dotted, local_nodes
from .receivers import replaced_method


_REQUEST = re.compile(
    r"\s*how\s+does\s+`?(?P<package>[A-Za-z_]\w*(?:\.\w+)*)`?\s+"
    r"(?:load|import|populate)\s+(?P<subject>[^;,?]+?),?\s+and\s+where\s+"
    r"(?:are|were)\s+(?:(?:the|those|these)\s+)?(?:[\w-]+\s+){0,4}(?:names|entries|keys)\s+"
    r"(?:(?:initially|originally|first)\s+)?(?:declared|defined|registered)[.?!]?\s*$",
    re.I,
)


def registry_origin_request(question):
    match = _REQUEST.fullmatch(question)
    if not match:
        return None
    terms = set(words(match["subject"])) - {
        "the",
        "old",
        "legacy",
        "original",
        "names",
        "name",
    }
    return (match["package"], terms) if terms else None


def assigned_call(statement):
    if (
        isinstance(statement, ast.Assign)
        and len(statement.targets) == 1
        and isinstance(statement.targets[0], ast.Name)
        and isinstance(statement.value, ast.Call)
        and not statement.value.args
        and not statement.value.keywords
    ):
        return statement.targets[0].id, statement.value
    return None, None


def transfer_binding(source, loader):
    """Return the imported registry, map field and name-enumeration method."""
    body = loader.body[int(ast.get_docstring(loader) is not None) :]
    while body and isinstance(body[0], (ast.Import, ast.ImportFrom)):
        body = body[1:]
    if (
        len(body) != 3
        or not isinstance(body[1], ast.For)
        or not isinstance(body[2], ast.Return)
    ):
        return None
    receiver, constructor = assigned_call(body[0])
    loop = body[1]
    if (
        not receiver
        or not dotted(constructor.func)
        or dotted(body[2].value) != receiver
        or not isinstance(loop.target, ast.Name)
        or loop.orelse
        or len(loop.body) != 1
        or not isinstance(loop.iter, ast.Call)
        or loop.iter.args
        or loop.iter.keywords
        or not isinstance(loop.iter.func, ast.Attribute)
        or not isinstance(loop.iter.func.value, ast.Name)
    ):
        return None
    origin, key = loop.iter.func.value.id, loop.target.id
    _, stable, _ = bindings(loader, source.path)
    if len({receiver, origin, key}) != 3 or not {receiver, key} <= stable:
        return None
    (stmt,) = loop.body
    if (
        not isinstance(stmt, ast.Expr)
        or not isinstance(write := stmt.value, ast.Call)
        or dotted(write.func) != receiver + ".register"
        or len(write.args) != 2
        or write.keywords
    ):
        return None
    name, value = write.args
    if (
        dotted(name) != key
        or not isinstance(value, ast.Subscript)
        or dotted(value.slice) != key
        or not isinstance(value.value, ast.Attribute)
        or dotted(value.value.value) != origin
    ):
        return None
    return origin, value.value.attr, loop.iter.func.attr, loop.lineno


def constructor_rows(source, symbol, field, enumerator):
    """Verify an unambiguous instance, literal entry table and same-map enumerator."""
    _, stable, module_names = bindings(source.tree, source.path)
    if symbol not in stable:
        return []
    bind = next(
        (stmt for stmt in source.tree.body if assigned_call(stmt)[0] == symbol), None
    )
    if bind is None:
        return []
    _, initializer = assigned_call(bind)
    name = dotted(initializer.func)
    cls = next(
        (
            node
            for node in source.tree.body
            if isinstance(node, ast.ClassDef) and node.name == name
        ),
        None,
    )
    if (
        cls is None
        or cls.bases
        or cls.keywords
        or cls.decorator_list
        or cls.end_lineno >= bind.lineno
        or name not in stable
        or any(
            replaced_method(source.tree, method, float("inf"), name)
            for method in ("__init__", enumerator)
        )
    ):
        return []
    _, methods_stable, class_names = bindings(cls, source.path)
    if (
        not {"__init__", enumerator} <= methods_stable
        or {"__new__", "__getattr__", "__getattribute__"} & class_names
    ):
        return []
    if any(
        isinstance(node, ast.Attribute)
        and isinstance(node.ctx, (ast.Store, ast.Del))
        and dotted(node.value) == symbol
        for node in local_nodes(source.tree)
    ):
        return []
    methods = {
        node.name: node
        for node in cls.body
        if isinstance(node, ast.FunctionDef) and not node.decorator_list
    }
    init, keys = methods.get("__init__"), methods.get(enumerator)
    if (
        not init
        or not keys
        or not init.args.args
        or not keys.args.args
        or len(keys.body) != 1
    ):
        return []
    init_body = init.body[int(ast.get_docstring(init) is not None) :]
    if len(init_body) != 1:
        return []
    (stored,) = init_body
    if isinstance(stored, ast.AnnAssign):
        target = stored.target
    elif isinstance(stored, ast.Assign) and len(stored.targets) == 1:
        (target,) = stored.targets
    else:
        return []
    if dotted(target) != init.args.args[0].arg + "." + field or not isinstance(
        stored.value, ast.Dict
    ):
        return []
    table = stored.value
    if not table.keys or not all(
        isinstance(key, ast.Constant) and type(key.value) is str for key in table.keys
    ):
        return []
    if len({key.value for key in table.keys}) != len(table.keys):
        return []
    functions = {
        node.name
        for node in source.tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in stable
        and node.end_lineno < bind.lineno
        and not node.decorator_list
    }
    if not all(
        isinstance(value, ast.Name) and value.id in functions for value in table.values
    ):
        return []
    (returned,) = keys.body
    if (
        not isinstance(returned, ast.Return)
        or not isinstance(call := returned.value, ast.Call)
        or call.keywords
    ):
        return []
    access = keys.args.args[0].arg + "." + field
    _, _, key_names = bindings(keys, source.path)
    method = dotted(call.func)
    direct = method == access + ".keys" and not call.args
    listed = (
        method in {"list", "sorted", "tuple"} - module_names - key_names
        and len(call.args) == 1
        and dotted(call.args[0]) == access
    )
    if not (direct or listed):
        return []
    return [
        (name + ".__init__", source, init),
        (symbol, source, bind),
        (name + "." + enumerator, source, keys),
    ]


def registry_origin_group(query, source, loader, qualified):
    binding = transfer_binding(source, loader)
    if not binding:
        return []
    name, field, enumerator, line = binding
    try:
        target, _ = imported(source, loader, name)
        if not target:
            return []
        origin, symbol = symbol_origin(
            query, source, loader, name, use_line=line, cite_imports=False
        )
    except Stop:
        return []
    table = constructor_rows(origin, symbol, field, enumerator)
    return [(qualified, source, loader), *table] if table else []
