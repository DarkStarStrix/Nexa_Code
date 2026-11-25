"""Verify the framing, handoff and content checks of a batch blob reader."""
import ast
import os

from .extract import direct_definitions, words
from .navigation import Stop, owner_at, static_target, target_for_call
from .pairing import bindings, dotted, local_nodes
from .receivers import replaced_method
from .retrieval import ranked_candidates, revision_snapshot


def blob_validation_request(question):
    terms = set(words(question))
    return ({"git", "batch", "blob", "header", "length", "binary"} <= terms
            and bool({"hash", "digest", "checksum"} & terms))


def _call(node, name, count=None):
    return (isinstance(node, ast.Call) and dotted(node.func) == name
            and (count is None or len(node.args) == count and not node.keywords))


def _read_assignment(stmt):
    if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)):
        return stmt.targets[0].id, stmt.value
    return "", None


def _rejection(stmt, operator):
    if (isinstance(stmt, ast.If) and not stmt.orelse and len(stmt.body) == 1
            and isinstance(stmt.body[0], ast.Raise) and isinstance(stmt.test, operator)):
        return stmt.test
    return None


def _different(test, left, right):
    return (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.NotEq)
            and left(test.left) and right(test.comparators[0]))


def _framing(source, name, node):
    parent, _, leaf = name.rpartition(".")
    defs = direct_definitions(source.tree)
    outer = defs.get(parent)
    owner_name = parent.rpartition(".")[0]
    owner = defs.get(owner_name)
    if not isinstance(node, ast.FunctionDef) or node.name != leaf or node.decorator_list:
        return None
    if (not isinstance(outer, ast.FunctionDef) or not isinstance(owner, ast.ClassDef)
            or outer not in owner.body or owner not in source.tree.body or owner.bases or owner.keywords
            or owner.name not in bindings(source.tree, source.path)[1]
            or outer.name not in bindings(owner, source.path)[1]
            or replaced_method(source.tree, outer.name, float("inf"), owner.name)):
        return None
    imports, _, module_names = bindings(source.tree, source.path)
    if len(outer.decorator_list) != 1 or imports.get(dotted(outer.decorator_list[0])) != "contextlib.contextmanager":
        return None
    if {"len", "str"} & (module_names | bindings(node, source.path)[2]):
        return None
    manager = outer.body[int(ast.get_docstring(outer) is not None):]
    if not manager or not isinstance(opened := manager[0], ast.With) or len(opened.items) != 1:
        return None
    item, = opened.items
    call = item.context_expr
    proc = dotted(item.optional_vars)
    if (not proc or not isinstance(call, ast.Call) or not call.args
            or imports.get(dotted(call.func).rpartition(".")[0]) != "subprocess"
            or not dotted(call.func).endswith(".Popen") or not isinstance(args := call.args[0], ast.List)
            or not all(isinstance(arg, ast.Constant) for arg in args.elts)
            or [arg.value for arg in args.elts][-2:] != ["cat-file", "--batch"] or node not in opened.body):
        return None
    if not any(isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Yield)
               and dotted(stmt.value.value) == node.name for stmt in local_nodes(outer)):
        return None
    params = node.args.posonlyargs + node.args.args
    if len(params) != 1 or params[0].arg not in bindings(node, source.path)[1]:
        return None
    entry = params[0].arg
    stream = proc + ".stdout"
    body = node.body[int(ast.get_docstring(node) is not None):]
    if len(body) != 6 or not isinstance(body[-1], ast.Return):
        return None
    sent, flushed = body[:2]
    if (not isinstance(sent, ast.Expr) or not _call(sent.value, proc + ".stdin.write", 1)
            or not isinstance(request := sent.value.args[0], ast.BinOp) or not isinstance(request.op, ast.Add)
            or not _call(request.left, entry + ".oid.encode", 0)
            or not isinstance(request.right, ast.Constant) or request.right.value != b"\n"
            or not isinstance(flushed, ast.Expr) or not _call(flushed.value, proc + ".stdin.flush", 0)):
        return None
    header = _rejection(body[2], ast.Compare)
    if header is None:
        return None

    def reads_header(value):
        return (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
                and value.func.attr == "split" and not value.args and not value.keywords
                and _call(value.func.value, stream + ".readline", 0))

    def matches_blob_fields(value):
        if not isinstance(value, ast.List) or len(value.elts) != 3:
            return False
        oid, kind, size = value.elts
        return (_call(oid, entry + ".oid.encode", 0) and isinstance(kind, ast.Constant)
                and kind.value == b"blob" and isinstance(size, ast.Call)
                and isinstance(size.func, ast.Attribute) and size.func.attr == "encode"
                and _call(size.func.value, "str", 1) and dotted(size.func.value.args[0]) == entry + ".size")

    if not _different(header, reads_header, matches_blob_fields):
        return None
    data, read = _read_assignment(body[3])
    if not data or not _call(read, stream + ".read", 1) or dotted(read.args[0]) != entry + ".size":
        return None
    length_guard = _rejection(body[4], ast.BoolOp)
    if not length_guard or not isinstance(length_guard.op, ast.Or) or len(length_guard.values) != 2:
        return None
    length, delimiter = length_guard.values
    if not _different(
        length, lambda lhs: _call(lhs, "len", 1) and dotted(lhs.args[0]) == data,
        lambda rhs: dotted(rhs) == entry + ".size",
    ) or not _different(
        delimiter, lambda lhs: _call(lhs, stream + ".read", 1)
        and isinstance(lhs.args[0], ast.Constant) and lhs.args[0].value == 1,
        lambda rhs: isinstance(rhs, ast.Constant) and rhs.value == b"\n",
    ) or dotted(body[-1].value) != data:
        return None
    return outer


