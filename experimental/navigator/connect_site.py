"""One caller-selected dependency. No seed search, fan-out or global packing."""

import ast
from collections import Counter
from itertools import islice

from nexa_code.evidence import result_size
from nexa_code.navigation import FUNCTION, Stop, imported
from nexa_code.pairing import dotted
from .budget import connected_reply
from .connect_pack import Unit
from .connect_source import enclosing, header, location, parts, written


def literal_candidates(plan, target):
    """Include small module defaults as context only. Never infer a value edge."""
    names = {
        n.id
        for n in ast.walk(target.node)
        if isinstance(n, ast.Name)
        and isinstance(n.ctx, ast.Load)
        and n.id.isupper()
        and n.id not in target.params
        and n.id not in target.writes
    }
    if not names:
        return
    body = target.src.tree.body
    counts = Counter(name for stmt in body for name in written(stmt))
    for stmt in body:
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and stmt.targets[0].id in names
            and counts[stmt.targets[0].id] == 1
            and isinstance(stmt.value, ast.Constant)
            and stmt.end_lineno < target.loc.start
        ):
            loc = location(target.src, stmt)
            yield plan.quote(target.src, loc, loc.start, loc.end)


def relative_candidate(plan, frame, call):
    """A relative import can locate source even when dispatch is unprovable."""
    if not isinstance(call.func, ast.Name):
        return None, ()
    src = frame.src
    try:
        route, stmt = imported(src, frame.node, call.func.id, call.lineno)
    except Stop:
        return None, ()
    if not (
        route
        and isinstance(stmt, ast.ImportFrom)
        and stmt in src.tree.body
        and stmt.level
        and stmt.module
        and stmt.end_lineno < call.lineno
    ):
        return None, ()
    # Preserve literal checkout directories, including non-package source roots.
    # Never search globally by the final name or choose between two modules.
    base = src.path.parents[stmt.level - 1].joinpath(*stmt.module.split("."))
    paths = [str(base.with_suffix(".py")), str(base / "__init__.py")]
    plan.q.locate(*paths)
    present = [p for p in paths if plan.q.entries.get(p)]
    if len(present) != 1:
        return None, ()
    other = plan.load(present[0])
    if not other or not other.tree:
        return None, ()
    leaf = route.rsplit(".", 1)[-1]
    matches = [n for n in other.tree.body if isinstance(n, FUNCTION) and n.name == leaf]
    if len(matches) != 1:
        return None, ()
    binding = plan.quote(src, location(src, stmt), stmt.lineno, stmt.end_lineno)
    return plan.frame(other, matches[0]), (binding,)


def read_site(plan, site, limit):
    session = plan.session
    loc = session._dereference(site["ref"])
    line = site["line"]
    base = dict(
        version="connect.v1",
        repo=session.rev.repo,
        sha=session.rev.sha,
        scope=session.scope,
        session=plan.sid,
    )

    def missing(reason):
        return connected_reply(
            base,
            plan.required,
            {},
            (),
            {("binding", reason, None)},
            reason in ("byte_cap", "work_cap"),
        )

    src = plan.load(loc.path)
    if not src or not src.tree:
        return missing("unsupported")
    if src.entry.oid != loc.blob:
        raise ValueError("Stale call reference")
    owner = enclosing(src, line)
    if not isinstance(owner, FUNCTION):
        return missing("unsupported")
    frame = plan.frame(src, owner)
    matches = [
        (row, call)
        for row in frame.rows
        if not isinstance(row, (ast.ClassDef, *FUNCTION))
        and row.lineno <= line <= header(row)
        for call in parts(row)
        if isinstance(call, ast.Call)
        and call.lineno == line
        and ("callee" not in site or dotted(call.func) == site["callee"])
    ]
    if len(matches) != 1:
        return missing("ambiguous" if matches else "no_match")
    row, call = matches[0]
    if row.lineno < loc.start or header(row) > loc.end:
        return missing("unsupported")
    target, via, why = plan.resolve(frame, call)
    if not target and why == "unresolved_binding":
        target, via = relative_candidate(plan, frame, call)
    # Keep the selected statement and every binding together. Only a full
    # definition or a complete header is admissible for the destination.
    call_range = (row.lineno, header(row))
    ranges = []
    if loc.start <= frame.loc.start and frame.loc.end <= loc.end:
        if frame.loc.end - frame.loc.start < 16:
            ranges.append((frame.loc.start, frame.loc.end))
        if row in owner.body and header(row) - frame.loc.start < 16:
            ranges.append((frame.loc.start, header(row)))
    ranges.append(call_range)

    def offer(bounds, dest, clipped, defaults=()):
        a, b = bounds
        unit = Unit()
        origin = unit.add(plan.quote(src, loc, a, b), "origin")
        if dest:
            for key in (*via, dest):
                if key[0] == loc.path and key[1] <= b and key[2] >= a:
                    return None
                unit.add(key, "binding")
            if why:
                unit.gaps.update(("binding", why, key) for key in (origin, dest))
            else:
                unit.link("call", origin, dest, *via)
            for key in defaults:
                unit.add(key, "binding")
                unit.gaps.add(("binding", "unresolved_binding", key))
            # Prove only dispatch to this definition. Reading the implementation
            # cannot certify which branch runs or which result reaches the caller.
            unit.gaps.add(("effect", "byte_cap" if clipped else "missing_link", dest))
        else:
            unit.gaps.add(("binding", why or "byte_cap", origin))
        if frame.control[row] or frame.exits[row] or row in frame.unsupported:
            unit.gaps.add(("guard", "missing_link", origin))
        blocks = {
            k: (dict(plan.quotes[k][0], roles=sorted(roles)), plan.quotes[k][1])
            for k, roles in unit.sites.items()
        }
        reply, refs = connected_reply(
            base,
            plan.required,
            blocks,
            unit.edges,
            unit.gaps,
            clipped or plan.q.capped or plan.capped,
        )
        if result_size(reply) <= limit:
            return reply, refs

    if target:
        defaults = tuple(islice(literal_candidates(plan, target), 4))
        for end in dict.fromkeys((target.loc.end, header(target.node))):
            dest = plan.site(target, target.node, end)
            if end == target.loc.end and defaults:
                for bounds in dict.fromkeys(ranges):
                    if result := offer(bounds, dest, False, defaults):
                        return result
            for bounds in dict.fromkeys(ranges):
                if result := offer(bounds, dest, end != target.loc.end):
                    return result
    return offer(call_range, None, bool(target)) or missing("byte_cap")
