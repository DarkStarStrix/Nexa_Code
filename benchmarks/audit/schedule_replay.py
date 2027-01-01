"""Offline capacity estimate from sealed serial answers and blind review clocks."""

import argparse
from hashlib import sha256
import heapq
import json
import math
import os
from pathlib import Path
import re
from subprocess import SubprocessError
import sys

from benchmarks.audit.trial_receipts import validate
from benchmarks.audit.completed import CompletedTrial
from benchmarks.inputs import load
from benchmarks.metrics import require
from experimental.local_storage import local_only


def _schedule(jobs, workers):
    # Jobs are alternating model gaps and local calls, ending with a model gap.
    # A worker can yield the local queue while awaiting its remote response.
    waiting = iter(jobs)
    heap = []
    for lane in range(workers):
        heapq.heappush(heap, (0, lane, ()))
    free = queued = finish = 0
    while heap:
        now, lane, calls = heapq.heappop(heap)
        finish = max(now, finish)
        if not calls:
            gaps = next(waiting, None)
            if gaps is None:
                continue
            heapq.heappush(heap, (now + gaps[0], lane, gaps[1:]))
        else:
            started = max(now, free)
            queued += started - now
            free = started + calls[0]
            heapq.heappush(heap, (free + calls[1], lane, calls[2:]))
    return finish, queued


def _segments(event, setup_ns, pause_ns):
    last = event["started_ns"] - setup_ns
    result = []
    for call in event["requests"]:
        result.extend((call["start_ns"] - last, call["end_ns"] - call["start_ns"]))
        last = call["end_ns"]
    result.append(event["ended_ns"] - last + pause_ns)
    return result


def _ns(ms):
    require(
        type(ms) in (int, float) and math.isfinite(ms) and ms >= 0, "Bad elapsed ms"
    )
    return round(ms * 1_000_000)


def estimate(profile, trial, seal):
    archive = CompletedTrial(trial, seal)
    get = archive.read
    events = get("events.json")
    validate(profile, get("plan.json"), events, get("unblinded.json"))
    schedule = get("schedule.json")
    require(schedule == [[e["id"], e["arm"]] for e in events], "Different schedule")
    attempts = []
    pause = 100_000_000
    setup = 0
    for i, event in enumerate(events):
        record = get(f"attempts/{i:03d}.gz")
        require(
            record["event"] == event
            and sha256(record["raw_answer"].encode()).hexdigest()
            == event["answer_sha256"],
            "Attempt mismatch",
        )
        overhead = _ns(record["setup_ms"])
        setup += overhead
        attempts.append(_segments(event, overhead, pause))

    grades = get("grades.sha.json")
    costs = [0] * 60
    require(all(f"{i:02d}.gz" in grades for i in range(60)), "Missing review")
    for name, expected in grades.items():
        match = re.fullmatch(r"(?:([0-5]\d)|invalid-([0-5]\d)-\d+)\.gz", name)
        require(match, "Invalid review slot")
        slot = int(match.group(1) or match.group(2))
        costs[slot] += _ns(get("grades/" + name, expected=expected)["ms"])
    archive.recheck()

    estimates = {}
    for workers in range(1, 5):
        answers, queued = _schedule(attempts, workers)
        reviews, _ = _schedule([[ms + pause] for ms in costs], workers)
        estimates[workers] = dict(
            answers_s=answers / 1e9,
            reviews_s=reviews / 1e9,
            total_s=(answers + reviews) / 1e9,
            summed_tool_queue_s=queued / 1e9,
        )
    return dict(
        simulation_only=True,
        model_calls=0,
        scope="Fixed recorded durations, one local queue, 100 ms pause per job. "
        "Excludes authoring, verification, review setup and service slowdown.",
        attempts=len(attempts),
        reviews=len(costs),
        review_attempts=len(grades),
        observed_setup_s=setup / 1e9,
        observed_grading_s=sum(costs) / 1e9,
        by_workers=estimates,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--seal", required=True)
    args = parser.parse_args(argv)
    try:
        local_only()
        print(json.dumps(estimate(load(args.profile), args.trial, args.seal), indent=2))
        return 0
    except (
        OSError,
        ValueError,
        LookupError,
        TypeError,
        SubprocessError,
        OverflowError,
    ) as exc:
        print(f"Invalid scheduling input: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    sys.exit(main())
