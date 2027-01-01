"""Optional Python declarations for already selected discovery excerpts."""

import ast

from nexa_code.navigation import FUNCTION, Stop, imported
from nexa_code.pairing import dotted, local_nodes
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


def declarations(session, page):
    """Quote visible files only. Deferred paths narrow imports and stay unread."""
    shown = {}
    for path, a, b, _ in page["items"]:
        if path.endswith(".py"):
            shown.setdefault(path, set()).update(range(a, b + 1))
    paths = set(shown).union(row[0] for row in page.get("deferred", ()))
    modules = {
        path[:-3].removesuffix("/__init__").replace("/", ".")
        for path in paths
        if path.endswith(".py") and not is_test_path(path)
    }
    for path, visible in list(shown.items())[:4]:
        session.check_time()
        test = is_test_path(path)
        if test and not modules:
            continue
        src = session.q.origin(path, min(visible), python=False)
        if src.tree is None:
            continue
        spans = _imports(src, visible, modules) if test else _owners(src, visible)
        for a, b in spans:
            if visible.isdisjoint(range(a, b + 1)):
                raw = b"\n".join(src.lines[a - 1 : b])
                if len(raw) <= 384:
                    try:
                        text = raw.decode("utf-8")
                    except UnicodeDecodeError:
                        continue
                    yield [path, a, b, text]
                    visible.update(range(a, b + 1))