def _content_check(source, node):
    if not isinstance(node, ast.FunctionDef) or node.decorator_list or node not in source.tree.body:
        return False
    imports, module_stable, _ = bindings(source.tree, source.path)
    _, stable, _ = bindings(node, source.path)
    if node.name not in module_stable:
        return False
    params = node.args.posonlyargs + node.args.args
    body = node.body[int(ast.get_docstring(node) is not None):]
    if len(params) != 2 or len(body) != 6 or not isinstance(body[-1], ast.Return):
        return False
    reader, entry = (arg.arg for arg in params)
    data, read = _read_assignment(body[0])
    digest, factory = _read_assignment(body[1])
    if (not {reader, entry, data, digest} <= stable or not _call(read, reader, 1)
            or dotted(read.args[0]) != entry or dotted(body[-1].value) != data
            or not isinstance(factory, ast.Call) or not dotted(factory.func).endswith(".new")
            or imports.get(dotted(factory.func).rpartition(".")[0]) != "hashlib"):
        return False
    header, update = body[2:4]
    if not all(isinstance(stmt, ast.Expr) and _call(stmt.value, digest + ".update", 1)
               for stmt in (header, update)):
        return False
    encoded = header.value.args[0]
    if (not isinstance(encoded, ast.Call) or not isinstance(encoded.func, ast.Attribute)
            or encoded.func.attr != "encode" or not isinstance(text := encoded.func.value, ast.JoinedStr)
            or len(text.values) != 3 or dotted(update.value.args[0]) != data):
        return False
    prefix, size, delimiter = text.values
    if (not isinstance(prefix, ast.Constant) or prefix.value != "blob "
            or not isinstance(size, ast.FormattedValue) or not _call(size.value, "len", 1)
            or dotted(size.value.args[0]) != data
            or not isinstance(delimiter, ast.Constant) or delimiter.value != "\0"):
        return False
    guard = _rejection(body[4], ast.BoolOp)
    if not guard or not isinstance(guard.op, ast.Or) or len(guard.values) != 2:
        return False
    hashed, binary = guard.values
    return (_different(hashed, lambda lhs: _call(lhs, digest + ".hexdigest", 0),
                       lambda rhs: dotted(rhs) == entry + ".oid")
            and isinstance(binary, ast.Compare) and len(binary.ops) == 1 and isinstance(binary.ops[0], ast.In)
            and isinstance(binary.left, ast.Constant) and binary.left.value == b"\0"
            and dotted(binary.comparators[0]) == data)


