"""Stream initial and recovered MCP pages without replaying the user's question."""

import time

from nexa_code.evidence import result_size


def investigate(call, **args):
    """call(name, **kwargs) returns structuredContent, or raises on MCP error.

    Use a dedicated connection. The final collection may wait until the
    investigation deadline. Stop consuming the iterator to stop
    polling. A server deadline, transport failure or changed pin is terminal.
    """
    until = time.monotonic() + args.get("seconds", 300)
    continuing = "session" in args or "resume" in args
    calls = args.get("max_calls", 64 if continuing else 8)
    remaining = args.get(
        "shared_bytes_left", args.get("max_bytes", 65536 if continuing else 16384)
    )
    expected = None
    request = args
    while calls:
        page = call("investigate", **request)
        pin = page["repo"], page["sha"], page["scope"]
        if expected is None:
            expected = pin
            if any(args.get(k, v) != v for k, v in zip(("repo", "sha", "scope"), pin)):
                raise ValueError("Unexpected investigation pin")
        if pin != expected:
            raise ValueError("Continuation changed pin")
        calls -= 1
        remaining -= result_size(page)
        if (
            remaining < 0
            or not 0 <= page["bytes_left"] <= remaining
            or not 0 <= page["calls_left"] <= calls
        ):
            raise ValueError("Invalid investigation charge")
        calls, remaining = page["calls_left"], page["bytes_left"]
        token = page.get("resume")
        yield page
        if not token:
            return
        if not calls or not 0 < page["retry_ms"] <= 10000:
            raise ValueError("Invalid continuation")
        delay = page["retry_ms"] / 1000
        if time.monotonic() + delay >= until:
            raise TimeoutError("Preparation exceeds client deadline")
        time.sleep(delay)
        if time.monotonic() >= until:
            raise TimeoutError("Preparation exceeds client deadline")
        request = dict(resume=token, collect="wait")


def review_opened(
    config, *, repo, sha, scope, pages, citations, review_claim, shared_bytes_left
):
    """Audit a local client's normalized Git and MCP transcript at one pin.

    The client owns the delivery log and accounts for calls and bytes. This
    verifies source identity, never grants access to an MCP session and never
    certifies that a model read or understood any particular line.
    """
    from nexa_code.index import identity
    from .decision_context import _merge
    from .navigator.citation_ranges import plan_ranges
    from .navigator.proof_edges import review_boundaries
    from .navigator.session import Session

    if (
        not isinstance(repo, str)
        or not repo
        or not isinstance(sha, str)
        or not sha
        or not isinstance(scope, str)
        or not isinstance(pages, list)
        or not 1 <= len(pages) <= 64
        or not isinstance(review_claim, str)
        or not review_claim.strip()
        or len(review_claim) > 4096
        or type(shared_bytes_left) is not int
        or not 1 <= shared_bytes_left <= 65536
    ):
        raise ValueError("Invalid local decision review")
    pin = dict(repo=repo, sha=sha, scope=scope)
    rows = []
    for page in pages:
        if (
            not isinstance(page, dict)
            or any(page.get(k) != v for k, v in pin.items())
            or not isinstance(page.get("items"), list)
        ):
            raise ValueError("Mismatched evidence page")
        rows.extend(page["items"])
    if not rows or result_size(rows) > 65536:
        raise ValueError("Invalid transcript size")
    lines = {}
    _merge(lines, rows, scope)
    session = Session(config, **pin)
    if session.scope != scope or session.rev.sha != sha:
        raise ValueError("Expected exact scope and commit")
    paths = list(dict.fromkeys(path for path, _ in lines))
    if len(paths) > 64:
        raise ValueError("Too many source files for one decision")
    verified = []
    with session.q.batch_blobs():
        session.q.locate(*paths)
        for path, first, last, text in rows:
            session.check_time()
            src = session.q.origin(path, first, python=False)
            end = len(src.lines) - int(src.lines[-1] == b"")
            if (
                last > len(src.lines)
                or b"\n".join(src.lines[first - 1 : last]) != text.encode()
            ):
                raise ValueError("Evidence differs from pinned Git")
            # Some Git readers split on LF and number the empty fragment
            # after a terminal LF. Verify those exact bytes but never grant
            # a citation to the fragment beyond the final physical line.
            if last > end:
                last, text = end, text.removesuffix("\n")
            verified.append([path, first, last, text])
    session.opened_rows = verified
    session.required_outcomes = ()
    result = plan_ranges(session, citations)
    result.update(
        **pin, review=review_boundaries(session, result["citations"], review_claim)
    )
    if identity(session.rev) != session.key or result_size(result) > shared_bytes_left:
        raise ValueError("Changed policy or insufficient review budget")
    session.check_time()
    return result
