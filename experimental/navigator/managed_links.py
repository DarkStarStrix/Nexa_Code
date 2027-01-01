"""One-hop source reads for a selected definition in a pinned investigation."""

import ast
from copy import copy

from nexa_code.evidence import result_size
from nexa_code.index import identity
from nexa_code.navigation import FUNCTION, owner_at
from nexa_code.pairing import dotted, local_nodes
from nexa_code.retrieval import find_symbol_at, is_test_path

from .connect import Planner
from .connect_source import TraceQuery, enclosing
from .directed import _fit
from .search import Location


def _check(session):
    session.check_time()
    if identity(session.rev) != session.key or session.catalog is None:
        raise ValueError("Missing or changed investigation snapshot")
    session.catalog.validate(session.rev)


def exact_lookup(session, symbol, *, limit=8, offset=0):
    """Exact indexed Python names only. Never substitute a lexical hit."""
    if (
        not isinstance(symbol, str)
        or len(symbol) > 256
        or not all(part.isidentifier() for part in symbol.split("."))
    ):
        raise ValueError("Expected a Python symbol")
    _check(session)
    if (
        type(offset) is not int
        or offset < 0
        or type(limit) is not int
        or not 1 <= limit <= 100 - offset
    ):
        raise ValueError("Invalid symbol page")
    found = find_symbol_at(session.rev, symbol, session.scope, offset + limit)
    if offset and offset >= len(found["matches"]):
        raise ValueError("Symbol page unavailable")
    matches = []
    with session.q.batch_blobs():
        for hit in found["matches"][offset:]:
            session.check_time()
            loc = Location(
                hit["path"],
                hit["blob"],
                hit["qualified_name"],
                hit["start_line"],
                hit["end_line"],
            )
            session._read(loc)
            matches.append(
                dict(
                    path=loc.path,
                    start=loc.start,
                    end=loc.end,
                    name=loc.name,
                    blob=loc.blob,
                )
            )
    _check(session)
    status = (
        "absent"
        if not matches
        else "unique"
        if len(matches) == 1 and offset == 0
        else "ambiguous"
    )
    return dict(
        status="truncated" if found["truncated"] else status,
        matches=matches,
        **(
            {"next_offset": offset + limit}
            if found["truncated"] and offset + limit <= 96
            else {}
        ),
        truncated=found["truncated"],
        gaps=["partial_index"] if found["parser_failures"] else [],
    )


def _sources(plan, origin, kind, gaps):
    if kind == "callees":
        yield origin, None
        return
    refs = plan.catalog.references
    if any(p.startswith(plan.prefix) for p in refs.incomplete):
        gaps.add("partial_index")
    for loc, names in refs.candidates(origin.loc, plan.session.scope):
        plan.session.check_time()
        if is_test_path(loc.path) != (kind == "test"):
            continue
        if kind == "test" and not loc.name.rsplit(".", 1)[-1].startswith("test"):
            continue
        src = plan.load(loc.path)
        if not src or not src.tree:
            if plan.q.capped:
                break
            gaps.add("partial_index")
            continue
        if src.entry.oid != loc.blob:
            raise ValueError("Caller does not match the pinned tree")
        owner = owner_at(src, loc.start)
        if not isinstance(owner, FUNCTION) or (owner.lineno, owner.end_lineno) != (
            loc.start,
            loc.end,
        ):
            continue
        frame = plan.frame(src, owner, test=kind == "test")
        if not frame:
            break
        yield frame, names


def _edges(plan, origin, kind, line, gaps):
    for caller, names in _sources(plan, origin, kind, gaps):
        # Do not attribute calls in deferred nested functions to their parent.
        sites = [n for n in local_nodes(caller.node) if isinstance(n, ast.Call)]
        if names is None:
            selected = [n for n in sites if n.lineno <= line <= n.end_lineno]
            if selected:
                sites = selected
        sites.sort(key=lambda n: (n.lineno, n.col_offset))
        for call in sites:
            name = dotted(call.func)
            if names is not None and name.rsplit(".", 1)[-1] not in names:
                continue
            plan.session.check_time()
            target, via, reason = plan.resolve(caller, call)
            if reason == "work_cap" or plan.q.capped:
                return
            site = [caller.loc.path, call.lineno, call.col_offset]
            if not target:
                yield (
                    None,
                    dict(status="unresolved", site=site, call=name, reason=reason),
                )
                continue
            # A resolved call to another same-name implementation is unrelated.
            if names is not None and target.loc != origin.loc:
                continue
            dest = target.loc
            link = dict(
                status="static",
                site=site,
                call=name,
                via=[list(k) for k in via],
                target=[dest.path, dest.start, dest.end, dest.name],
            )
            yield target if names is None else caller, link


