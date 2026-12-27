"""Compact adjacent statements around literal launch configurations.

A module or field is only a lead. Neither imports nor object identity follow
from a string. Always retain that boundary even if all source fits.
"""

import ast

from nexa_code.navigation import FUNCTION
from nexa_code.pairing import dotted
from .connect_pack import Unit
from .connect_source import ASSIGN, EXIT, fields, modules, parts
from .search import words


def launch_slice(plan, seeds):
    f = plan.origin
    if not isinstance(f.node, FUNCTION):
        return False
    literals = [
        (row, m)
        for row in f.node.body
        for m in modules(row)
        if m and isinstance(row, ast.Assign)
    ]
    if len(literals) != 1:
        return False
    first, mod = literals[0]
    if len(first.targets) != 1 or not isinstance(first.targets[0], ast.Name):
        return False
    key = first.targets[0].id
    uses = [
        s for s in f.node.body if key in f.uses.get(s, ()) and isinstance(s, ast.Expr)
    ]
    if not uses or not any(any(write for _, write in fields(s)) for s in uses):
        return False
    # The producer and the competing invocations are an indivisible unit.
    last = uses[-1]
    if any(
        isinstance(s, ast.If)
        for s in f.node.body
        if first.lineno < s.lineno < last.lineno
    ):
        return False
    unit = Unit()
    head = unit.add(plan.site(f, f.node), "origin", "binding")
    group = unit.add(plan.site(f, first, last.end_lineno), "binding", "effect")
    unit.terms.update(set.union(*(f.matches[s] for s in uses)))
    unit.gaps.add(("binding", "unresolved_binding", group))
    plan.submit(unit)
    plan.module(f, first, mod, 0, site=group)
    # Include validation guards and input/output mutations for declaration queries.
    if plan.query & {
        "input",
        "output",
        "declare",
        "require",
        "configuration",
        "config",
    }:
        for row in f.node.body:
            if first.lineno <= row.lineno <= last.lineno:
                continue
            if isinstance(row, ast.If) and isinstance(row.body[-1], EXIT):
                u = Unit()
                a = u.add(plan.site(f, row), "guard")
                b = u.add(plan.site(f, row.body[-1]), "effect")
                u.link("guard", a, b)
                for name in sorted(f.params & f.uses[row]):
                    if f.reaching(row, name) == f.node:
                        u.add(head, "origin", "binding")
                        u.link("local_value", head, a)
                plan.submit(u)
            if (
                isinstance(row, (ast.Expr, *ASSIGN))
                and f.matches.get(row)
                and any(isinstance(n, ast.Subscript) for n in parts(row))
            ):
                u = Unit()
                # Keep the contiguous producer chain leading to a mutation.
                # A name dependency does not prove the shape of a returned object.
                left = row
                needed = set(f.uses[row])
                for prior in reversed(f.node.body[: f.node.body.index(row)]):
                    if not isinstance(prior, ast.Assign) or len(prior.targets) != 1:
                        break
                    target = prior.targets[0]
                    if not isinstance(target, ast.Name) or target.id not in needed:
                        break
                    needed.discard(target.id)
                    needed.update(f.uses[prior])
                    left = prior
                u.add(plan.site(f, left, row.end_lineno), "binding", "effect")
                plan.submit(u)
        for dest in seeds:
            if dest.loc.path != mod.replace(".", "/") + ".py" or not isinstance(
                dest.node, FUNCTION
            ):
                continue
            if not (words(dest.loc.name) & plan.query):
                continue
            guards = [
                r
                for r in dest.rows
                if isinstance(r, ast.If)
                and isinstance(r.body[-1], ast.Raise)
                and dest.matches[r]
            ]
            if not guards:
                continue
            g = min(guards, key=dest.rank)
            if g.lineno - dest.loc.start > 28:
                continue
            u = Unit()
            u.add(plan.site(dest, dest.node, g.lineno - 1), "binding")
            a = u.add(plan.site(dest, g), "guard")
            b = u.add(plan.site(dest, g.body[-1]), "effect")
            u.link("guard", a, b)
            u.gaps.add(("binding", "unresolved_binding", a))
            plan.submit(u)
            for row in dest.rows:
                if row.lineno >= g.lineno or not dest.matches[row]:
                    continue
                for call in parts(row):
                    if not isinstance(call, ast.Call) or not (
                        words(dotted(call.func)) & plan.query
                    ):
                        continue
                    target, _, _ = plan.resolve(dest, call)
                    if not target:
                        continue
                    exits = [s for s in target.node.body if isinstance(s, ast.Return)]
                    if exits:
                        u = Unit()
                        end = exits[-1]
                        before = target.node.body[
                            max(0, target.node.body.index(end) - 1)
                        ]
                        a = u.add(
                            plan.site(
                                target,
                                before
                                if isinstance(before, (ast.Expr, *ASSIGN))
                                else end,
                                end.end_lineno,
                            ),
                            "effect",
                        )
                        u.gaps.add(("binding", "unresolved_binding", a))
                        plan.submit(u)
            break
    else:
        plan.field_neighbors(seeds, group)
    return True


def selected_command(plan, f, row, producer):
    """Trace a conditional field choice to a dispatch and earlier exits."""
    if (
        not isinstance(row, ast.Assign)
        or len(row.targets) != 1
        or not isinstance(row.targets[0], ast.Name)
        or not isinstance(row.value, ast.IfExp)
    ):
        return False
    name = row.targets[0].id
    calls = [
        s
        for s in f.rows
        if s.lineno > row.lineno
        and name in f.uses[s]
        and any(
            isinstance(n, ast.Call)
            and any(
                isinstance(a, ast.Name) and a.id == name
                for a in [*n.args, *(kw.value for kw in n.keywords)]
            )
            for n in parts(s)
        )
    ]
    if not calls:
        return False
    sink = calls[0]
    u = Unit()
    u.add(producer, "binding")
    source = u.add(plan.site(f, row), "binding", "guard")
    u.link("field_match", producer, source)
    target = u.add(plan.site(f, sink), "effect")
    u.gaps.add(("binding", "dynamic", target))
    if sink not in f.unsupported and f.reaching(sink, name) is row:
        u.link("local_value", source, target)
    for g in f.exits[sink]:
        if g.lineno > row.lineno and name not in f.uses[g]:
            continue
        a = u.add(plan.site(f, g), "guard")
        b = u.add(plan.site(f, g.body[0], g.body[-1].end_lineno), "effect")
        u.link("guard", a, b)
        u.link("guard", a, source if g.lineno < row.lineno else target)
        if f.reaching(g, name) is row:
            u.link("local_value", source, a)
        u.outcomes.update(((a, True), (a, False)))
    plan.submit(u)
    plan.reverse(f, 1, compact=True)
    return True
