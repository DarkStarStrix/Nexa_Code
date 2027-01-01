"""Score the 16 KiB release study offline. This cannot authenticate a blind study.

Run experimental/run -m benchmarks.qualification FILE. The JSON object contains
attempts (one row per id and arm, with the exact fields below) and controls
(one {trials, failures} object per control). Status 'wrong' means confidently
wrong. Warm milliseconds are per request. Elapsed time and returned bytes cover
the entire attempt, including failures and fallbacks. Count calls from one
through the first sufficient evidence, or use null when never sufficient.
Exit 0 means reported thresholds met, 1 missed, 2 invalid or incomplete input.
"""

import argparse
from collections import Counter
from decimal import Decimal
import json
import math
from pathlib import Path
import re
from statistics import median
import sys

from experimental.local_storage import check_path
from .metrics import quantile, require

ARMS = ("git", "stable", "managed")
RELEASE_BUDGET = 16 * 1024
STATUSES = ("supported", "incomplete", "wrong", "timeout", "abstained")
FIELDS = set(
    "id repo sha arm multihop budget_bytes status direct cited elapsed_ms "
    "returned_bytes warm_ms calls_to_evidence".split()
)
CONTROLS = (
    "wrong_revision",
    "out_of_scope",
    "silent_stale",
    "incorrect_source",
    "partial_publication",
    "prior_snapshot_loss",
    "false_premise_acceptance",
)
RECEIPTS = (
    "frozen_builds_policies_and_repository_pins",
    "sealed_questions_keys_and_evidence_pins",
    "independent_blind_authorship_and_grading",
    "complete_paired_attempts_including_failures_and_fallbacks",
    "raw_call_timings_byte_charges_and_sufficiency_points",
    "citation_text_and_scope_replayed_against_git",
    "control_trials_and_failure_injection_logs",
)


