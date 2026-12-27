"""Python navigation leads. A spelling match never establishes dispatch."""

import ast
from collections import Counter, defaultdict
from functools import cached_property

from nexa_code.retrieval import is_test_path

from .references import calls
from .related import imports
from .search import Location, words


class _Candidates:
    def __init__(self, session):
        self.session = session
        self.catalog = session.catalog
        self.prefix = session.scope + "/" if session.scope else ""

    @cached_property
    def methods(self):
        # Only pay for cross-file lookup on an unresolved receiver. Never use
        # a name's frequency outside this scope as a signal inside the scope.
        methods = defaultdict(list)
        for i, loc in enumerate(self.catalog.nodes):
            if i % 1024 == 0:
                self.session.check_time()
            if (
                loc.path.startswith(self.prefix)
                and loc.path.endswith(".py")
                and loc.name.count(".") == 1
                and not is_test_path(loc.path)
            ):
                methods[loc.name.rsplit(".", 1)[1]].append(loc)
        return methods

    def neighbors(self, origin):
        src = self.session._read(origin)
        if not src.tree:
            return
        local = self.catalog.by_path.get(origin.path, ())
        yield from self.callers(src, origin, local)
        yield from self.callees(src, origin)

    def callers(self, src, origin, local):
        leaf = origin.name.rsplit(".", 1)[-1]
        functions = defaultdict(list)
        for target in local:
            functions[target.name].append(target)
        # The caller may enforce the guard outside the selected function.
        visited = set()
        whole = Location(origin.path, origin.blob, "", 1, len(src.lines))
        for node in calls(src, whole):
            if not isinstance(node.func, ast.Name) or node.func.id != leaf:
                continue
            self.session.check_time()
            owner = min(
                (x for x in local if x.start <= node.lineno <= x.end),
                key=lambda x: x.end - x.start,
                default=None,
            )
            if owner is None or owner == origin or owner in visited:
                continue
            visited.add(owner)
            yield 0, owner, "caller", node.lineno, ""
            for other in calls(src, owner):
                if isinstance(other.func, ast.Name):
                    for candidate in functions.get(other.func.id, ()):
                        tier = 0 if other.lineno == node.lineno else 2
                        yield tier, candidate, "sibling", other.lineno, owner.name

    def callees(self, src, origin):
        paths = {
            path
            for module, _ in imports(src, origin)
            for path in self.catalog.modules.get(module, ())
            if path.startswith(self.prefix)
        }
        named = defaultdict(list)
        for path in sorted(paths | {origin.path}):
            for loc in self.catalog.by_path.get(path, ()):
                named[loc.name.rsplit(".", 1)[-1]].append(loc)
        imported = {
            a.name
            for stmt in src.tree.body
            if isinstance(stmt, ast.ImportFrom)
            for a in stmt.names
        }
        direct = calls(src, origin)
        uses = Counter(
            (c.func.value.id, c.func.attr)
            for c in direct
            if isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Name)
        )
        for node in direct:
            self.session.check_time()
            func = node.func
            if not isinstance(func, (ast.Name, ast.Attribute)):
                continue
            name = func.id if isinstance(func, ast.Name) else func.attr
            for target in named.get(name, ()):
                if target.path == origin.path:
                    yield 2, target, "local", node.lineno, ""
                else:
                    # A call through the module's own name is a stronger lead
                    # than finding an identically named method in an import.
                    module = target.path.rsplit("/", 1)[-1].removesuffix(".py")
                    qualified = (
                        isinstance(func, ast.Attribute)
                        and isinstance(func.value, ast.Name)
                        and func.value.id == module
                    )
                    tier = 1
                    if qualified:
                        tier = -1 if uses[module, name] > 1 else 0
                    yield tier, target, "import", node.lineno, ""
            if (
                not imported
                or name in named
                or not isinstance(func, ast.Attribute)
                or not isinstance(func.value, ast.Name)
            ):
                continue
            # Narrow a dynamic method hint using the receiver spelling. Never
            # pick a winner among competing owners or claim a resolved edge.
            receiver = words(func.value.id)
            owners = {
                owner
                for owner in imported
                if owner[:1].isupper() and receiver & words(owner)
            }
            if not owners:
                continue
            matches = [
                m for m in self.methods.get(name, ()) if m.name.split(".")[0] in owners
            ]
            if len(matches) == 1:
                yield 0, matches[0], "method_name", node.lineno, ""


def flow(session, refs):
    """Return deterministic, inspectable ranges with call lines in the input file."""
    if session.catalog is None:
        raise ValueError("Flow requires a prepared catalog")
    origins = [(ref, session._dereference(ref)) for ref in refs]
    selected = {session._handle(loc) for _, loc in origins}
    candidates = _Candidates(session)
    leads = {}
    for index, (ref, origin) in enumerate(origins):
        terms = session.terms.get(ref, set())
        for tier, target, kind, line, via in candidates.neighbors(origin):
            key = session._handle(target)
            if key in selected:
                continue
            score = (
                tier,
                target.end - target.start if kind == "method_name" else 0,
                index,
                -len(words(target.name) & terms),
                line,
                target.path,
                target.start,
                target.name,
            )
            if key not in leads or score < leads[key][0]:
                leads[key] = score, ref, kind, line, via, target

    for _, ref, kind, line, via, target in sorted(
        leads.values(), key=lambda row: row[0]
    ):
        session.check_time()
        session._read(target)
        yield (
            dict(
                origin=ref,
                match=kind,
                line=line,
                via=via,
                path=target.path,
                ref=session._handle(target),
                span=[target.start, target.end],
                name=target.name,
            ),
            target,
        )
