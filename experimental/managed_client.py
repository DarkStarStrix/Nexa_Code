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
    calls = args.get("max_calls", 8)
    remaining = args.get("max_bytes", 16384)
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
            or page["bytes_left"] > remaining
            or page["calls_left"] > calls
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
