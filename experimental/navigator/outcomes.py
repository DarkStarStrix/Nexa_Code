"""One bounded follow-up from admitted global excerpts, never recursive."""

import ast
from pathlib import PurePosixPath

from nexa_code.navigation import Stop, target_for_call
from nexa_code.pairing import dotted, local_nodes
from nexa_code.retrieval import is_test_path

from .assertion_links import _owner, _paths
from .related import imports
from .search import words


def _keyword(call, name):
    return next((kw.value for kw in call.keywords if kw.arg == name), None)


def _guard(session, src, block, check, terms):
    """Disambiguate raises by binding the tested call, exception and diagnostic."""
    msg = _keyword(check, "match")
    if not (
        check.args
        and isinstance(msg, ast.Constant)
        and isinstance(msg.value, str)
        and len(msg.value) >= 4
        and len(block.body) == 1
    ):
        return
    call = getattr(block.body[0], "value", None)
    if not isinstance(call, ast.Call) or not dotted(check.args[0]):
        return
    try:
        dest, fn = target_for_call(session.q, src, call, cite_bindings=False)
    except Stop:
        return
    path = str(dest.path)
    if is_test_path(path) or (
        session.scope and not path.startswith(session.scope + "/")
    ):
        return
    loc = _owner(session.catalog, path, fn.lineno)
    if (
        not loc
        or not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        or (loc.start, loc.end) != (fn.lineno, fn.end_lineno)
    ):
        return
    matches = []
    for branch in local_nodes(fn):
        if not isinstance(branch, ast.If):
            continue
        stmt = branch.body[0]
        if not isinstance(stmt, ast.Raise) or not isinstance(stmt.exc, ast.Call):
            continue
        if (
            dotted(stmt.exc.func) != dotted(check.args[0])
            or stmt.end_lineno - branch.lineno >= 12
        ):
            continue
        if not any(
            isinstance(v, ast.Constant)
            and isinstance(v.value, str)
            and msg.value in v.value
            for v in ast.walk(stmt.exc)
        ):
            continue
        text = b" ".join(dest.lines[branch.lineno - 1 : stmt.end_lineno]).decode(
            "utf8", "replace"
        )
        matches.append((len(words(text) & terms), branch.lineno, stmt.end_lineno))
    if matches:
        matches.sort(reverse=True)
        if len(matches) == 1 or matches[0][0] > matches[1][0]:
            yield loc, *matches[0][1:]


def _injected(session, check, implementations):
    """Trace a patched operation back to the context enclosing it and the read effect."""
    if not check.args or _keyword(check, "side_effect") is None:
        return
    target = check.args[0]
    if not isinstance(target, ast.Constant) or not isinstance(target.value, str):
        return
    module, _, name = target.value.rpartition(".")
    for item, loc in implementations:
        if loc.path not in _paths(session, module):
            continue
        tree = session._read(loc).tree
        if not tree:
            continue
        fn = next(
            (
                n
                for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.lineno == loc.start
                and n.end_lineno == loc.end
            ),
            None,
        )
        if not fn:
            continue
        nodes = list(local_nodes(fn))
        calls = [n for n in nodes if isinstance(n, ast.Call) and dotted(n.func) == name]
        if len(calls) != 1 or calls[0].end_lineno >= item["start"]:
            continue
        call = calls[0]
        # The first visible line can still be inside an inner resource block.
        # Follow through the final standalone operation shown to the caller.
        effects = [
            n.end_lineno
            for n in nodes
            if isinstance(n, ast.Expr)
            and isinstance(n.value, ast.Call)
            and item["start"] <= n.lineno <= n.end_lineno <= item["end"]
        ]
        if not effects:
            continue
        effect = max(effects)
        enclosing = [
            n
            for n in nodes
            if isinstance(n, ast.With)
            and n.lineno < call.lineno
            and n.end_lineno >= effect
        ]
        if enclosing:
            block = max(enclosing, key=lambda n: n.lineno)
            yield loc, block.lineno, min(block.lineno + 2, call.lineno - 1)
            yield loc, call.lineno, call.end_lineno
            return


