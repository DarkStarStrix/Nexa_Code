"""Offline checks for concurrent answer and review diagnostics only.

The outer task windows must share one monotonic clock. They include worker
overhead. Scoring uses the original attempt durations and request offsets.
Concurrent measurements cannot qualify a serial study.
"""

from collections import defaultdict
from collections.abc import Mapping

from benchmarks.audit import trial_receipts
from benchmarks.metrics import require
from benchmarks.qualification import ARMS


def _phase(times, expected, workers):
    require(
        isinstance(times, Mapping) and times.keys() == expected,
        "Missing or unexpected task times",
    )
    lanes = defaultdict(list)
    for row in times.values():
        trial_receipts._fields(row, "lane started_ns ended_ns")
        lane, start, end = row["lane"], row["started_ns"], row["ended_ns"]
        require(type(lane) is int and 0 <= lane < workers, "Invalid worker lane")
        require(
            type(start) is type(end) is int and 0 < start < end, "Invalid task clock"
        )
        lanes[lane].append((start, end))
    for spans in lanes.values():
        spans.sort()
        require(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), "Worker overlap")
    first = min(row["started_ns"] for row in times.values())
    last = max(row["ended_ns"] for row in times.values())
    return (
        first,
        last,
        dict(
            tasks=len(times),
            wall_ns=last - first,
            summed_task_ns=sum(
                row["ended_ns"] - row["started_ns"] for row in times.values()
            ),
        ),
    )


def _check_clocks(events, answer_times):
    require(isinstance(events, list), "Expected an event list")
    pending = set(answer_times)
    for event in events:
        trial_receipts._fields(event, trial_receipts.EVENT)
        key = event["id"], event["arm"]
        require(key in pending, "Unknown or duplicate event")
        pending.remove(key)
        task = answer_times[key]
        start, end = event["started_ns"], event["ended_ns"]
        require(
            type(start) is type(end) is int
            and task["started_ns"] <= start < end <= task["ended_ns"],
            "Event outside answer task",
        )
        # Check unshifted types as well as order. Adding a nanosecond offset
        # to a boolean would turn it into a superficially valid integer.
        require(isinstance(event["requests"], list), "Expected a request list")
        last = start
        for call in event["requests"]:
            require(isinstance(call, dict), "Invalid request")
            a, b = call.get("start_ns"), call.get("end_ns")
            require(
                type(a) is type(b) is int and last <= a < b <= end,
                "Invalid request clock",
            )
            last = b
    require(not pending, "Missing answer event")


def _serial_copy(events, cursor):
    translated = []
    for event in events:
        shift = cursor - event["started_ns"]
        requests = [
            dict(call, start_ns=call["start_ns"] + shift, end_ns=call["end_ns"] + shift)
            for call in event["requests"]
        ]
        end = event["ended_ns"] + shift
        translated.append(
            dict(event, started_ns=cursor, ended_ns=end, requests=requests)
        )
        cursor = end
    return translated


def validate_throughput(
    profile, plan, events, grades, answer_times, review_times, *, workers=4
):
    """Validate task clocks keyed by (question id, arm) and by question id.

    Windows are half-open. All answers must finish before review can begin.
    Only the copy passed to the serial receipt validator has translated times.
    """
    require(type(workers) is int and 1 <= workers <= 4, "Expected one to four workers")
    ids = set(trial_receipts._manifest(profile, plan))
    expected = {(key, arm) for key in ids for arm in ARMS}
    start, finished, answers = _phase(answer_times, expected, workers)
    reviewing, end, reviews = _phase(review_times, ids, workers)
    require(finished <= reviewing, "Review started before all answers finished")
    _check_clocks(events, answer_times)
    report = trial_receipts.validate(profile, plan, _serial_copy(events, start), grades)
    return dict(
        report,
        diagnostic_only=True,
        qualification_eligible=False,
        verified_blind_study=False,
        workers=workers,
        answers=answers,
        reviews=reviews,
        wall_ns=end - start,
        summed_task_ns=answers["summed_task_ns"] + reviews["summed_task_ns"],
    )
