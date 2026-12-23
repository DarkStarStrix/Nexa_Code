"""Statement boundaries and conservative lexical links for one committed definition."""

import ast
from collections import defaultdict
import re
from nexa_code.navigation import FUNCTION, DEFINITION
from nexa_code.prepared_source import PreparedQuery
from nexa_code.retrieval import is_test_path
from nexa_code.pairing import dotted
from .search import Location, words

GUARDS = set(
    "if when unless missing absent default zero disabled failure resume retry skip override fallback".split()
)
EXIT = (ast.Raise, ast.Return)
ASSIGN = (ast.Assign, ast.AnnAssign)
SCOPED = (
    *DEFINITION,
    ast.Lambda,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)


class TraceQuery(PreparedQuery):
    """Bound transitive reads made by the resolver, including parent packages."""

    def __init__(self, session, tests):
        rev = session.rev
        super().__init__(
            rev.config,
            rev.repo,
            rev.sha,
            session.scope,
            session.remaining,
            revision=rev,
        )
        self.tests = tests
        self.opened = set()
        self.capped = False

    def load(self, path):
        if not path.endswith(".py") or not self.tests and is_test_path(path):
            return None
        if self.scope and not path.startswith(self.scope + "/"):
            return None
        if path not in self.opened:
            self.locate(path)
            if self.entries.get(path):
                if len(self.opened) >= 64:
                    self.capped = True
                    return None
                self.opened.add(path)
        return super().load(path)


def terms(text):
    return {v.casefold() for v in words(text) if len(v) >= 3} | {
        v.casefold()
        for v in re.findall(r"\b\w+(?:\.\w+)+\b|(?<=['\"])[^'\"]+(?=['\"])", text)
    }


def start(node):
    return min(
        (d.lineno for d in getattr(node, "decorator_list", ())), default=node.lineno
    )


def header(node):
    if isinstance(
        node,
        (
            *DEFINITION,
            ast.If,
            ast.For,
            ast.AsyncFor,
            ast.While,
            ast.With,
            ast.AsyncWith,
            ast.Try,
        ),
    ):
        if node.body[0].lineno == node.lineno:
            return node.end_lineno
        return node.body[0].lineno - 1
    return node.end_lineno


def location(src, node):
    return Location(
        str(src.path),
        src.entry.oid,
        getattr(node, "name", "<module>"),
        start(node),
        node.end_lineno,
        (node.lineno, node.end_lineno) if isinstance(node, DEFINITION) else None,
    )


def enclosing(src, line):
    found = [n for n in src.tree.body if start(n) <= line <= n.end_lineno]
    if not found:
        return None
    owner = found[0]
    if isinstance(owner, ast.ClassDef):
        for n in owner.body:
            if start(n) <= line <= n.end_lineno and isinstance(n, FUNCTION):
                return n
    return owner


def parts(node):
    """Only the expression evaluated here. Never descend into a nested body."""
    yield node
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case)):
            continue
        if isinstance(child, SCOPED):
            yield child
        else:
            yield from parts(child)


def names(node):
    for part in parts(node):
        if isinstance(part, ast.Name):
            yield part.id
        elif isinstance(part, ast.Attribute):
            yield part.attr
            yield dotted(part)
        elif isinstance(part, ast.keyword) and part.arg:
            yield part.arg
        elif isinstance(part, ast.Constant) and isinstance(part.value, str):
            yield part.value


def arguments(fn):
    if not isinstance(fn, FUNCTION):
        return set()
    a = fn.args
    return {
        v.arg for v in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg] if v
    }


