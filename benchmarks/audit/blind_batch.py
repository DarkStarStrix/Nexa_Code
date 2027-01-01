"""Run isolated investigations or tool-free reviews on a warm client.

The caller must seal all answers and blind packets first. The client implements
start([], model=...), send(dict), read(), and a monotonic read deadline.
No thread or provisional answer is reusable. Persist each completed response
immediately. Transport failure does not authorize resubmission.
"""

from time import monotonic_ns

from benchmarks.metrics import require
from benchmarks.qualification import ARMS


def review_wave(
    client, jobs, model, used_threads, record, *, first_request, seconds=120
):
    """Blind reviews cannot register or invoke tools."""
    _wave(client, jobs, model, used_threads, record, first_request, seconds, None)


def answer_wave(
    client, jobs, model, used_threads, record, *, routes, first_request, seconds=120
):
    """Overlap model waits. Run local reads serially through each job's own callback.

    Each route is (tool definitions, invoke(name, arguments)). The callback
    enforces that investigation's revision, budget, and evidence ledger.
    """
    _check_routes(jobs, routes)
    _wave(client, jobs, model, used_threads, record, first_request, seconds, routes)


def _check_routes(jobs, routes):
    require(routes.keys() == jobs.keys(), "Missing or extra tool route")
    for tools, invoke in routes.values():
        names = {tool["name"] for tool in tools}
        require(
            tools and len(names) == len(tools) and callable(invoke), "Bad tool route"
        )


def matched_wave(
    client,
    jobs,
    model,
    used_threads,
    record,
    *,
    routes,
    reserve,
    first_request,
    seconds=120,
    on_timeout=None,
):
    """Dispatch two complete triples. Persist identities before the first send.

    Jobs are keyed by (question ID, arm) in frozen dispatch order. A failed
    reservation must raise. A partial wave cannot be retried for qualification.
    All tool callbacks still run serially on this thread.

    Optional on_timeout(key, thread, turn, usage, start_ns, end_ns) must
    persist a failed attempt with the existing read ledger and retire the
    client before starting another wave. Never accept a provisional answer.
    """
    keys = list(jobs)
    require(len(keys) == 6 and callable(reserve), "Need two triples and a receipt")
    require(on_timeout is None or callable(on_timeout), "Bad timeout recorder")
    for key in keys:
        require(
            isinstance(key, tuple)
            and len(key) == 2
            and isinstance(key[0], str)
            and key[0].strip()
            and key[1] in ARMS,
            "Invalid matched job",
        )
    for group in (keys[:3], keys[3:]):
        require(
            len({q for q, _ in group}) == 1 and {a for _, a in group} == set(ARMS),
            "Expected three methods for each question",
        )
    _check_routes(jobs, routes)
    _wave(
        client,
        jobs,
        model,
        used_threads,
        record,
        first_request,
        seconds,
        routes,
        reserve,
        on_timeout,
    )