def _pack(session, kind, verified, leads, gaps, limit, budget):
    truncated = "work_cap" in gaps or len(verified) > limit or len(leads) > limit
    # Reserve the truncation notice before spending the last available bytes.
    out = dict(
        items=[],
        links=[],
        leads=[],
        gaps=sorted(gaps) + ["links_truncated"],
        truncated=truncated,
    )
    for loc, (frame, link) in list(verified.items())[:limit]:
        out["links"].append(link)
        lines = frame.src.lines
        text = session._excerpt(lines, loc.start, loc.end)
        if "encoding" in text:
            raise ValueError("Managed evidence requires UTF-8 source")
        out["items"].append([loc.path, loc.start, loc.end, text["text"]])
        if result_size(out) <= budget:
            continue
        out["items"].pop()
        out["truncated"] = True
        center = loc.start if kind == "callees" else link["site"][1]
        _fit(
            session,
            out,
            loc,
            lines,
            [],
            center,
            max(loc.start, center - 30),
            min(loc.end, center + 50),
            budget,
        )
        if len(out["items"]) < len(out["links"]):
            out["links"].pop()
    for lead in leads[:limit]:
        out["leads"].append(lead)
        if result_size(out) > budget:
            out["leads"].pop()
            out["truncated"] = True
    if not out["truncated"]:
        out["gaps"].pop()
    if result_size(out) > budget:
        raise ValueError("No space for link metadata")
    return out


def linked(session, path, line, *, kind="test", limit=4, max_bytes=4096, offset=0):
    """Return verified function excerpts. A test call alone proves no assertion."""
    if kind not in ("test", "callers", "callees"):
        raise ValueError("Unknown link kind")
    if (
        type(offset) is not int
        or not 0 <= offset <= 96
        or type(limit) is not int
        or not 1 <= limit <= 32
    ):
        raise ValueError("Invalid link limit")
    if type(max_bytes) is not int or not 128 <= max_bytes <= 65536:
        raise ValueError("Invalid link budget")
    _check(session)
    # Connect records import citations in its query. Keep that scratch state
    # private. The managed caller owns session charges and opened evidence.
    view = copy(session)
    view.q = TraceQuery(session, tests=True)
    plan = Planner(view, "", "", (), kind == "test")
    gaps, leads, verified = set(), [], {}
    with view.q.batch_blobs():
        src = session.q.origin(path, line, python=False)
        owner = owner_at(src, line) if src.tree else None
        if src.tree and not isinstance(owner, FUNCTION):
            owner = enclosing(src, line)
        if not isinstance(owner, FUNCTION):
            gaps.add("unsupported_anchor")
        else:
            origin = plan.frame(src, owner)
            for frame, edge in _edges(plan, origin, kind, line, gaps):
                if frame is None:
                    leads.append(edge)
                    gaps.add("unresolved_binding")
                else:
                    verified.setdefault(frame.loc, (frame, edge))
                    if len(verified) > limit + offset:
                        break
    if plan.capped or view.q.capped:
        gaps.add("work_cap")
    if not verified:
        gaps.add("no_static_link")
    if offset and len(verified) <= offset:
        raise ValueError("Link page unavailable")
    page = dict(list(verified.items())[offset:])
    out = _pack(
        session, kind, page, leads if not offset else [], gaps, limit, max_bytes
    )
    count = len(out["links"])
    if (
        count
        and count < len(page)
        and offset + count <= 96
        and result_size(out) + 24 <= max_bytes
    ):
        out["next_offset"] = offset + count
    _check(session)
    return out