def _assertion(session, source, key, value):
    """Require a test importing this module and asserting the forwarded literal."""
    terms = words(PurePosixPath(source.path).stem) | words(key)
    hits = session.catalog.match(session.rev, session.scope, terms, 96)
    paths = dict.fromkeys(
        n.path for n in hits if is_test_path(n.path) and n.path.endswith(".py")
    )
    for path in list(paths)[:4]:
        session.check_time()
        seed = session.catalog.by_path[path][0]
        src = session._read(seed)
        if not src.tree or not any(
            source.path in _paths(session, m)
            for m, _ in imports(src, seed, used_only=False)
        ):
            continue
        for stmt in ast.walk(src.tree):
            if not isinstance(stmt, ast.Assert) or not isinstance(
                stmt.test, ast.Compare
            ):
                continue
            expr = stmt.test
            if len(expr.ops) != 1 or not isinstance(expr.ops[0], ast.Eq):
                continue
            actual, expected = expr.left, expr.comparators[0]
            if (
                isinstance(actual, ast.Subscript)
                and isinstance(actual.slice, ast.Constant)
                and actual.slice.value == key
                and isinstance(expected, ast.Constant)
                and type(expected.value) is type(value)
                and expected.value == value
            ):
                loc = _owner(session.catalog, path, stmt.lineno)
                if loc and loc.name.split(".")[-1].startswith("test"):
                    return loc, max(loc.start, stmt.lineno - 2), stmt.end_lineno


def _defaults(session, item, loc):
    """Follow a typed input forwarded under a new keyword to a matching test."""
    tree = session._read(loc).tree
    if not tree:
        return
    classes = [c for c in tree.body if isinstance(c, ast.ClassDef)]
    for fn in ast.walk(tree):
        if (
            not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
            or not item["start"] <= fn.lineno <= item["end"]
        ):
            continue
        types = {
            a.arg: a.annotation.id
            for a in fn.args.args
            if isinstance(a.annotation, ast.Name)
        }
        for kw in local_nodes(fn):
            if (
                not isinstance(kw, ast.keyword)
                or not kw.arg
                or not item["start"] <= kw.lineno <= kw.end_lineno <= item["end"]
            ):
                continue
            ref = kw.value
            if (
                not isinstance(ref, ast.Attribute)
                or not isinstance(ref.value, ast.Name)
                or kw.arg == ref.attr
            ):
                continue
            owners = [c for c in classes if c.name == types.get(ref.value.id)]
            if len(owners) != 1:
                continue
            fields = [
                n
                for n in owners[0].body
                if isinstance(n, ast.AnnAssign)
                and isinstance(n.target, ast.Name)
                and n.target.id == ref.attr
            ]
            if len(fields) != 1:
                continue
            field = fields[0]
            default = field.value
            if isinstance(default, ast.Call):
                default = _keyword(default, "default")
            owner = _owner(session.catalog, loc.path, field.lineno)
            if (
                owner
                and isinstance(default, ast.Constant)
                and default.value is not None
            ):
                assertion = _assertion(session, loc, kw.arg, default.value)
                if assertion:
                    yield owner, field.lineno, field.end_lineno
                    yield assertion
                return


def outcomes(session, items, terms):
    tests, implementations = [], []
    for item in items:
        if item["match"] not in ("global_test", "global_implementation") or not item[
            "path"
        ].endswith(".py"):
            continue
        loc = next(
            (
                n
                for n in session.catalog.by_path.get(item["path"], ())
                if n.name == item["name"] and [n.start, n.end] == item["span"]
            ),
            None,
        )
        if loc:
            (tests if is_test_path(loc.path) else implementations).append((item, loc))
    for item, loc in tests:
        if "match" not in item["text"] and "side_effect" not in item["text"]:
            continue
        session.check_time()
        src = session._read(loc)
        if not src.tree:
            continue
        for block in ast.walk(src.tree):
            if not isinstance(block, ast.With):
                continue
            for ctx in block.items:
                check = ctx.context_expr
                if (
                    not isinstance(check, ast.Call)
                    or not item["start"]
                    <= check.lineno
                    <= check.end_lineno
                    <= item["end"]
                ):
                    continue
                name = dotted(check.func).split(".")[-1]
                if name == "raises" and block.end_lineno <= item["end"]:
                    for window in _guard(session, src, block, check, terms):
                        yield item["input"], window
                elif name == "patch":
                    for window in _injected(session, check, implementations):
                        yield item["input"], window
    for item, loc in implementations:
        if "def " in item["text"] and "=" in item["text"]:
            session.check_time()
            for window in _defaults(session, item, loc):
                yield item["input"], window