def _bindings(query, match):
    with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, match, 17, role="implementation",
                                 unique_symbols=True, include_body=False)
    if len(rows) > 16:
        return ()
    query.prepare(os.fsdecode(row[0]) for row in rows)
    found = []
    for raw_path, blob, _, name, start, *_ in rows:
        source = query.load(os.fsdecode(raw_path))
        if source is None or source.tree is None or source.entry.oid != blob:
            return ()
        node = direct_definitions(source.tree).get(name) or owner_at(source, start)
        if isinstance(node, ast.FunctionDef) and node.name == name.rsplit(".", 1)[-1]:
            found.append((name, source, node))
    return tuple(found)



def _reader_owner(query, source, method, manager, sender, outer):
    """Bind the receiver through a direct class or its default initializer."""
    classes = [node for node in source.tree.body if isinstance(node, ast.ClassDef) and method in node.body]
    if len(classes) != 1:
        return False
    owner, = classes
    params = method.args.posonlyargs + method.args.args
    if not params or method.name not in bindings(owner, source.path)[1]:
        return False
    receiver = params[0].arg
    if receiver not in bindings(method, source.path)[1]:
        return False
    manager_name = dotted(manager.func.value)
    if manager_name == receiver:
        return source.path == sender.path and outer in owner.body
    if not manager_name.startswith(receiver + "."):
        return False
    field = manager_name.removeprefix(receiver + ".")
    if "." in field:
        return False
    initial_source = source
    initializer = direct_definitions(owner).get("__init__")
    try:
        if initializer is None and len(owner.bases) == 1 and isinstance(owner.bases[0], ast.Name):
            initial_source, base = static_target(
                query, source, source.tree, owner.bases[0].id, use_line=owner.lineno, cite_imports=False,
            )
            if isinstance(base, ast.ClassDef):
                initializer = direct_definitions(base).get("__init__")
        if not isinstance(initializer, ast.FunctionDef) or initializer.decorator_list:
            return False
        initial_params = initializer.args.posonlyargs + initializer.args.args
        if not initial_params:
            return False
        lhs = initial_params[0].arg + "." + field
        for stmt in initializer.body:
            if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1 or dotted(stmt.targets[0]) != lhs:
                continue
            value = stmt.value
            if isinstance(value, ast.BoolOp) and isinstance(value.op, ast.Or) and len(value.values) == 2:
                value = value.values[-1]
            if isinstance(value, ast.Call):
                bound_source, bound_class = target_for_call(query, initial_source, value, cite_bindings=False)
                return isinstance(bound_class, ast.ClassDef) and bound_source.path == sender.path and outer in bound_class.body
    except Stop:
        return False
    return False

def _handoff(query, source, method, sender, outer, content_source, content_method):
    for stmt in local_nodes(method):
        if not isinstance(stmt, ast.With) or len(stmt.items) != 1:
            continue
        item, = stmt.items
        manager = item.context_expr
        bound = dotted(item.optional_vars)
        if (not bound or not isinstance(manager, ast.Call) or not isinstance(manager.func, ast.Attribute)
                or manager.func.attr != outer.name
                or not _reader_owner(query, source, method, manager, sender, outer)):
            continue
        block = ast.Module(body=stmt.body, type_ignores=[])
        for call in local_nodes(block):
            if not isinstance(call, ast.Call) or len(call.args) != 2 or call.keywords or dotted(call.args[0]) != bound:
                continue
            try:
                target_source, target = target_for_call(query, source, call, cite_bindings=False)
            except Stop:
                continue
            if target_source.path == content_source.path and target is content_method:
                return True
    return False


def blob_validation_group(query):
    framing = [
        (name, source, node, outer) for name, source, node in
        _bindings(query, 'body : ("readline" AND "split" AND "blob")')
        if (outer := _framing(source, name, node)) is not None
    ]
    content = [entry for entry in _bindings(query, 'body : ("hexdigest" AND "blob")')
               if _content_check(*entry[1:])]
    if len(framing) != 1 or len(content) != 1:
        return ()
    name, source, node, outer = framing[0]
    content_name, content_source, content_method = content[0]
    focus = f'body : ("{content_method.name}" AND "{outer.name}")'
    links = [entry for entry in _bindings(query, focus)
             if _handoff(query, entry[1], entry[2], source, outer, content_source, content_method)]
    return ((name, source, node), *links, (content_name, content_source, content_method)) if len(links) == 1 else ()
