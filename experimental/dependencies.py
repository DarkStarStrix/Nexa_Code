"""Trace selected Python call sites against a pinned Nexa_Code snapshot."""

import argparse
import ast
import json
from itertools import zip_longest

from nexa_code.config import load_config
from nexa_code.evidence import result_size
from nexa_code.extract import module_name
from nexa_code.index import identity
from nexa_code.navigation import FUNCTION, Stop, imported, owner_at, target_for_call
from nexa_code.pairing import dotted, local_nodes
from nexa_code.retrieval import find_symbols_at, request_index

from .navigator import Session
from .navigator.references import calls
from .navigator.search import Location
from .navigator.session import digest
from .receiver_hints import receiver_hint

PAGE_SITES = 32


def parse_site(value):
    path, _, span = value.rpartition(":")
    first, dash, last = span.partition("-")
    if not path or not first.isdecimal() or (dash and not last.isdecimal()):
        raise ValueError("Expected path:start or path:start-end")
    return path, int(first), int(last or first)


def sites(session, ranges, functions, empty):
    """Round robin across selections so a dense caller cannot starve another."""
    groups = []
    for src, function in functions:
        session.check_time()
        # Exclude default expressions, nested functions and class bodies.
        local = [n for n in local_nodes(function) if isinstance(n, ast.Call)]
        local.sort(
            key=lambda n: (n.lineno, n.col_offset, n.end_lineno, n.end_col_offset)
        )
        groups.append([(src, node) for node in local])
    for index, (path, start, end) in enumerate(ranges):
        session.check_time()
        if not 1 <= start <= end:
            raise ValueError("Invalid source range")
        src = session.q.origin(path, end)
        loc = Location(path, src.entry.oid, "", start, end)
        nodes = calls(src, loc)
        if not nodes:
            empty.append(index)
        groups.append([(src, node) for node in nodes])
    for group in zip_longest(*groups):
        yield from filter(None, group)


def leads(session, src, call, edge):
    """A candidate never becomes a static target, even if it is unique."""
    name = dotted(call.func)
    if not name:
        return []
    leaf = name.split(".")[-1]
    owner = owner_at(src, call.lineno)
    if isinstance(call.func, ast.Name) and isinstance(owner, FUNCTION):
        # A locally defined function shadows unrelated module-level definitions.
        local = [
            [str(src.path), n.lineno, n.end_lineno, n.name]
            for n in owner.body
            if isinstance(n, FUNCTION) and n.name == leaf and n.lineno < call.lineno
        ]
        if local:
            if len(local) > 4:
                edge["ambiguous"] = True
                return []
            return local
    method = (
        receiver_hint(src, call, edge) if isinstance(call.func, ast.Attribute) else None
    )
    # An import that cannot be followed (including an external library or an
    # out-of-scope module) must not fall back to unrelated same-name methods.
    try:
        target, _ = imported(src, owner, name, call.lineno)
    except Stop:
        target = None
    symbol = target or method or leaf
    hits = find_symbols_at(session.rev, [symbol], session.scope, limit=4)[symbol]
    if method and not target and not hits["matches"]:
        # An inherited method or a factory result need not have a declaration
        # at Type.method. Retain bounded leads only for an in-scope binding.
        binding = method.rsplit(".", 1)[0]
        known = find_symbols_at(session.rev, [binding], session.scope, limit=1)
        if known[binding]["matches"]:
            hits = find_symbols_at(session.rev, [leaf], session.scope, limit=4)[leaf]
            method = None
    if hits["truncated"]:
        edge["ambiguous"] = True
        return []
    options = hits["matches"]
    if method and not target:
        edge["receiver_hint"] = method
    if "receiver_line_hint" in edge:
        # Prefer methods for local receivers, keeping free functions as alternatives.
        options.sort(key=lambda hit: hit["enclosing_scope"] == module_name(hit["path"]))
    candidates = []
    for hit in options:
        session.check_time()
        path, a, b = hit["path"], hit["start_line"], hit["end_line"]
        loc = Location(path, hit["blob"], hit["qualified_name"], a, b)
        session._read(loc)
        candidates.append([path, a, b, loc.name])
    return candidates


def trace(session, src, call):
    edge = dict(
        site=[str(src.path), call.lineno, call.col_offset],
        call=dotted(call.func) or "<dynamic>",
        status="unresolved",
    )
    q = session.q
    q.excerpts.clear()
    try:
        dest, fn = target_for_call(q, src, call)
    except Stop as exc:
        edge["reason"] = str(exc)
        return edge, None
    else:
        edge.update(
            status="static", target=[str(dest.path), fn.lineno, fn.end_lineno, fn.name]
        )
        if q.excerpts:
            edge["via"] = [
                [r["path"], r["start_line"], r["end_line"]] for r in q.excerpts
            ]
    return edge, (dest, fn) if isinstance(fn, FUNCTION) else None


def position(token):
    if (
        not isinstance(token, str)
        or len(token) > 40
        or not token.partition(".")[0].isdecimal()
    ):
        raise ValueError("Invalid navigation token")
    return int(token.partition(".")[0])


def token(key, offset):
    return f"{offset}.{digest([key, offset])}"


def unique_calls(session, ranges, functions, empty, seen):
    for src, call in sites(session, ranges, functions, empty):
        session.check_time()
        key = (
            str(src.path),
            call.lineno,
            call.col_offset,
            call.end_lineno,
            call.end_col_offset,
        )
        if key not in seen:
            seen.add(key)
            yield src, call


