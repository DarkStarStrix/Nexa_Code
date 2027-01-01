"""Check a separately frozen schedule of concurrent, matched answer waves.

Each wave dispatches two complete questions before servicing any local reads.
Use the original monotonic clocks throughout. Receipts alone cannot establish
when the schedule was fixed, independent grading or the source of the timings.
"""

from collections import Counter
from itertools import pairwise, permutations

from benchmarks.audit import trial_costs, trial_receipts
from benchmarks.metrics import require
from benchmarks.qualification import ARMS


def _dispatch(events, schedule):
    ordered = sorted(events, key=lambda e: e["started_ns"])
    require(
        len(ordered) == 180 and schedule == [[e["id"], e["arm"]] for e in ordered],
        "Dispatch differs from frozen schedule",
    )
    require(
        all(a["started_ns"] < b["started_ns"] for a, b in pairwise(ordered)),
        "Ambiguous dispatch order",
    )
    orders = Counter()
    previous_end = 0
    for offset in range(0, len(ordered), 6):
        wave = ordered[offset : offset + 6]
        for triple in (wave[:3], wave[3:]):
            require(len({e["id"] for e in triple}) == 1, "Unmatched question triple")
            orders[tuple(e["arm"] for e in triple)] += 1
        require(previous_end <= wave[0]["started_ns"], "Overlapping waves")
        previous_end = max(e["ended_ns"] for e in wave)
        dispatched = wave[-1]["started_ns"]
        require(
            dispatched < min(e["ended_ns"] for e in wave),
            "Submission before dispatch finished",
        )
        reads = sorted(
            (c["start_ns"], c["end_ns"]) for e in wave for c in e["requests"]
        )
        require(not reads or dispatched <= reads[0][0], "Read before dispatch finished")
        require(all(a[1] <= b[0] for a, b in pairwise(reads)), "Overlapping reads")
    require(orders == {p: 10 for p in permutations(ARMS)}, "Unbalanced arm orders")


def validate(profile, plan, events, grades, schedule):
    """Join receipts in any completion order against [id, arm] dispatch pairs.

    Wall time includes gaps between waves. The per-arm gates charge summed
    dispatch-to-submission time, including failures and waits for local reads.
    """
    report = trial_receipts._validate(
        profile, plan, events, grades, lambda rows: _dispatch(rows, schedule)
    )
    arms = {a: trial_costs._totals([e for e in events if e["arm"] == a]) for a in ARMS}
    total = trial_costs._totals(events)
    return dict(
        report,
        methodology="matched_concurrent",
        serial_qualification_eligible=False,
        wave_size=6,
        waves=len(events) // 6,
        wall_ns=max(e["ended_ns"] for e in events)
        - min(e["started_ns"] for e in events),
        summed_attempt_ns=total["elapsed_ns"],
        costs=dict(arms=arms, total=total),
    )
