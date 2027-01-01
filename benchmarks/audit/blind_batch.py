"""Run isolated, tool-free blind reviews in small waves on one warm client.

The caller must seal all answers and blind packets first. The client implements
start([], model=...), send(dict), read(), and a monotonic read deadline.
No thread or provisional answer is reusable. Persist each completed response
immediately. Transport failure does not authorize resubmission.
"""

from time import monotonic_ns

from benchmarks.metrics import require


def review_wave(
    client, jobs, model, used_threads, record, *, first_request, seconds=120
):
    """Start fresh threads while idle. Route by thread and checked turn identity."""
    require(1 <= len(jobs) <= 4, "Expected one to four reviews")
    require(type(first_request) is int and first_request > 3, "Reserved request ID")
    require(type(seconds) is int and seconds > 0, "Bad review timeout")
    threads, pending = {}, {}
    for offset, (key, prompt) in enumerate(jobs.items()):
        require(isinstance(prompt, str) and prompt, "Empty blind packet")
        client.until = monotonic_ns() / 1e9 + seconds
        client.start([], model=model)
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
        threads[tid] = dict(key=key, prompt=prompt, turn=None, text="", usage=None)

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
        msg = client.read()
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
        require("id" not in msg, "Blind reviewer requested a tool or approval")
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
            require(
                item["type"] in {"agentMessage", "reasoning"},
                "Unexpected reviewer action",
            )
            if item["type"] == "agentMessage":
                row["text"] = item["text"]
        else:
            require(params["turn"]["status"] == "completed", "Incomplete blind review")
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