def annotate(session, src, call, edge, key, index):
    if edge["status"] != "unresolved":
        return
    options = leads(session, src, call, edge)
    if options:
        edge["candidates"] = options
        if key:
            edge["choices"] = [
                token([key, edge["site"], edge["call"], candidate], index)
                for candidate in options
            ]


def selected_function(session, roots, key, confirm, result):
    """Rebuild the offered choices from pinned code. Never accept a supplied path."""
    index = position(confirm)
    for i, (src, call) in enumerate(roots):
        if i != index:
            continue
        edge, _ = trace(session, src, call)
        annotate(session, src, call, edge, key, i)
        if confirm not in edge.get("choices", []):
            break
        candidate = edge["candidates"][edge["choices"].index(confirm)]
        path, start, end, name = candidate
        dest = session.q.origin(path, start)
        for fn in ast.walk(dest.tree):
            if (
                isinstance(fn, FUNCTION)
                and fn.lineno == start
                and fn.end_lineno == end
                and fn.name == name.split(".")[-1]
            ):
                result["agent_choice"] = dict(
                    site=edge["site"],
                    call=edge["call"],
                    status="unresolved",
                    candidate=candidate,
                    reason=edge["reason"],
                )
                return dest, fn
        raise ValueError("Selected candidate is not a function or method")
    raise ValueError("Choice does not match this request")


def walk(session, ranges, result, key, offset, confirm):
    """Rebuild static parents on resume. Yield None at the first excess site."""
    seen = set()
    roots = unique_calls(session, ranges, (), result["no_call_indices"], seen)
    expand = result["depth"] == 2
    following = {}
    count = 0
    if confirm is not None:
        selected = selected_function(session, roots, key, confirm, result)
        # This is a separate traversal of just the chosen body.
        seen.clear()
        functions = [selected]
    else:
        for index, (src, call) in enumerate(roots):
            if index == offset + PAGE_SITES:
                yield None
                return
            count += 1
            if index < offset and not expand:
                continue
            edge, function = trace(session, src, call)
            if expand and function:
                following[tuple(edge["target"][:3])] = function
            if index >= offset:
                annotate(session, src, call, edge, key if expand else None, index)
                yield dict(edge, hop=1)
        functions = following.values()
    if functions:
        children = unique_calls(session, (), functions, [], seen)
        for index, (src, call) in enumerate(children, start=count):
            if index == offset + PAGE_SITES:
                yield None
                return
            if index >= offset:
                edge, _ = trace(session, src, call)
                annotate(session, src, call, edge, None, index)
                yield dict(edge, hop=2)


def page(session, ranges, result, max_bytes, cursor, confirm):
    key = [session.snapshot, ranges, result["depth"]]
    page_key = [key, confirm]
    offset = 0 if cursor is None else position(cursor)
    if cursor is not None and (not offset or cursor != token(page_key, offset)):
        raise ValueError("Cursor does not match this request")
    items = result["items"]
    for edge in walk(session, ranges, result, key, offset, confirm):
        if edge is not None:
            items.append(edge)
            if result_size(result) <= max_bytes:
                continue
            items.pop()
        # Keep candidates atomic with their call. Back up for cursor space if needed.
        result["truncated"] = True
        while items:
            result["next_cursor"] = token(page_key, offset + len(items))
            if result_size(result) <= max_bytes:
                return
            items.pop()
        raise ValueError("One complete call cannot fit. Increase max_bytes")
    if offset and not items:
        raise ValueError("Cursor past end of results")


def dependencies(
    config,
    sites_at,
    *,
    sha,
    repo=None,
    workspace=None,
    scope="",
    depth=1,
    max_bytes=8192,
    cursor=None,
    confirm=None,
):
    """One bounded page of static or explicitly agent-directed navigation."""
    if confirm is not None and depth != 2:
        raise ValueError("Confirm a first-hop candidate with depth 2")
    if not 1 <= len(sites_at) <= 16 or type(depth) is not int or depth not in (1, 2):
        raise ValueError("Select 1–16 ranges and depth 1 or 2")
    if not sha:
        raise ValueError("Provide the SHA from discovery")
    session = Session(
        config,
        sha=sha,
        repo=repo,
        workspace=workspace,
        scope=scope,
        max_bytes=max_bytes,
    )
    result = dict(
        repo=session.rev.repo,
        sha=session.rev.sha,
        scope=session.scope,
        coverage="selected_python_call_sites_only",
        depth=depth,
        truncated=False,
        no_call_indices=[],
        items=[],
    )
    ranges = [parse_site(value) for value in sites_at]
    with request_index(session.rev), session.q.batch_blobs():
        page(session, ranges, result, max_bytes, cursor, confirm)
        session.check_time()
        if identity(session.rev) != session.key:
            raise ValueError("Policy changed during dependency lookup")
        if result_size(result) > max_bytes:
            raise ValueError("Response metadata exceeded budget")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sites_at", nargs="+", metavar="path:start[-end]")
    parser.add_argument("--cursor", help="Resume this exact request using next_cursor")
    parser.add_argument(
        "--confirm", help="Explore one reviewed first-hop choice at depth 2"
    )
    parser.add_argument("--repo")
    parser.add_argument("--workspace")
    parser.add_argument("--scope", default="")
    parser.add_argument("--sha", required=True)
    parser.add_argument("--max-bytes", type=int, default=8192)
    parser.add_argument("--depth", type=int, default=1, choices=(1, 2))
    try:
        result = dependencies(load_config(), **vars(parser.parse_args()))
    except (ValueError, Stop) as exc:
        parser.error(str(exc))
    print(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    main()
