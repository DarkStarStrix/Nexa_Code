"""Read-only per-request trace. Discovery nominates, only verified syntax links."""

import ast
from collections import deque
from itertools import zip_longest
import re

from nexa_code.navigation import FUNCTION, DEFINITION, Stop, imported
from nexa_code.pairing import dotted
from nexa_code.receivers import replaced_method
from nexa_code.retrieval import is_test_path
from experimental.dependencies import trace
from .connect_pack import Unit, pack
from .connect_config import launch_slice, selected_command
from .connect_source import (
    ASSIGN,
    EXIT,
    GUARDS,
    Frame,
    enclosing,
    fields,
    header,
    location,
    modules,
    parts,
    start,
    terms,
)
from .search import search, words


def instance_override(method, name):
    """Instance writes can mask a plain method even on a known class."""
    params = method.args.posonlyargs + method.args.args
    if not params:
        return False
    receiver = params[0].arg
    if replaced_method(method, name, float("inf"), receiver):
        return True
    return any(
        isinstance(n, ast.Call)
        and dotted(n.func) == "setattr"
        and n.args
        and dotted(n.args[0]) == receiver
        for n in ast.walk(method)
    )


class Planner:
    def __init__(self, session, sid, question, symbols, tests):
        self.session, self.sid = session, sid
        self.catalog, self.q = session.catalog, session.q
        self.question, self.symbols, self.tests = question, symbols, tests
        self.query = terms(question) | {s.casefold() for s in symbols}
        self.required = {"origin", "binding", "effect"}
        if tests:
            self.required.add("test")
        if GUARDS.intersection(re.findall(r"\b\w+\b", question.casefold())):
            self.required.add("guard")
        self.units = []
        self.gaps = set()
        self.quotes = {}
        self.labels = {}
        self.frames = {}
        self.queue = deque()
        self.visited = set()
        self.attempts = {}
        self.capped = False
        self.origin = None
        self.origin_gap = None
        self.prefix = session.scope + "/" if session.scope else ""

        self.relations = set()
        self.neighbors = {}
        self.seen_modules = set()

    def cap(self):
        self.capped = True
        self.gaps.add(("binding", "work_cap", None))

    def eligible(self, path):
        return path.startswith(self.prefix) and path.endswith(".py")

    def load(self, path):
        if not self.eligible(path):
            return None
        return self.q.load(path)

    def frame(self, src, node, *, test=False):
        if node is None or not src or not src.tree:
            return None
        loc = location(src, node)
        if loc not in self.frames:
            if len(self.frames) >= (60 if self.tests and not test else 64):
                self.cap()
                return None
            self.frames[loc] = Frame(src, node, self.query)
        return self.frames[loc]

    def quote(self, src, loc, a, b):
        if not loc.start <= a <= b <= loc.end:
            raise ValueError("Citation outside authorization")
        key = (loc.path, a, b)
        if key not in self.quotes:
            data = self.session._read(loc)
            raw = b"\n".join(data.lines[a - 1 : b])
            try:
                text, encoding = raw.decode(), "utf-8"
            except UnicodeDecodeError:
                text, encoding = raw.decode("latin-1"), "latin-1"
            self.quotes[key] = (
                dict(
                    ref=self.session._handle(loc),
                    start=a,
                    end=b,
                    encoding=encoding,
                    text=text,
                ),
                loc,
            )
        return key

    def site(self, f, node, end=None):
        key = self.quote(
            f.src, f.loc, start(node), end if end is not None else header(node)
        )
        self.labels[key] = f.matches.get(node, words(f.loc.name) & self.query)
        return key

    def matches(self, key):
        return self.labels.get(key, set())

    def submit(self, unit):
        if not unit.sites:
            return
        if len(self.units) >= 256:
            self.cap()
            return
        if any(g[1] == "work_cap" for g in unit.gaps):
            self.cap()
        if len(self.relations | unit.edges) > 256:
            self.cap()
            return
        self.relations.update(unit.edges)
        for key in unit.sites:
            unit.terms.update(self.matches(key))
        self.units.append(unit)

    def seeds(self):
        rev = self.session.rev
        scope = self.session.scope

        def stream(symbols, text):
            return [
                loc
                for loc, _ in search(
                    rev, scope, self.question, symbols, 32, self.catalog, text
                )
                if self.eligible(loc.path) and not is_test_path(loc.path)
            ]

        exact = []
        if self.symbols:
            from nexa_code.retrieval import find_symbols_at
            from .search import Location

            results = find_symbols_at(rev, self.symbols, scope, 8)
            for i, name in enumerate(self.symbols):
                rows = [
                    r
                    for r in results[name]["matches"]
                    if self.eligible(r["path"]) and not is_test_path(r["path"])
                ]
                if i == 0 and (len(rows) != 1 or results[name]["truncated"]):
                    self.origin_gap = "ambiguous" if rows else "no_match"
                for r in rows:
                    exact.append(
                        Location(
                            r["path"],
                            r["blob"],
                            r["qualified_name"],
                            r["start_line"],
                            r["end_line"],
                        )
                    )
        defs = self.catalog.match(rev, scope, words(self.question), 64)
        defs = [x for x in defs if self.eligible(x.path) and not is_test_path(x.path)]
        text = stream((), True)
        seeds = {}
        for batch in zip_longest(exact[:8], defs[:8], text[:8]):
            for loc in batch:
                if loc:
                    seeds.setdefault((loc.path, loc.blob, loc.start, loc.end), loc)
        self.q.locate(*(loc.path for loc in seeds.values()))
        for loc in seeds.values():
            src = self.load(loc.path)
            if not src or not src.tree:
                continue
            if src.entry.oid != loc.blob:
                raise ValueError("Invalid seed")
            node = enclosing(src, loc.start)
            if node is None:
                node = next(
                    (s for s in src.tree.body if loc.start <= s.lineno <= loc.end), None
                )
            frame = self.frame(src, node)
            if frame:
                yield frame

    def resolve(self, f, call):
        if call in self.attempts:
            return self.attempts[call]
        if len(self.attempts) >= 128 or self.neighbors.get(f.loc, 0) >= 12:
            self.cap()
            return None, (), "work_cap"
        self.neighbors[f.loc] = self.neighbors.get(f.loc, 0) + 1
        self.attempts[call] = (None, (), "dynamic")
        # Resolution uses the same binding checks as dependency navigation.
        edge, target = trace(self.session, f.src, call)
        if not target:
            reason = "dynamic"
            try:
                route, _ = imported(
                    f.src,
                    f.node if isinstance(f.node, DEFINITION) else f.src.tree,
                    dotted(call.func),
                    call.lineno,
                )
                if (
                    route
                    and self.prefix
                    and not route.replace(".", "/").startswith(self.prefix)
                ):
                    reason = "out_of_scope"
                elif route:
                    reason = "unresolved_binding"
            except Stop:
                if "ambiguous" in edge["reason"]:
                    reason = "ambiguous"
            self.attempts[call] = (None, (), reason)
            return self.attempts[call]
        dest, fn = target
        if isinstance(call.func, ast.Attribute):
            owner = next(
                (
                    n
                    for n in dest.tree.body
                    if isinstance(n, ast.ClassDef) and fn in n.body
                ),
                None,
            )
            if owner and (
                owner.bases
                or any(
                    isinstance(n, FUNCTION)
                    and (
                        n.name in {"__new__", "__getattribute__"}
                        or instance_override(n, fn.name)
                    )
                    for n in owner.body
                )
            ):
                return None, (), "dynamic"
        if not self.eligible(str(dest.path)) or is_test_path(str(dest.path)):
            return None, (), "out_of_scope"
        # A starred invocation can identify a callable, never a parameter handoff.
        if not is_test_path(f.loc.path) and (
            any(isinstance(a, ast.Starred) for a in call.args)
            or any(k.arg is None for k in call.keywords)
        ):
            return None, (), "unresolved_binding"
        via = []
        for path, line, _ in edge.get("via", ()):
            source = self.load(path)
            if not source:
                return None, (), "out_of_scope"
            owner = enclosing(source, line)
            if owner is None:
                return None, (), "unresolved_binding"
            stmt = next(
                (
                    s
                    for s in ast.walk(owner)
                    if isinstance(s, (ast.Import, ast.ImportFrom, *ASSIGN))
                    and s.lineno <= line <= s.end_lineno
                ),
                None,
            )
            if stmt is None:
                return None, (), "unresolved_binding"
            if (
                isinstance(stmt, ASSIGN)
                and isinstance(stmt.value, ast.Call)
                and any(isinstance(a, ast.Starred) for a in stmt.value.args)
            ):
                return None, (), "unresolved_binding"
            via.append(
                self.quote(
                    source, location(source, owner), stmt.lineno, stmt.end_lineno
                )
            )
        target = self.frame(dest, fn)
        self.attempts[call] = (target, tuple(via), None if target else "work_cap")
        return self.attempts[call]

    def test_unit(self):
        count = 0
        for loc, names in self.catalog.references.candidates(
            self.origin.loc, self.session.scope
        ):
            if not is_test_path(loc.path) or not loc.name.split(".")[-1].startswith(
                "test"
            ):
                continue
            if count == 4:
                self.cap()
                break
            count += 1
            src = self.load(loc.path)
            if not src or not src.tree:
                continue
            f = self.frame(src, enclosing(src, loc.start), test=True)
            if not f:
                continue
            for i, s in enumerate(f.rows):
                for call in parts(s):
                    if (
                        not isinstance(call, ast.Call)
                        or dotted(call.func).split(".")[-1] not in names
                    ):
                        continue
                    dest, via, reason = self.resolve(f, call)
                    if dest != self.origin:
                        continue
                    check = next(
                        (
                            row
                            for row in f.rows[i + 1 :]
                            if isinstance(row, ast.Assert)
                            and f.control[row] == f.control[s]
                        ),
                        None,
                    )
                    if not check:
                        expectation = next(
                            (
                                n
                                for n in f.rows
                                if isinstance(n, ast.With)
                                and s in n.body
                                and any(
                                    isinstance(v, ast.Call)
                                    and dotted(v.func)
                                    in ("pytest.raises", "self.assertRaises")
                                    for v in parts(n)
                                )
                            ),
                            None,
                        )
                        if expectation:
                            assertion = self.site(f, expectation)
                        else:
                            continue
                    end = check.end_lineno if check else 0
                    for row in f.rows[f.rows.index(check) + 1 :] if check else ():
                        if (
                            not isinstance(row, ast.Assert)
                            or row.lineno != end + 1
                            or row.end_lineno - check.lineno > 12
                        ):
                            break
                        end = row.end_lineno
                    for row in f.node.body:
                        if (
                            row.lineno == end + 1
                            and isinstance(row, ast.With)
                            and any(
                                dotted(n.func).endswith(".raises")
                                for n in parts(row)
                                if isinstance(n, ast.Call)
                            )
                            and any(
                                isinstance(n, ast.Call)
                                and dotted(n.func).split(".")[-1] in names
                                for n in ast.walk(row)
                            )
                        ):
                            end = row.end_lineno
                    unit = Unit()
                    a = unit.add(self.site(f, s), "test")
                    assertion = unit.add(
                        self.site(f, check, end) if check else assertion, "test"
                    )
                    if any(isinstance(x, ast.Starred) for x in call.args) or any(
                        x.arg is None for x in call.keywords
                    ):
                        unit.gaps.add(("binding", "unresolved_binding", a))
                    b = unit.add(self.site(self.origin, self.origin.node), "origin")
                    for k in via:
                        unit.add(k, "binding")
                    unit.link("test_call", a, b, *via, assertion)
                    self.submit(unit)
                    return
        self.gaps.add(("test", "no_match", None))

    def guard(self, u, f, s, key):
        for condition, polarity in (*f.control[s], *((p, False) for p in f.exits[s])):
            self.required.add("guard")
            guard = u.add(self.site(f, condition), "guard")
            u.link("guard", guard, key)
            u.outcomes.add((guard, polarity))
            opposite = condition.orelse if polarity else condition.body
            if not opposite:
                after = next(
                    (
                        r
                        for r in f.rows
                        if r.lineno > condition.end_lineno
                        and f.control[r] == f.control[condition]
                    ),
                    None,
                )
                if after and isinstance(condition.body[-1], EXIT):
                    opposite = [after]
                elif after:
                    u.add(self.site(f, after), "binding")
                    u.outcomes.add((guard, not polarity))
                else:
                    u.gaps.add(("guard", "missing_link", guard))
            if opposite:
                other = opposite[-1]
                if isinstance(other, ast.If):
                    u.gaps.add(("guard", "unsupported", guard))
                if isinstance(other, EXIT) and len(opposite) > 1:
                    # Include the competing branch's receipt or reason, not just its exit.
                    alt = self.quote(f.src, f.loc, opposite[0].lineno, other.end_lineno)
                else:
                    alt = self.site(f, other)
                u.add(alt, "effect" if isinstance(other, EXIT) else "binding")
                u.link("guard", guard, alt)
                u.outcomes.add((guard, not polarity))
            self.values(u, f, condition, guard)
        if any(isinstance(n, ast.IfExp) for n in parts(s)):
            self.required.add("guard")
            u.add(key, "guard")
            u.outcomes.update(((key, False), (key, True)))
        if s in f.unsupported or any(
            isinstance(
                n,
                (
                    ast.BoolOp,
                    ast.Lambda,
                    ast.GeneratorExp,
                    ast.ListComp,
                    ast.DictComp,
                    ast.SetComp,
                ),
            )
            for n in parts(s)
        ):
            u.gaps.add(("guard", "unsupported", key))

    def values(self, u, f, s, key, seen=None):
        seen = set() if seen is None else seen
        if s in seen:
            return
        seen.add(s)
        for name in sorted(f.uses[s]):
            writer = f.reaching(s, name)
            if writer is None:
                if name in f.writes or name in f.params:
                    prior = [x for x in f.writes.get(name, ()) if x.lineno < s.lineno]
                    if prior or name in f.params:
                        u.gaps.add(("binding", "ambiguous", key))
                        for w in prior[:2]:
                            if isinstance(w, (*ASSIGN, ast.AugAssign, ast.Delete)):
                                alt = u.add(self.site(f, w), "binding")
                                for cond, positive in f.control[w]:
                                    self.required.add("guard")
                                    guard = u.add(self.site(f, cond), "guard")
                                    u.link("guard", guard, alt)
                                    u.outcomes.add((guard, positive))
                        if len(prior) > 2:
                            self.cap()
                continue
            source = u.add(self.site(f, writer), "binding")
            if writer == f.node and f == self.origin and not self.origin_gap:
                u.add(source, "origin")
            u.link("local_value", source, key)
            if writer != f.node:
                if isinstance(writer.value, ast.Call) and any(
                    isinstance(v, (ast.Attribute, ast.Subscript))
                    and isinstance(v.value, ast.Name)
                    and v.value.id == name
                    for v in parts(s)
                ):
                    u.gaps.add(("binding", "unresolved_binding", key))
                self.values(u, f, writer, source, seen)
                if any(isinstance(n, ast.IfExp) for n in parts(writer)):
                    u.add(source, "guard")
                    self.required.add("guard")
                    u.outcomes.update(((source, True), (source, False)))

    def module(self, f, s, mod, depth, site=None):
        if (s, mod) in self.seen_modules:
            return
        self.seen_modules.add((s, mod))
        u = Unit()
        a = u.add(site or self.site(f, s), "binding")
        if mod is None:
            u.gaps.add(("binding", "dynamic", a))
        else:
            stem = mod.replace(".", "/")
            paths = [
                path
                for path in (stem + ".py", stem + "/__main__.py")
                if self.eligible(path)
            ]
            self.q.locate(*paths)
            found = [p for p in paths if self.q.entries.get(p)]
            if len(found) != 1:
                why = (
                    "out_of_scope"
                    if not paths
                    else "ambiguous"
                    if found
                    else "no_match"
                )
                u.gaps.add(("binding", why, a))
            else:
                src = self.load(found[0])
                entries = (
                    [
                        n
                        for n in src.tree.body
                        if isinstance(n, ast.If)
                        and ast.unparse(n.test) == "__name__ == '__main__'"
                    ]
                    if src and src.tree
                    else []
                )
                if len(entries) == 1 and (entry := self.frame(src, entries[0])):
                    b = u.add(
                        self.site(entry, entry.node, entry.node.end_lineno), "binding"
                    )
                    u.link("module_arg", a, b)
                else:
                    u.gaps.add(("binding", "unresolved_binding", a))
        self.submit(u)

    def handoff(self, u, a, target, call, b, via):
        params = target.node.args
        formal = params.posonlyargs + params.args
        if any(
            isinstance(p, ast.ClassDef) and target.node in p.body
            for p in target.src.tree.body
        ):
            return
        if len(call.args) > len(formal) and not params.vararg:
            u.gaps.add(("binding", "unresolved_binding", a))
            return
        bound = {v.arg for v in formal[: len(call.args)]}
        for kw in call.keywords:
            if kw.arg in bound:
                u.gaps.add(("binding", "ambiguous", a))
                return
            if kw.arg in {p.arg for p in params.args + params.kwonlyargs}:
                bound.add(kw.arg)
            elif not params.kwarg:
                u.gaps.add(("binding", "unresolved_binding", a))
                return
        required = {arg.arg for arg in formal[: len(formal) - len(params.defaults)]}
        required.update(
            arg.arg
            for arg, default in zip(params.kwonlyargs, params.kw_defaults)
            if default is None
        )
        if required - bound:
            u.gaps.add(("binding", "unresolved_binding", a))
            return
        for row in target.rows:
            if row in target.unsupported:
                continue
            if any(
                target.reaching(row, name) == target.node
                for name in sorted(target.uses[row] & bound)
            ):
                dest = u.add(
                    self.site(target, row),
                    "guard"
                    if isinstance(row, ast.If)
                    else "effect"
                    if isinstance(row, EXIT)
                    else "binding",
                )
                u.link("local_value", a, dest, *via, b)
                self.guard(u, target, row, dest)
                break

    def forward(self, f, s, depth):
        work = [n for n in parts(s) if isinstance(n, ast.Call)]
        if len(work) > 12:
            self.cap()
        for call in sorted(
            work,
            key=lambda c: (
                -len(words(dotted(c.func)) & self.query),
                c.lineno,
                c.col_offset,
            ),
        )[:12]:
            if depth >= 3:
                self.cap()
                return
            target, via, why = self.resolve(f, call)
            u = Unit()
            a = u.add(
                self.site(f, s),
                "effect" if isinstance(s, (*EXIT, ast.Expr)) else "binding",
            )
            self.guard(u, f, s, a)
            if not target:
                u.gaps.add(("binding", why, a))
            else:
                b = u.add(self.site(target, target.node), "binding")
                for k in via:
                    u.add(k, "binding")
                u.link("call", a, b, *via)
                self.handoff(u, a, target, call, b, via)
                self.queue.append((target, depth + 1))
            self.submit(u)

    def reverse(self, f, depth, compact=False):
        """Nominated callers are not edges until the forward resolver agrees."""
        if not isinstance(f.node, FUNCTION) or depth >= 3:
            return
        pairs = [
            (loc, names)
            for loc, names in self.catalog.references.candidates(
                f.loc, self.session.scope
            )
            if self.eligible(loc.path) and not is_test_path(loc.path)
        ]
        if len(pairs) > 12:
            self.cap()
        ordered = sorted(
            pairs,
            key=lambda x: (-len(self.query & words(x[0].name)), x[0].path, x[0].start),
        )
        self.q.locate(*(loc.path for loc, _ in ordered[:12]))
        for loc, names in ordered[:12]:
            src = self.load(loc.path)
            if not src or not src.tree:
                continue
            caller = self.frame(src, enclosing(src, loc.start))
            if not caller or caller == f:
                continue
            sites = []
            for s in caller.rows:
                for call in parts(s):
                    if (
                        isinstance(call, ast.Call)
                        and dotted(call.func).split(".")[-1] in names
                    ):
                        sites.append((s, call))
            if len(sites) > 12:
                self.cap()
            for s, call in sorted(sites, key=lambda x: caller.rank(x[0]))[:12]:
                resolved, via, _ = self.resolve(caller, call)
                if resolved != f:
                    continue
                u = Unit()
                a = u.add(self.site(caller, s), "binding")
                b = u.add(self.site(f, f.node), "binding")
                for k in via:
                    u.add(k, "binding")
                u.link("call", a, b, *via)
                if compact:
                    for guard, polarity in caller.control[s]:
                        k = u.add(self.site(caller, guard), "guard")
                        u.link("guard", k, a)
                        if not guard.orelse:
                            after = next(
                                (r for r in caller.rows if r.lineno > guard.end_lineno),
                                None,
                            )
                            if after:
                                u.add(self.site(caller, after), "binding")
                        for other in caller.rows:
                            if (
                                isinstance(other, ast.If)
                                and other != guard
                                and any(
                                    isinstance(n, ast.Call)
                                    and dotted(n.func)
                                    and any(
                                        isinstance(m, ast.Call)
                                        and dotted(n.func) == dotted(m.func)
                                        for m in parts(guard)
                                    )
                                    for n in parts(other)
                                )
                            ):
                                for child in other.body:
                                    if any(
                                        isinstance(v, ast.Call)
                                        and dotted(v.func) == dotted(call.func)
                                        for v in parts(child)
                                    ):
                                        u.add(
                                            self.site(caller, other, child.end_lineno),
                                            "guard",
                                            "binding",
                                        )
                                        break
                                break
                else:
                    self.guard(u, caller, s, a)
                self.submit(u)
                if caller.matches[s]:
                    break

    def field_neighbors(self, seeds, group=None):
        producers = {}
        for s in self.origin.rows:
            for field, writes in fields(s):
                if (
                    writes
                    and field.isidentifier()
                    and (not group or group[1] <= s.lineno <= group[2])
                ):
                    producers.setdefault(field, s)
        if not producers:
            return
        # Search independently for field spelling, then inspect only nominated
        # locations. Never scan every definition in a hit file.
        pool = dict.fromkeys(f for f in seeds if f != self.origin)
        more = []
        for field in list(producers)[:4]:
            for loc, _ in search(
                self.session.rev, self.session.scope, field, (), 8, self.catalog, True
            ):
                if self.eligible(loc.path) and not is_test_path(loc.path):
                    more.append(loc)
        self.q.locate(*(loc.path for loc in more))
        for loc in more:
            src = self.load(loc.path)
            if not src or not src.tree:
                continue
            node = enclosing(src, loc.start)
            if node and isinstance(node, FUNCTION) and node != self.origin.node:
                frame = self.frame(src, node)
                if frame:
                    pool.setdefault(frame, None)
        candidates = []
        for f in pool:
            for s in f.rows:
                for field, write in fields(s):
                    if field not in producers or write:
                        continue
                    score = len(words(field) & self.query) + int(
                        isinstance(s, ast.Assign) and isinstance(s.value, ast.IfExp)
                    )
                    candidates.append(
                        ((-score, f.loc.path, s.lineno, s.col_offset, field), f, s)
                    )
        if candidates:
            rank, f, row = min(candidates, key=lambda r: r[0])
            if group and selected_command(self, f, row, group):
                return
            u = Unit()
            a = u.add(group or self.site(self.origin, producers[rank[-1]]), "binding")
            b = u.add(self.site(f, row), "binding")
            u.link("field_match", a, b)
            self.guard(u, f, row, b)
            self.submit(u)
            self.queue.append((f, 1))

    def defaults(self, f):
        if not isinstance(f.node, FUNCTION):
            return
        for expr in (*f.node.args.defaults, *f.node.args.kw_defaults):
            if expr is None:
                continue
            for n in ast.walk(expr):
                name = dotted(n)
                if not name or not isinstance(n, (ast.Name, ast.Attribute)):
                    continue
                owner, _, key = name.rpartition(".")
                scope = f.src.tree
                if owner:
                    classes = [
                        c
                        for c in scope.body
                        if isinstance(c, ast.ClassDef) and c.name == owner
                    ]
                    if len(classes) != 1:
                        continue
                    scope = classes[0]
                for s in scope.body:
                    if not isinstance(s, ASSIGN) or s.lineno >= f.node.lineno:
                        continue
                    targets = s.targets if isinstance(s, ast.Assign) else [s.target]
                    if any(isinstance(t, ast.Name) and t.id == key for t in targets):
                        u = Unit()
                        a = u.add(
                            self.quote(
                                f.src, location(f.src, s), s.lineno, s.end_lineno
                            ),
                            "binding",
                        )
                        u.gaps.add(("binding", "unresolved_binding", a))
                        self.submit(u)

    def study(self, f, depth):
        """Select effects before walking their incoming values and conditionals."""
        initial = f == self.origin
        entry = self.site(f, f.node)
        if initial:
            self.defaults(f)
            unit = Unit()
            unit.add(entry, "origin" if not self.origin_gap else "binding")
            if f.params:
                unit.add(entry, "binding")
            if getattr(f.node, "decorator_list", ()):
                unit.gaps.add(("binding", "dynamic", entry))
            self.submit(unit)
        if isinstance(f.node, ast.ClassDef):
            for row in sorted(f.rows, key=f.rank):
                if isinstance(row, ASSIGN) and f.matches[row]:
                    u = Unit()
                    u.add(
                        entry,
                        "origin" if initial and not self.origin_gap else "binding",
                    )
                    u.add(self.site(f, row), "binding", "effect")
                    self.submit(u)
            return
        sinks = []
        for row in f.rows:
            if isinstance(row, DEFINITION):
                continue
            assignments = isinstance(row, ASSIGN)
            if not isinstance(
                row, (*EXIT, ast.Expr, ast.With, ast.AsyncWith, *ASSIGN, ast.AugAssign)
            ):
                continue
            if (
                assignments
                and not any(isinstance(n, (ast.Call, ast.IfExp)) for n in parts(row))
                and not f.matches[row]
            ):
                continue
            if not (
                f.matches[row]
                or isinstance(row, EXIT)
                or f.uses[row] & (f.params | f.writes.keys())
                or len(f.rows) <= 4
            ):
                continue
            sinks.append(row)
        if sum(isinstance(p, ast.Call) for n in f.rows for p in parts(n)) > 128:
            self.cap()
        picked = sorted(sinks, key=f.rank)[:2]
        if len(sinks) > 2 and not any(
            not isinstance(row, ast.Raise) and not f.control[row] for row in picked
        ):
            fallback = next((s for s in reversed(sinks) if not f.control[s]), None)
            if fallback and f.exits[fallback]:
                picked[-1] = fallback
        if not picked and not isinstance(f.node, DEFINITION):
            picked = [f.node]
        # Independent effects keep their respective control and data prerequisites.
        for s in picked:
            u = Unit()
            key = u.add(self.site(f, s), "effect")
            if (
                initial
                and not self.origin_gap
                and not f.params
                and isinstance(f.node, FUNCTION)
            ):
                u.add(key, "origin")
            if isinstance(s, ASSIGN):
                u.add(key, "binding")
            if isinstance(f.node, FUNCTION) and s.lineno == f.node.lineno:
                u.gaps.add(("binding", "missing_link", key))
            self.values(u, f, s, key)
            self.guard(u, f, s, key)
            self.submit(u)
            for row in f.rows:
                if (
                    (f.loc.path, start(row), header(row)) in u.sites
                    and row not in self.visited
                    and not isinstance(row, ast.If)
                ):
                    self.visited.add(row)
                    self.forward(f, row, depth)
        for row in f.rows:
            for mod in modules(row):
                if len(self.seen_modules) >= 12:
                    self.cap()
                    break
                if depth == 3:
                    self.cap()
                else:
                    self.module(f, row, mod, depth)
        if initial or depth == 1:
            self.reverse(f, depth)

    def plan(self):
        seeds = list(dict.fromkeys(self.seeds()))
        if self.origin_gap:
            self.gaps.add(("origin", self.origin_gap, None))
        if not seeds:
            return pack(self)
        self.origin = seeds[0]
        self.queue.append((self.origin, 0))
        if self.tests and not self.origin_gap:
            self.test_unit()
        if not self.origin_gap and launch_slice(self, seeds):
            return pack(self)
        self.field_neighbors(seeds)
        # A module named by a literal can nominate implementation statements,
        # but cannot establish dispatch. Keep the module boundary uncertain.
        targets = {m for row in self.origin.rows for m in modules(row) if m}
        for f in seeds[1:]:
            if f.loc.path.removesuffix(".py").replace("/", ".") in targets and len(
                words(f.loc.name) & self.query
            ):
                self.queue.append((f, 1))
                break
        while self.queue:
            self.session.check_time()
            f, depth = self.queue.popleft()
            if f.loc in self.visited:
                continue
            self.visited.add(f.loc)
            self.study(f, depth)
        return pack(self)