def _duration(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _validate(row):
    require(isinstance(row, dict) and row.keys() == FIELDS, "Invalid attempt fields")
    for field in ("id", "repo", "sha"):
        s = row[field]
        require(isinstance(s, str) and s and s.strip() == s, "Invalid identity")
    require(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", row["sha"]), "Invalid SHA")
    require(row["arm"] in ARMS and row["status"] in STATUSES, "Invalid arm or status")
    require(type(row["multihop"]) is bool, "Invalid multihop flag")
    for field in ("budget_bytes", "returned_bytes", "direct", "cited"):
        require(type(row[field]) is int and row[field] >= 0, "Invalid count")
    require(row["direct"] <= row["cited"], "Invalid direct citation count")
    require(row["budget_bytes"] == RELEASE_BUDGET, "Expected 16 KiB study")
    require(row["returned_bytes"] <= RELEASE_BUDGET, "Invalid byte budget")
    elapsed, times, calls = row["elapsed_ms"], row["warm_ms"], row["calls_to_evidence"]
    require(
        _duration(elapsed)
        and elapsed > 0
        and isinstance(times, list)
        and all(_duration(t) and t <= elapsed for t in times),
        "Invalid timing",
    )
    require(times or not row["returned_bytes"], "Missing request timings")
    require(
        calls is None or (type(calls) is int and 1 <= calls <= len(times)),
        "Invalid calls to sufficient evidence",
    )
    if row["status"] == "supported":
        require(
            calls and row["returned_bytes"] and row["direct"],
            "Supported decision requires direct evidence",
        )


def _paired(rows):
    require(isinstance(rows, list) and len(rows) == 180, "Expected 180 paired attempts")
    by_arm = {arm: {} for arm in ARMS}
    pins, questions = {}, {}
    for row in rows:
        _validate(row)
        key, repo, sha = row["id"], row["repo"], row["sha"]
        group = by_arm[row["arm"]]
        require(key not in group, "Duplicate attempt")
        group[key] = row
        require(pins.setdefault(repo, sha) == sha, "Different repository pin")
        identity = (repo, row["multihop"])
        require(
            questions.setdefault(key, identity) == identity, "Unmatched case metadata"
        )
    require(
        len(questions) == 60
        and all(group.keys() == questions.keys() for group in by_arm.values()),
        "Unmatched case IDs",
    )
    require(
        len(pins) == 3
        and Counter(r for r, _ in questions.values()) == {repo: 20 for repo in pins},
        "Expected 20 cases in each of three repositories",
    )
    require(
        sum(multi for _, multi in questions.values()) == 36,
        "Expected 36 multihop cases",
    )
    return by_arm, pins


def _citations(rows):
    return dict(
        direct=sum(r["direct"] for r in rows), cited=sum(r["cited"] for r in rows)
    )


def _paired_outcomes(groups, control):
    """Separate answer mix from citation quality on the same decisions."""
    managed = groups["managed"]
    other = groups[control]
    wins = {k for k, r in managed.items() if r["status"] == "supported"}
    baseline = {k for k, r in other.items() if r["status"] == "supported"}

    def totals(arm, keys):
        rows = [groups[arm][k] for k in keys]
        return dict(
            **_citations(rows),
            returned_bytes=sum(r["returned_bytes"] for r in rows),
            elapsed_ms=float(sum(Decimal(str(r["elapsed_ms"])) for r in rows)),
        )

    return {
        name: {
            "tasks": len(keys),
            control: totals(control, keys),
            "managed": totals("managed", keys),
        }
        for name, keys in (
            ("both", wins & baseline),
            ("control_only", baseline - wins),
            ("managed_only", wins - baseline),
            ("neither", managed.keys() - wins - baseline),
        )
    }


def _summary(rows, repos):
    counts = Counter(r["status"] for r in rows)
    n = counts["supported"]
    # Preserve the reported decimals through the inclusive savings comparison.
    elapsed = sum(Decimal(str(r["elapsed_ms"])) for r in rows)
    size = sum(r["returned_bytes"] for r in rows)
    times = [t for r in rows for t in r["warm_ms"]]
    calls = [r["calls_to_evidence"] for r in rows if r["calls_to_evidence"] is not None]
    return dict(
        **_citations(rows),
        by_repo={
            repo: _citations([r for r in rows if r["repo"] == repo]) for repo in repos
        },
        supported=n,
        incomplete=60 - n,
        statuses=dict(counts),
        multihop_supported=sum(
            r["multihop"] for r in rows if r["status"] == "supported"
        ),
        elapsed_ms=elapsed,
        returned_bytes=size,
        ms_per_supported=float(elapsed / n) if n else None,
        bytes_per_supported=size / n if n else None,
        warm_p95_ms=quantile(times) if times else None,
        warm_p99_ms=quantile(times, 0.99) if times else None,
        reached_sufficiency=len(calls),
        median_calls=median(calls) if calls else None,
    )


def _precision(row, numerator, denominator):
    return bool(
        row["cited"]
        and denominator
        and row["direct"] * denominator >= numerator * row["cited"]
    )


def _gates(arms):
    git, stable, managed = (arms[a] for a in ARMS)
    n = managed["supported"]

    def saves(field, percent):
        # Charge all attempts. Compare before rounding cost per supported result.
        return bool(
            n
            and git["supported"]
            and managed[field] * git["supported"] * 100
            <= git[field] * n * (100 - percent)
        )

    return dict(
        supported=n >= 54,
        multihop=managed["multihop_supported"] >= 31,
        direct_precision=_precision(managed, 85, 100),
        repository_precision=all(
            _precision(r, 80, 100) for r in managed["by_repo"].values()
        ),
        stable_support=n >= stable["supported"],
        stable_precision=_precision(managed, stable["direct"], stable["cited"]),
        zero_confidently_wrong=not managed["statuses"].get("wrong"),
        git_quality=n >= git["supported"]
        and _precision(managed, git["direct"], git["cited"]),
        time_savings=saves("elapsed_ms", 15),
        byte_savings=saves("returned_bytes", 25),
        warm_p95=managed["warm_p95_ms"] is not None and managed["warm_p95_ms"] <= 110,
        warm_p99=managed["warm_p99_ms"] is not None and managed["warm_p99_ms"] <= 250,
        calls=managed["median_calls"] is not None and managed["median_calls"] <= 4,
    )


def score(payload):
    require(
        isinstance(payload, dict) and payload.keys() == {"attempts", "controls"},
        "Expected attempts and controls",
    )
    controls = payload["controls"]
    require(
        isinstance(controls, dict) and controls.keys() == set(CONTROLS),
        "Missing or unexpected control",
    )
    for control in controls.values():
        require(
            isinstance(control, dict)
            and control.keys() == {"trials", "failures"}
            and type(control["trials"]) is type(control["failures"]) is int
            and control["trials"] > 0
            and 0 <= control["failures"] <= control["trials"],
            "Expected positive control trial count and valid failure count",
        )
    groups, pins = _paired(payload["attempts"])
    arms = {a: _summary(group.values(), pins) for a, group in groups.items()}
    gates = _gates(arms)
    for summary in arms.values():
        summary["elapsed_ms"] = float(summary["elapsed_ms"])
    control_gates = {k: v["failures"] == 0 for k, v in controls.items()}
    return dict(
        budget_bytes=RELEASE_BUDGET,
        pins=pins,
        arms=arms,
        paired_outcomes={a: _paired_outcomes(groups, a) for a in ("git", "stable")},
        gates=gates,
        controls=controls,
        control_gates=control_gates,
        reported_thresholds_met=all(gates.values()) and all(control_gates.values()),
        verified_blind_study=False,
        required_receipt_checks={key: "unverified" for key in RECEIPTS},
    )


def _unique(pairs):
    fields = dict(pairs)
    require(len(fields) == len(pairs), "Duplicate JSON field")
    return fields


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args(argv)
    try:
        payload = json.loads(
            check_path(args.file).read_bytes(), object_pairs_hook=_unique
        )
        report = score(payload)
        print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
        return 0 if report["reported_thresholds_met"] else 1
    except (ValueError, OSError, OverflowError, RecursionError) as exc:
        print(f"Invalid qualification input: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