def written(node):
    if isinstance(node, DEFINITION):
        yield node.name
    for n in parts(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            yield n.id
        if isinstance(n, ast.alias):
            yield n.asname or n.name.split(".")[0]
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            yield from n.names
        if isinstance(n, ast.Try):
            for handler in n.handlers:
                if handler.name:
                    yield handler.name
        if isinstance(n, ast.Match):
            for case in n.cases:
                for pat in ast.walk(case.pattern):
                    if getattr(pat, "name", None):
                        yield pat.name
        if isinstance(n, (ast.Attribute, ast.Subscript)) and isinstance(
            n.ctx, (ast.Store, ast.Del)
        ):
            if isinstance(n.value, ast.Name):
                yield n.value.id


def fields(node):
    """Yield potential producers and readers. Spelling never proves identity."""
    for n in parts(node):
        if isinstance(n, ast.keyword) and n.arg:
            yield n.arg, True
        if isinstance(n, ast.Dict):
            for key in n.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    yield key.value, True
        if isinstance(n, ast.Attribute):
            yield n.attr, isinstance(n.ctx, ast.Store)
        if (
            isinstance(n, ast.Subscript)
            and isinstance(n.slice, ast.Constant)
            and isinstance(n.slice.value, str)
        ):
            yield n.slice.value, isinstance(n.ctx, ast.Store)
        if (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "get"
            and n.args
        ):
            key = n.args[0]
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                yield key.value, False


def modules(node):
    for n in parts(node):
        if not isinstance(n, (ast.List, ast.Tuple)) or len(n.elts) < 3:
            continue
        exe, flag, arg = n.elts[:3]
        if not (isinstance(flag, ast.Constant) and flag.value == "-m"):
            continue
        if (
            isinstance(exe, ast.Constant)
            and isinstance(exe.value, str)
            and re.fullmatch(r"(?:.*/)?python(?:[0-9.]+)?", exe.value)
        ):
            if (
                isinstance(arg, ast.Constant)
                and isinstance(arg.value, str)
                and all(p.isidentifier() for p in arg.value.split("."))
            ):
                yield arg.value
                continue
        yield None


class Frame:
    """A lexical scope. Only prove simple dominance, never infer runtime values."""

    def __init__(self, src, node, query):
        self.src, self.node, self.loc = src, node, location(src, node)
        self.rows = []
        self.control = {}
        self.exits = {}
        self.writes = defaultdict(list)
        self.uses = {}
        self.matches = {}
        self.params = arguments(node)
        self.unsupported = set()

        def scan(body, parents, earlier, unsafe=False):
            prior = list(earlier)
            for s in body:
                if (
                    isinstance(s, ast.Expr)
                    and isinstance(s.value, ast.Constant)
                    and isinstance(s.value.value, str)
                ):
                    continue
                self.rows.append(s)
                self.control[s] = parents
                self.exits[s] = tuple(prior)
                if unsafe:
                    self.unsupported.add(s)
                for name in written(s):
                    self.writes[name].append(s)
                self.uses[s] = {
                    p.id
                    for p in parts(s)
                    if isinstance(p, ast.Name) and isinstance(p.ctx, ast.Load)
                }
                labels = set(names(s))
                self.matches[s] = query & (
                    {n.casefold() for n in labels} | words(" ".join(labels))
                )
                if isinstance(s, ast.If):
                    scan(s.body, parents + ((s, True),), prior, unsafe)
                    scan(s.orelse, parents + ((s, False),), prior, unsafe)
                    if isinstance(s.body[-1], EXIT) and not s.orelse:
                        prior.append(s)
                elif not isinstance(s, DEFINITION):
                    for attr in ("body", "orelse", "finalbody"):
                        if isinstance(getattr(s, attr, None), list):
                            scan(getattr(s, attr), parents, prior, True)
                    for block in [
                        *getattr(s, "handlers", ()),
                        *getattr(s, "cases", ()),
                    ]:
                        scan(block.body, parents, prior, True)

        scan(node.body if isinstance(node, DEFINITION) else [node], (), ())

    def rank(self, s):
        return (-len(self.matches[s]), s.lineno, s.col_offset)

    def reaching(self, s, name):
        """Only single, bare stores dominate. Reject kills and possible mutation."""
        if (
            s in self.unsupported
            or not isinstance(self.node, FUNCTION)
            or any(
                isinstance(n, (ast.Global, ast.Nonlocal)) and name in n.names
                for n in self.rows
            )
            or any(isinstance(n, ast.NamedExpr) for n in parts(s))
        ):
            return None
        prior = [
            n for n in self.writes.get(name, ()) if n.lineno <= s.lineno and n is not s
        ]
        if name in self.params:
            if prior:
                return None
            source = self.node
        elif len(prior) == 1:
            source = prior[0]
            if (
                not isinstance(source, ASSIGN)
                or source.value is None
                or source in self.unsupported
            ):
                return None
            target = (
                source.targets[0]
                if isinstance(source, ast.Assign) and len(source.targets) == 1
                else getattr(source, "target", None)
            )
            if (
                not isinstance(target, ast.Name)
                or target.id != name
                or source.end_lineno >= s.lineno
            ):
                return None
            if self.control[source] != self.control[s][: len(self.control[source])]:
                return None
        else:
            return None
        for row in self.rows:
            if not source.lineno < row.lineno < s.lineno or name not in self.uses[row]:
                continue
            if (
                any(
                    isinstance(part, (ast.Call, ast.NamedExpr, ast.Yield, ast.Await))
                    for part in parts(row)
                )
                or isinstance(row, ASSIGN)
                and isinstance(row.value, ast.Name)
            ):
                return None
        return source
