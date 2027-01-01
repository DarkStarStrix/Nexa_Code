"""Optional Python declarations for already selected discovery excerpts."""

import ast
from collections import Counter
from itertools import pairwise

from nexa_code.extract import module_name
from nexa_code.navigation import FUNCTION, Stop, imported
from nexa_code.pairing import bindings, dotted, local_nodes
from nexa_code.receivers import replaced_method, replaced_methods
from nexa_code.retrieval import is_test_path


def _imports(src, visible, modules):
    # Look for direct module imports in visible top-level test functions.
    # Return their source only. A static import cannot certify dispatch.
    names = {
        alias.asname or alias.name.split(".")[0]
        for stmt in src.tree.body
        if isinstance(stmt, (ast.Import, ast.ImportFrom))
        for alias in stmt.names
    }
    seen = set()
    for fn in src.tree.body:
        if not isinstance(fn, FUNCTION) or not any(
            fn.lineno <= n <= fn.end_lineno for n in visible
        ):
            continue
        for call in local_nodes(fn):
            if not isinstance(call, ast.Call) or call.lineno not in visible:
                continue
            name = dotted(call.func)
            if name.partition(".")[0] not in names or (fn, name) in seen:
                continue
            if len(seen) >= 8:
                return
            seen.add((fn, name))
            try:
                target, stmt = imported(src, fn, name, call.lineno)
            except Stop:
                continue
            if (
                stmt in src.tree.body
                and stmt.end_lineno < call.lineno
                and target.rpartition(".")[0] in modules
                and stmt.end_lineno - stmt.lineno < 4
            ):
                yield stmt.lineno, stmt.end_lineno


def _owners(src, visible):
    for cls in src.tree.body:
        if not isinstance(cls, ast.ClassDef) or cls.lineno in visible:
            continue
        if not any(
            isinstance(node, FUNCTION) and node.lineno in visible for node in cls.body
        ):
            continue
        # Exclude inline suites and multiline headers. Never pull in the
        # first method's decorators or intervening comments.
        if cls.body[0].lineno > cls.lineno and src.lines[cls.lineno - 1].partition(
            b"#"
        )[0].rstrip().endswith(b":"):
            yield cls.lineno, cls.lineno


def _dependency(stmt):
    if isinstance(stmt, ast.ImportFrom) and not stmt.level and stmt.module:
        return stmt.module.partition(".")[0]
    return None


def _constructor(src, visible):
    """Quote one short local initializer for a visible construction and field use."""
    classes = {
        cls.name: cls
        for cls in src.tree.body
        if isinstance(cls, ast.ClassDef)
        and not (cls.decorator_list or cls.keywords or cls.bases)
    }
    if not classes:
        return
    for fn in src.tree.body:
        if not isinstance(fn, FUNCTION) or not any(
            fn.lineno <= n <= fn.end_lineno for n in visible
        ):
            continue
        calls = {
            stmt.targets[0].id: stmt
            for stmt in fn.body
            if isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and isinstance(stmt.value, ast.Call)
            and isinstance(stmt.value.func, ast.Name)
            and stmt.value.func.id in classes
            and all(n in visible for n in range(stmt.lineno, stmt.end_lineno + 1))
        }
        if not calls:
            continue
        names = calls.keys() & bindings(fn, src.path)[1]
        for name in sorted(names, key=lambda n: calls[n].lineno)[:4]:
            ctor = calls[name].value
            cls = classes[ctor.func.id]
            try:
                if imported(src, fn, cls.name, ctor.lineno) != (None, None):
                    continue
            except Stop:
                continue
            fields = {
                node.attr
                for node in local_nodes(fn)
                if isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == name
                and isinstance(node.ctx, ast.Load)
                and node.lineno in visible
                and node.lineno > calls[name].end_lineno
            }
            fields.difference_update(replaced_methods(fn, float("inf"), name))
            if fields and (end := _field_binding(src, fn, cls, fields)):
                yield cls.lineno, end
                return


def _field_binding(src, fn, cls, fields):
    if "__init__" not in bindings(cls, src.path)[1] or any(
        replaced_method(scope, "__init__", float("inf"), cls.name)
        for scope in (src.tree, fn)
    ):
        return
    init = next(
        (
            m
            for m in cls.body
            if isinstance(m, ast.FunctionDef) and m.name == "__init__"
        ),
        None,
    )
    if not init or init.decorator_list:
        return
    parameters = [p.arg for p in (*init.args.posonlyargs, *init.args.args)]
    if not parameters:
        return
    writes = Counter(replaced_methods(init, float("inf"), parameters[0]))
    for stmt in init.body:
        if stmt.end_lineno - cls.lineno >= 10 or not isinstance(stmt, ast.Assign):
            break
        if (
            len(stmt.targets) == 1
            and isinstance(target := stmt.targets[0], ast.Attribute)
            and dotted(target.value) == parameters[0]
            and target.attr in fields
            and writes[target.attr] == 1
            and isinstance(stmt.value, ast.Name)
            and stmt.value.id in parameters[1:]
        ):
            return stmt.end_lineno


