"""Account for answer time from a completed, serial trial.

Use experimental/run -m benchmarks.audit.trial_costs PROFILE PLAN EVENTS GRADES
with the same trusted local inputs and exit codes as trial_receipts. The
projections assume the observed mean per attempt, including failures. They
cannot predict the difficulty of selected cases or qualify a new build.
"""

import argparse
from itertools import pairwise
import json
import os
from pathlib import Path
from subprocess import SubprocessError
import sys

from benchmarks.audit.trial_receipts import validate
from benchmarks.inputs import load
from benchmarks.metrics import require
from benchmarks.qualification import ARMS, _unique
from experimental.local_storage import check_path, local_only


def _totals(events):
    before = inside = between = after = no_request = 0
    elapsed = requests = failures = empty = 0
    for event in events:
        start, end = event["started_ns"], event["ended_ns"]
        elapsed += end - start
        calls = event["requests"]
        if not calls:
            # Without a callback there is no boundary for a first or last gap.
            empty += 1
            no_request += end - start
            continue
        requests += len(calls)
        failures += sum(not c["ok"] for c in calls)
        before += calls[0]["start_ns"] - start
        inside += sum(c["end_ns"] - c["start_ns"] for c in calls)
        between += sum(b["start_ns"] - a["end_ns"] for a, b in pairwise(calls))
        after += end - calls[-1]["end_ns"]
    phases = dict(
        before_first=before,
        inside_requests=inside,
        between_requests=between,
        after_last=after,
        no_request=no_request,
    )
    require(sum(phases.values()) == elapsed, "Unaccounted answer time")
    return dict(
        attempts=len(events),
        attempts_without_requests=empty,
        requests=requests,
        failed_requests=failures,
        elapsed_ns=elapsed,
        phases_ns=phases,
    )


def summarize(profile, plan, events, grades):
    """Validate the complete panel before emitting aggregate timing only."""
    report = validate(profile, plan, events, grades)
    arms = {arm: _totals([e for e in events if e["arm"] == arm]) for arm in ARMS}
    total = _totals(events)
    managed = arms["managed"]
    return dict(
        scope=(
            "Dispatch through submission, including failures. Excludes setup, "
            "inter-attempt pauses and grading. Time outside requests includes "
            "model work, transport and scheduling."
        ),
        arms=arms,
        total=total,
        projected_answer_seconds=dict(
            managed_12=12
            * managed["elapsed_ns"]
            / (managed["attempts"] * 1_000_000_000),
            full_180=180 * total["elapsed_ns"] / (total["attempts"] * 1_000_000_000),
        ),
        reported_thresholds_met=report["reported_thresholds_met"],
        verified_blind_study=report["verified_blind_study"],
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("profile", "plan", "events", "grades"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args(argv)
    try:
        local_only()
        docs = [
            json.loads(check_path(p).read_bytes(), object_pairs_hook=_unique)
            for p in (args.plan, args.events, args.grades, args.profile)
        ]
        profile = load(args.profile)
        require(profile == docs.pop(), "Profile changed during validation")
        result = summarize(profile, *docs)
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
        return 0 if result["reported_thresholds_met"] else 1
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        OverflowError,
        RecursionError,
        SubprocessError,
    ) as exc:
        print(f"Invalid trial receipt: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    sys.exit(main())
