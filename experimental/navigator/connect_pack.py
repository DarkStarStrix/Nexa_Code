"""Bounded search over evidence units. Each relation carries its own prerequisites."""

from dataclasses import dataclass, field
from nexa_code.evidence import result_size
from .budget import component, connected_reply


@dataclass
class Unit:
    sites: dict = field(default_factory=dict)
    edges: set = field(default_factory=set)
    gaps: set = field(default_factory=set)
    outcomes: set = field(default_factory=set)
    terms: set = field(default_factory=set)

    def add(self, key, *roles):
        self.sites.setdefault(key, set()).update(roles)
        return key

    def link(self, kind, a, b, *via):
        if a != b and len(via) <= 6 and len(set((a, b, *via))) == len(via) + 2:
            self.edges.add((kind, a, b, via))
        else:
            self.gaps.add(
                ("binding", "work_cap" if len(via) > 6 else "missing_link", a)
            )

    def merge(self, other):
        for k, v in other.sites.items():
            self.add(k, *v)
        self.edges.update(other.edges)
        self.gaps.update(other.gaps)
        self.outcomes.update(other.outcomes)
        self.terms.update(other.terms)


def coalesce(plan, units):
    """Merge overlaps only within one capability, then rebuild every endpoint."""
    groups = {}
    for key in sorted({k for u in units for k in u.sites}):
        loc = plan.quotes[key][1]
        slices = groups.setdefault(loc, [])
        if slices and slices[-1][1] >= key[1]:
            slices[-1][1] = max(slices[-1][1], key[2])
            slices[-1][2].append(key)
        else:
            slices.append([key[1], key[2], [key]])
    mapping = {}
    for loc, slices in groups.items():
        for a, b, keys in slices:
            if len(keys) > 1:
                merged = plan.quote(plan.session._read(loc), loc, a, b)
                mapping.update(dict.fromkeys(keys, merged))
    if not mapping:
        return
    for u in units:
        for k in list(u.sites):
            if k in mapping and mapping[k] != k:
                u.add(mapping[k], *u.sites.pop(k))
        u.gaps = {(role, why, mapping.get(k, k)) for role, why, k in u.gaps}
        old = u.edges
        u.edges = set()
        for kind, a, b, via in sorted(old):
            u.link(
                kind,
                mapping.get(a, a),
                mapping.get(b, b),
                *(mapping.get(k, k) for k in via),
            )
    plan.relations = {edge for u in units for edge in u.edges}


def pack(plan):
    if plan.q.capped:
        plan.cap()
    limit = plan.session.remaining
    base = dict(
        version="connect.v1",
        repo=plan.session.rev.repo,
        sha=plan.session.rev.sha,
        scope=plan.session.scope,
        session=plan.sid,
    )
    units = plan.units
    coalesce(plan, units)
    cache = {}
    original = tuple(units)
    all_keys = {k for unit in original for k in unit.sites}
    overflow = (
        len(all_keys) > 24
        or len({k[0] for k in all_keys}) > 12
        or len(plan.relations) > 32
    )

    def evaluate(ids):
        if ids in cache:
            return cache[ids]
        plan.session.check_time()
        combined = Unit()
        for index in sorted(ids):
            combined.merge(units[index])
        sites = combined.sites
        missing = not all_keys <= sites.keys() or not plan.relations <= combined.edges
        capped = (
            len(sites) > 24
            or len({k[0] for k in sites}) > 12
            or len(combined.edges) > 32
        )
        if capped:
            cache[ids] = None
            return None
        gaps = combined.gaps | plan.gaps
        for u in original:
            gaps.update(g for g in u.gaps if g[2] in sites)
        if missing:
            gaps.add(("binding", "work_cap" if overflow else "byte_cap", None))
        blocks = {
            k: (dict(plan.quotes[k][0], roles=sorted(v)), plan.quotes[k][1])
            for k, v in sites.items()
        }
        reply, refs = connected_reply(
            base, plan.required, blocks, combined.edges, gaps, missing or plan.capped
        )
        size = result_size(reply)
        if size > limit:
            cache[ids] = None
            return None
        spans = reply["spans"]
        roots = {i for i, s in enumerate(spans) if "origin" in s["roles"]}
        paths = component(reply["edges"], roots, directed=True) - roots
        joined = component(reply["edges"], roots, candidates=True)
        roles = {r for i in joined for r in spans[i]["roles"]}
        supported = sum("effect" in spans[i]["roles"] for i in paths)
        score = (
            -min(supported, max(1, len(combined.outcomes))),
            -len(plan.required & roles),
            -len(combined.outcomes),
            -len(combined.terms),
            sum(e["basis"] == "candidate" for e in reply["edges"]),
            size,
            tuple(sorted(sites)),
            tuple(sorted(combined.edges)),
        )
        cache[ids] = score, reply, refs
        return cache[ids]

    # Prefer complete traces. Split oversized bundles only at relation boundaries.
    whole = evaluate(frozenset(range(len(units))))
    if whole:
        return whole[1:]
    for u in list(units):
        if len(u.sites) > 1:
            for kind, a, b, via in sorted(u.edges):
                if kind == "guard" or any(
                    "guard" in roles for roles in u.sites.values()
                ):
                    continue
                part = Unit()
                for key in (a, b, *via):
                    part.add(key, *u.sites[key])
                part.link(kind, a, b, *via)
                part.terms.update(plan.matches(a) | plan.matches(b))
                units.append(part)
            for key, roles in u.sites.items():
                if "origin" in roles or "test" in roles:
                    part = Unit()
                    part.add(key, *roles)
                    part.terms.update(plan.matches(key))
                    units.append(part)
    beam = [frozenset()]
    for _ in range(6):
        options = set(beam)
        for ids in beam:
            have = {k for i in ids for k in units[i].sites}
            roles = {r for i in ids for rs in units[i].sites.values() for r in rs}

            def priority(i):
                u = units[i]
                needed = any((v & plan.required) - roles for v in u.sites.values())
                return (
                    not bool(have & u.sites.keys()),
                    not needed,
                    -len(u.terms),
                    min(u.sites),
                    i,
                )

            eligible = [
                i for i, u in enumerate(units) if i not in ids and u.sites.keys() - have
            ]
            for i in sorted(eligible, key=priority)[:12]:
                candidate = ids | {i}
                row = evaluate(candidate)
                if row and (
                    row[0][5] <= limit - 1024
                    or not ids
                    or row[0][:3] < evaluate(ids)[0][:3]
                    or units[i].edges
                    or any((v & plan.required) - roles for v in units[i].sites.values())
                ):
                    options.add(candidate)
        best = sorted(
            (ids for ids in options if evaluate(ids)),
            key=lambda ids: (evaluate(ids)[0], tuple(sorted(ids))),
        )[:16]
        if best == beam or not best:
            break
        beam = best
    result = evaluate(beam[0])
    if not result:
        from .connect_protocol import Failure

        raise Failure("E_BUDGET")
    return result[1:]