def _source_row(src, path, a, b):
    raw = b"\n".join(src.lines[a - 1 : b])
    if len(raw) <= 384:
        try:
            return [path, a, b, raw.decode("utf-8")]
        except UnicodeDecodeError:
            return None


def _package_guard(session, path, dependencies, paths):
    """Quote an import and its adjacent gate, never infer the installed version."""
    directory, _, _ = path.rpartition("/")
    init = directory + "/__init__.py"
    if not directory or not dependencies or init in paths:
        return
    if session.scope and not init.startswith(session.scope + "/"):
        return
    catalog = session.catalog
    if init not in catalog.modules_only and init not in catalog.by_path:
        return
    session.check_time()
    session.q.locate(init)
    entry = session.q.entries.get(init)
    if not entry or entry.size > 32768:
        return
    src = session.q.load(init)
    if src is None or src.tree is None:
        return
    for stmt, guard in _guarded_imports(src.tree, dependencies):
        if guard.end_lineno - stmt.lineno >= 10:
            continue
        if row := _source_row(src, init, stmt.lineno, guard.end_lineno):
            yield row
            return


def _guarded_imports(tree, dependencies):
    for stmt, guard in pairwise(tree.body):
        if (
            _dependency(stmt) not in dependencies
            or not isinstance(guard, ast.If)
            or not isinstance(guard.body[0], ast.Raise)
        ):
            continue
        aliases = {n.asname or n.name for n in stmt.names}
        if not any(
            isinstance(n, ast.Name) and n.id in aliases for n in ast.walk(guard.test)
        ):
            continue
        yield stmt, guard


def needs_runtime_check(rows):
    """Rereading a checkout cannot prove that a guarded dependency was loaded."""
    packages = {
        p.removeprefix("src/").split("/", 1)[0].removesuffix(".py")
        for p, *_ in rows
        if p.endswith(".py")
    }
    for path, _, _, text in rows:
        if path.rpartition("/")[2] != "__init__.py":
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            # A clipped initializer may hide the condition or its failure.
            return True
        if any(_guarded_imports(tree, packages)):
            return True
    return False


def _module_names(catalog, paths):
    """Recognize a src-layout import as a lead, never as proof of dispatch."""
    for path in paths:
        if not path.endswith(".py") or is_test_path(path):
            continue
        module = module_name(path)
        yield module
        if not path.startswith("src/") or not module.startswith("src."):
            continue
        alias = module.removeprefix("src.")
        if catalog.modules.get(module) == [path] and not catalog.modules.get(alias):
            yield alias


def declarations(session, page):
    """Prefer visible declarations. Never auto-open a deferred path."""
    shown = {}
    for path, a, b, _ in page["items"]:
        if path.endswith(".py"):
            shown.setdefault(path, set()).update(range(a, b + 1))
    paths = set(shown).union(row[0] for row in page.get("deferred", ()))
    modules = set(_module_names(session.catalog, paths))
    owner = None
    for path, visible in list(shown.items())[:4]:
        session.check_time()
        test = is_test_path(path)
        if test and not modules:
            continue
        src = session.q.origin(path, min(visible), python=False)
        if src.tree is None:
            continue
        if not test and owner is None:
            owner = path, src
        spans = _imports(src, visible, modules) if test else _owners(src, visible)
        for a, b in spans:
            if visible.isdisjoint(range(a, b + 1)):
                if row := _source_row(src, path, a, b):
                    yield row
                    visible.update(range(a, b + 1))
    if owner:
        # Class and test rows have first claim on the existing spare budget.
        path, src = owner
        dependencies = {name for stmt in src.tree.body if (name := _dependency(stmt))}
        yield from _package_guard(session, path, dependencies, paths)
        # A library may rank ahead of the consumer that constrains its version.
        # Only check the first distinct consumer package. Its methods stay deferred.
        package = path.partition("/")[0]
        for lead, *_ in page.get("deferred", ()):
            if (
                lead.endswith(".py")
                and not is_test_path(lead)
                and "/" in lead
                and lead.partition("/")[0] != package
            ):
                yield from _package_guard(session, lead, {package}, paths)
                break
        session.check_time()
        for a, b in _constructor(src, shown[path]):
            if shown[path].isdisjoint(range(a, b + 1)):
                if row := _source_row(src, path, a, b):
                    yield row