def _wave(
    client,
    jobs,
    model,
    used_threads,
    record,
    first_request,
    seconds,
    routes,
    reserve=None,
    on_timeout=None,
):
    """Start fresh threads while idle. Route by thread and checked turn identity."""
    if reserve is None:
        require(1 <= len(jobs) <= 4, "Expected one to four jobs")
    require(type(first_request) is int and first_request > 3, "Reserved request ID")
    require(type(seconds) is int and seconds > 0, "Bad review timeout")
    threads, pending, requests = {}, {}, set()
    for offset, (key, prompt) in enumerate(jobs.items()):
        require(isinstance(prompt, str) and prompt, "Empty blind packet")
        client.until = monotonic_ns() / 1e9 + seconds
        tools = routes[key][0] if routes else []
        client.start(tools, model=model)
        tid = client.tid
        require(
            isinstance(tid, str)
            and tid
            and tid not in used_threads
            and client.model == model,
            "Unexpected review identity",
        )
        used_threads.add(tid)
        pending[first_request + offset] = tid
        threads[tid] = dict(
            key=key,
            prompt=prompt,
            turn=None,
            text="",
            usage=None,
            calls={},
            completed=set(),
        )

    if reserve is not None:
        reserve({row["key"]: tid for tid, row in threads.items()})
    for request, tid in pending.items():
        row = threads[tid]
        row["started_ns"] = monotonic_ns()
        client.send(
            dict(
                id=request,
                method="turn/start",
                params=dict(
                    threadId=tid,
                    input=[dict(type="text", text=row["prompt"])],
                    effort="low",
                ),
            )
        )
    while threads:
        deadline = min(row["started_ns"] for row in threads.values()) + seconds * 10**9
        client.until = deadline / 1e9
        try:
            msg = client.read()
        except TimeoutError:
            # Only the last confirmed turn may expire without compromising
            # another attempt. Never convert a transport error to a result.
            now = monotonic_ns()
            if on_timeout is None or now < deadline or pending or len(threads) != 1:
                raise
            tid, row = next(iter(threads.items()))
            if not row["turn"] or row["calls"].keys() != row["completed"]:
                raise
            on_timeout(
                row["key"], tid, row["turn"], row["usage"], row["started_ns"], now
            )
            return
        now = monotonic_ns()
        if now > deadline:
            raise TimeoutError("Blind review exceeded its deadline")
        method = msg.get("method")
        if method is None:
            request = msg["id"]
            require(
                request in pending and "error" not in msg, "Unknown or failed dispatch"
            )
            tid = pending.pop(request)
            turn = msg["result"]["turn"]["id"]
            require(isinstance(turn, str) and turn, "Missing turn ID")
            threads[tid]["turn"] = turn
            continue
        if routes and method == "item/tool/call":
            params = msg["params"]
            tid = params["threadId"]
            require(tid in threads, "Tool request outside this wave")
            row = threads[tid]
            tools, invoke = routes[row["key"]]
            name, call_id = params["tool"], params["callId"]
            require(
                row["turn"]
                and row["turn"] == params["turnId"]
                and (
                    type(msg.get("id")) is int
                    or isinstance(msg.get("id"), str)
                    and msg["id"]
                )
                and msg["id"] not in requests
                and isinstance(call_id, str)
                and call_id
                and call_id not in row["calls"]
                and name in {tool["name"] for tool in tools}
                and isinstance(params["arguments"], dict),
                "Invalid investigation tool request",
            )
            requests.add(msg["id"])
            row["calls"][call_id] = name
            ok, text = invoke(name, params["arguments"])
            require(type(ok) is bool and isinstance(text, str), "Invalid tool result")
            client.send(
                dict(
                    id=msg["id"],
                    result=dict(
                        success=ok, contentItems=[dict(type="inputText", text=text)]
                    ),
                )
            )
            continue
        require("id" not in msg, "Unexpected tool or approval request")
        if method not in {
            "item/completed",
            "turn/completed",
            "thread/tokenUsage/updated",
            "error",
        }:
            continue
        params = msg["params"]
        if method == "item/completed" and params["item"]["type"] == "userMessage":
            continue
        tid = params["threadId"]
        require(tid in threads and method != "error", "Unexpected review event")
        row = threads[tid]
        turn = (
            params["turn"]["id"] if method == "turn/completed" else params.get("turnId")
        )
        require(row["turn"] and row["turn"] == turn, "Review turn mismatch")
        if method == "thread/tokenUsage/updated":
            row["usage"] = params["tokenUsage"]["total"]
        elif method == "item/completed":
            item = params["item"]
            if routes and item["type"] == "dynamicToolCall":
                require(
                    item["id"] in row["calls"]
                    and item["id"] not in row["completed"]
                    and row["calls"][item["id"]] == item["tool"],
                    "Unrecognized tool completion",
                )
                row["completed"].add(item["id"])
                continue
            require(
                item["type"] in {"agentMessage", "reasoning"},
                "Unexpected reviewer action",
            )
            if item["type"] == "agentMessage":
                row["text"] = item["text"]
        else:
            require(params["turn"]["status"] == "completed", "Incomplete blind review")
            require(row["calls"].keys() == row["completed"], "Missing tool completion")
            record(
                row["key"],
                tid,
                row["turn"],
                row["text"],
                row["usage"],
                row["started_ns"],
                now,
            )
            del threads[tid]
    require(not pending, "Unacknowledged dispatch")
