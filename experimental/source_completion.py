"""One small continuation of opened Python source at the same Git pin."""

import ast
from pathlib import Path
import re
from shutil import which

from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.navigation import FUNCTION, Query, Stop, imported, target_for_call
from nexa_code.pairing import bindings, local_nodes, tokens
from nexa_code.receivers import assigned_value
from nexa_code.repository import valid_scope
from nexa_code.retrieval import is_test_path
from .contract_search import _EXCLUDED, valid_path
from .evaluation_policy import HARNESS
from .navigator.connect_source import names, parts


def _eligible(path, scope):
    return (
        valid_path(path)
        and path.endswith(".py")
        and (not scope or path.startswith(scope + "/"))
        and len(path.encode()) <= 512
        and not is_test_path(path)
        and path.split("/")[-1] not in HARNESS
        and not _EXCLUDED.intersection(re.split(r"[/ .-]", path.casefold()))
        and not _EXCLUDED.intersection(re.split(r"[/._ -]", path.casefold()))
    )


class _Direct(Query):
    """The existing resolver checks shadowing. Never follow a second import."""

    def locate(self, *paths):
        if not set(paths) <= self.permitted:
            raise Stop("Outside the direct import")
        super().locate(*paths)


def _quote(src, a, b):
    raw = b"\n".join(src.lines[a - 1 : b])
    if len(raw) > 1024:
        return []
    return [[str(src.path), a, b, raw.decode()]]


def _conditions(src, fn, seen, terms):
    probes = 0
    for node in local_nodes(fn):
        if not isinstance(node, (ast.If, ast.While, ast.IfExp)):
            continue
        test = node.test
        if not seen.issuperset(range(test.lineno, test.end_lineno + 1)):
            continue
        for value in parts(test):
            probes += 1
            if probes > 64:
                return
            if isinstance(value, ast.Name) and isinstance(value.ctx, ast.Load):
                value = assigned_value(fn, value.id, test.lineno, src.path)
            if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Name)):
                continue
            if not seen.issuperset(range(value.lineno, value.end_lineno + 1)):
                continue
            try:
                route, stmt = imported(src, fn, value.func.id, value.lineno)
            except Stop:
                continue
            if not isinstance(stmt, ast.ImportFrom) or stmt.end_lineno >= value.lineno:
                continue
            module, _, symbol = route.rpartition(".")
            hits = tokens(symbol) & terms
            if hits and module:
                yield len(hits), src, value, module.replace(".", "/"), symbol, stmt


def _lazy_lead(query, stem, symbol, src, stmt):
    """Show an explicit submodule import and definition together as a lead only."""
    if not stmt.module or "/" not in stem:
        return []
    parent = query.load(stem.rsplit("/", 1)[0] + "/__init__.py")
    if not parent or not parent.tree:
        return []
    names = bindings(parent.tree, parent.path)[2]
    if "__getattr__" not in names or stem.rsplit("/", 1)[1] in names:
        return []
    target = query.load(stem + ".py")
    if not target or not target.tree or query.load(stem + "/__init__.py"):
        return []
    if symbol not in bindings(target.tree, target.path)[1]:
        return []
    matches = [
        n for n in target.tree.body if isinstance(n, FUNCTION) and n.name == symbol
    ]
    if len(matches) != 1 or matches[0].decorator_list:
        return []
    fn = matches[0]
    if fn.end_lineno - fn.lineno >= 16 or stmt.end_lineno - stmt.lineno >= 4:
        return []
    origin = _quote(src, stmt.lineno, stmt.end_lineno)
    body = _quote(target, fn.lineno, fn.end_lineno)
    if not origin or not body or sum(len(r[3].encode()) for r in origin + body) > 1024:
        return []
    return origin + body


def _complete(query, rows, terms, allow_leads):
    candidates = set()
    for path, opened in rows.items():
        src = query.load(path)
        if not src or not src.tree:
            continue
        seen = set()
        for _, a, b, raw in opened:
            if not 1 <= a <= b <= len(src.lines) or raw.encode() != b"\n".join(
                src.lines[a - 1 : b]
            ):
                raise ValueError("Opened source differs from pinned Git")
            seen.update(range(a, b + 1))
        for node in src.tree.body:
            for fn in node.body if isinstance(node, ast.ClassDef) else [node]:
                if not isinstance(fn, FUNCTION):
                    continue
                visible = seen.intersection(range(fn.lineno, fn.end_lineno + 1))
                if len(visible) < 2:
                    continue
                end = fn.end_lineno
                last = max(visible)
                if 0 < end - last <= 8 and 2 * len(visible) >= end - fn.lineno + 1:
                    for stmt in local_nodes(fn):
                        if (
                            isinstance(stmt, ast.stmt)
                            and stmt.lineno > last
                            and any(terms & tokens(name) for name in names(stmt))
                        ):
                            return _quote(src, last + 1, end)
                candidates.update(_conditions(src, fn, visible, terms))

    if not candidates:
        return []
    candidates = sorted(candidates, key=lambda c: -c[0])
    if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
        return []
    _, src, call, stem, symbol, stmt = candidates[0]
    paths = {stem + ".py", stem + "/__init__.py"}
    if not all(_eligible(p, query.scope) for p in paths):
        return []
    query.permitted = paths.copy()
    if "/" in stem:
        query.permitted.add(stem.rsplit("/", 1)[0] + "/__init__.py")
    try:
        target, fn = target_for_call(query, src, call, cite_bindings=False)
    except Stop:
        if allow_leads and not paths.intersection(rows):
            return _lazy_lead(query, stem, symbol, src, stmt)
        return []
    path = str(target.path)
    if path not in paths or not isinstance(fn, FUNCTION) or fn.name != symbol:
        return []
    if fn.end_lineno - fn.lineno >= 16 or path in rows:
        return []
    return _quote(target, fn.lineno, fn.end_lineno)


def lookup(question, rows, *, git, root, sha, scope="", allow_leads=False):
    """A tail or guard. With allow_leads, a pair is an unverified import and candidate."""
    valid_scope(scope)
    if scope and not valid_path(scope):
        raise ValueError("Invalid source scope")
    if not isinstance(question, str) or not 0 < len(question) <= 4096:
        raise ValueError("Invalid source question")
    terms = tokens(question) - {
        "how",
        "why",
        "the",
        "are",
        "and",
        "for",
        "can",
        "not",
        "return",
        "path",
        "trace",
    }
    opened = {}
    for row in rows:
        path, a, b, raw = row
        if _eligible(path, scope) and (path in opened or len(opened) < 3):
            opened.setdefault(path, []).append(row)
    if not terms or not any(
        re.search(r"\b(def|if|while|return)\b", row[3])
        for rs in opened.values()
        for row in rs
    ):
        return []
    cfg = CodeConfig(
        sources=[RegistrySource("local", Path(root))], max_file_bytes=128 * 1024
    )
    query = _Direct(cfg, "local", sha, scope, 1024)
    if which(str(git)) != which(query.rev.executable):
        raise ValueError("Git executable differs from the active pin")
    query.permitted = set(opened)
    query.locate(*opened)
    with query.batch_blobs():
        return _complete(query, opened, terms, allow_leads)
