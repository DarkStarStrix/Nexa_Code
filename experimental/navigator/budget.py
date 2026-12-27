"""Compact, session-bound navigation. Keep reads separate from candidate metadata."""

from itertools import islice

from nexa_code.evidence import result_size
from nexa_code.retrieval import request_index
from nexa_code.service import retrieve_from_index

from .outline import choices, outline
from .related import cross_file
from .search import Location


def directory(session, refs):
    """Keep same-file alternatives and other files on one page. No broad file grants."""
    local = islice(outline(session, refs), 32)
    for _, target in islice(local, 8):
        yield "local", target
    extra = list(islice(cross_file(session, refs), 16))
    for row, target in extra:
        yield row["match"], target
    for _, target in local:
        yield "local", target
    alternatives = []
    for _, target in extra[:8]:
        session.check_time()
        alternatives.append(choices(session, target.path, [target]))
    for i in range(4):
        for options in alternatives:
            if i < len(options):
                yield "neighbor", options[i]


def guide(session, result, refs, budget, available, limit):
    if not isinstance(refs, list) or not 1 <= len(refs) <= 16:
        raise ValueError("Guide requires one to sixteen references")
    paths = [session._dereference(r).path for r in refs]
    known = {session._handle(x) for x in session.locations.values()}
    result.update(
        coverage="candidate_ranges_only",
        columns=["file", "ref", "start", "end", "name"],
        files=[],
    )
    # Nonnegative file numbers index the input refs. Negative -1,-2,... index new files.
    for _, loc in directory(session, refs):
        session.check_time()
        identity = session._handle(loc)
        if identity in known:
            continue
        known.add(identity)
        if len(result["items"]) >= limit:
            result["truncated"] = True
            break
        new = loc.path not in paths and loc.path not in result["files"]
        if new:
            result["files"].append(loc.path)
        file = (
            paths.index(loc.path)
            if loc.path in paths
            else -1 - result["files"].index(loc.path)
        )
        ref = identity[:10]
        for pool in (session.locations, available):
            if ref in pool and session._handle(pool[ref]) != identity:
                ref = identity
        row = [file, ref, loc.start, loc.end, loc.name]
        result["items"].append(row)
        if result_size(result) + 20 > budget:
            result["items"].pop()
            if new:
                result["files"].pop()
            result["truncated"] = True
            break
        available[ref] = loc


def passages(session, result, question, budget, available, limit, compact):
    """Preserve the existing source reader's spans. No execution or proof claims."""
    with request_index(session.rev):
        raw = retrieve_from_index(session.rev, question, session.scope, session.q.limit)
    if raw["sha"] != session.rev.sha or raw["repo"] != session.rev.repo:
        raise ValueError("Source changed")
    rows = raw.get("excerpts", [])
    session.q.locate(*(r["path"] for r in rows))
    result.update(
        coverage="source_only", columns=["path", "ref", "start", "end", "name", "text"]
    )
    # Allocate all source addresses first. Never let one long body hide the next dependency.
    for hit in rows:
        if len(result["items"]) >= limit:
            result["truncated"] = True
            break
        session.check_time()
        loc = Location(
            hit["path"],
            hit["blob"],
            hit.get("symbol") or "",
            hit["start_line"],
            hit["end_line"],
        )
        if not 1 <= loc.start <= loc.end:
            raise ValueError("Invalid source span")
        session._read(loc)
        ref = session._handle(loc)
        result["items"].append([loc.path, ref, loc.start, loc.end, loc.name, None])
        if result_size(result) + 20 > budget:
            result["items"].pop()
            result["truncated"] = True
            break
        available[ref] = loc
    if compact:
        return
    for item in result["items"]:
        loc = available[item[1]]
        src = session._read(loc)
        try:
            item[-1] = b"\n".join(src.lines[loc.start - 1 : loc.end]).decode()
        except UnicodeDecodeError:
            continue  # use inspect for a lossless encoding declaration
        if result_size(result) > budget:
            item[-1] = None


def component(edges, roots, *, directed=False, candidates=False):
    """Via sites participate in the path in citation order."""
    reached = set(roots)
    links = {}
    for edge in edges:
        if not candidates and edge["basis"] != "static":
            continue
        chain = [edge["src"], *edge["via"], edge["dst"]]
        for a, b in zip(chain, chain[1:]):
            links.setdefault(a, set()).add(b)
            if not directed:
                links.setdefault(b, set()).add(a)
    pending = list(reached)
    while pending:
        new = links.get(pending.pop(), set()) - reached
        pending.extend(new)
        reached.update(new)
    return reached


def connected_reply(base, required, blocks, relations, problems, truncated):
    """Remap the selected evidence atomically. Never retain dangling indices."""
    files = {}
    spans = []
    indices = {}
    locations = {}
    for key in sorted(blocks):
        span, loc = blocks[key]
        f = files.setdefault(loc.path, len(files))
        indices[key] = len(spans)
        spans.append(dict(span, file=f))
        locations[span["ref"]] = loc
    edges = []
    for kind, a, b, via in relations:
        if not {a, b, *via} <= indices.keys():
            continue
        candidate = kind in ("field_match", "module_arg")
        edges.append(
            dict(
                src=indices[a],
                dst=indices[b],
                kind=kind,
                basis="candidate" if candidate else "static",
                via=[indices[v] for v in via],
            )
        )
    edges.sort(key=lambda e: (e["src"], e["dst"], e["kind"], e["via"]))
    gaps = {(role, reason, indices.get(site)) for role, reason, site in problems}

    def sites(role):
        return {i for i, s in enumerate(spans) if role in s["roles"]}

    roots = sites("origin")
    linked = component(edges, roots)
    paths = component(edges, roots, directed=True) - roots
    mandatory = set()
    for role in sorted(required):
        ids = sites(role)
        if not ids:
            found = next(
                (
                    g
                    for g in sorted(gaps, key=lambda g: (g[1], g[2] is None, g[2]))
                    if g[0] == role
                ),
                None,
            )
            mandatory.add(found or (role, "no_match", None))
        elif role != "origin":
            missing = ids - (paths if role == "effect" else linked)
            if missing:
                mandatory.add((role, "missing_link", min(missing)))
    if spans and not edges:
        mandatory.add(("binding", "missing_link", 0))
    for edge in edges:
        if edge["basis"] == "candidate":
            gaps.add(("binding", "unresolved_binding", edge["src"]))
    gaps |= mandatory
    if len(gaps) > 16:
        truncated = True
        keep = mandatory | {("binding", "work_cap", None)}
        gaps = keep | set(
            sorted(gaps - keep, key=lambda g: (g[2] is None, g[2], g[:2]))[
                : 16 - len(keep)
            ]
        )
    rows = [
        dict(role=r, reason=reason, at=i)
        for r, reason, i in sorted(gaps, key=lambda g: (g[:2], g[2] is None, g[2]))
    ]
    status = (
        "insufficient" if not spans else "partial" if rows or truncated else "linked"
    )
    blobs = {loc.path: loc.blob for _, loc in blocks.values()}
    return dict(
        base,
        files=[dict(path=p, blob=blobs[p]) for p in files],
        spans=spans,
        edges=edges,
        gaps=rows,
        truncated=truncated,
        status=status,
    ), locations
