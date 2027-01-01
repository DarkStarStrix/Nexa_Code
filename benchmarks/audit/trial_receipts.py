"""Join measured warm-only attempts and unblinded grades to a frozen plan.

Use experimental/run -m benchmarks.audit.trial_receipts PROFILE PLAN EVENTS GRADES.
The four local JSON files contain a benchmarks.inputs profile, a pre-study plan,
a list of serial attempts on one monotonic clock and a reviews/controls object.
See test_trial_receipts.panel for the wire format. Count every request, including
retries, errors and fallback. The two evidence ordinals are one-based or null.
Hash the exact answer bytes even for an empty timeout. Cold controls run separately.
Plans require max_calls. If seconds is specified, it covers dispatch to submission.

This checks consistency. Keep the original freeze, transcripts, labels, control
logs and blind assignment receipts for independent review. Summaries alone cannot
prove authorship, isolation, completeness, actual builds, citation support or
the correctness of an evidence ordinal. Exit codes match benchmarks.qualification.
"""

import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import re
from subprocess import SubprocessError
import sys

from benchmarks.inputs import dump, load
from benchmarks.metrics import require
from benchmarks.qualification import ARMS, RELEASE_BUDGET, _duration, _unique, score
from experimental.local_storage import check_path, local_only

QUESTION = "id repo sha multihop question_sha256"
EVENT = (
    "id arm repo sha question_sha256 model build limits started_ns ended_ns "
    "answer_sha256 requests"
)
REVIEW = (
    "id arm answer_sha256 status direct cited first_relevant_call calls_to_evidence"
)


def _fields(value, fields):
    require(
        isinstance(value, dict) and value.keys() == set(fields.split()),
        "Invalid receipt fields",
    )


def _text(s):
    return isinstance(s, str) and s and s.strip() == s


def _digest(s):
    return _text(s) and re.fullmatch("[a-f0-9]{64}", s)


def _count(n):
    return type(n) is int and n >= 0


def _manifest(profile, plan):
    _fields(plan, "builds model limits questions")
    repos, builds, limits = profile["repos"], plan["builds"], plan["limits"]
    require(
        isinstance(repos, dict) and repos.keys() == {"code", "inference", "nexa"},
        "Unexpected repository set",
    )
    _fields(builds, " ".join(ARMS))
    require(
        _text(plan["model"])
        and all(map(_text, builds.values()))
        and len(set(builds.values())) == len(ARMS),
        "Invalid build or model",
    )
    require(
        isinstance(limits, dict)
        and _count(limits.get("budget_bytes"))
        and limits["budget_bytes"] == RELEASE_BUDGET,
        "Expected 16 KiB study",
    )
    require(_count(limits.get("max_calls")) and limits["max_calls"], "Invalid call cap")
    if "seconds" in limits:
        seconds = limits["seconds"]
        require(_duration(seconds) and seconds > 0, "Invalid deadline in seconds")
    require(
        isinstance(plan["questions"], list) and len(plan["questions"]) == 60,
        "Expected 60 questions",
    )
    questions, seen = {}, set()
    for q in plan["questions"]:
        _fields(q, QUESTION)
        repo, key, digest = q["repo"], q["id"], q["question_sha256"]
        require(
            _text(repo)
            and repo in repos
            and q["sha"] == repos[repo]["sha"]
            and q["sha"] != "0" * 40,
            "Wrong pin",
        )
        require(
            _text(key)
            and key not in questions
            and _digest(digest)
            and (repo, digest) not in seen,
            "Duplicate or invalid question",
        )
        questions[key] = q
        seen.add((repo, digest))
    return questions


def _measure(event, review):
    start, end, calls = event["started_ns"], event["ended_ns"], event["requests"]
    require(_count(start) and _count(end) and start < end, "Invalid attempt clock")
    limits = event["limits"]
    if "seconds" in limits and (end - start) / 1_000_000_000 > limits["seconds"]:
        require(review["status"] == "timeout", "Late attempt must be a timeout")
    require(
        isinstance(calls, list) and len(calls) <= limits["max_calls"],
        "Invalid request count",
    )
    last, times, size = start, [], 0
    for call in calls:
        _fields(call, "start_ns end_ns returned_bytes ok warm")
        a, b = call["start_ns"], call["end_ns"]
        require(
            _count(a) and _count(b) and last <= a < b <= end, "Invalid serial clock"
        )
        require(
            call["warm"] is True
            and type(call["ok"]) is bool
            and _count(call["returned_bytes"]),
            "Invalid warm request",
        )
        size += call["returned_bytes"]
        times.append((b - a) / 1e6)
        last = b

    def point(index):
        if index is None:
            return None
        require(_count(index) and 1 <= index <= len(calls), "Invalid evidence ordinal")
        call = calls[index - 1]
        require(
            call["ok"] and call["returned_bytes"], "Evidence on a failed or empty read"
        )
        return (call["end_ns"] - start) / 1e6

    first, enough = review["first_relevant_call"], review["calls_to_evidence"]
    detail = dict(first_relevant_ms=point(first), sufficient_ms=point(enough))
    require(
        enough is None or (first is not None and first <= enough),
        "Reversed evidence points",
    )
    require(not review["direct"] or first is not None, "Missing first relevant call")
    return dict(
        warm_ms=times, returned_bytes=size, elapsed_ms=(end - start) / 1e6
    ), detail


def validate(profile, plan, events, grades):
    """Use a separately frozen, trusted plan and a profile from benchmarks.inputs.load."""
    return _validate(profile, plan, events, grades, _serial)


def _serial(events):
    spans = sorted((e["started_ns"], e["ended_ns"]) for e in events)
    require(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), "Overlapping attempts")


def _paired_outcomes(rows, supported, control):
    """Separate answer mix from citation quality on the same decisions."""
    wins = supported["managed"]
    baseline = supported[control]

    def totals(arm, keys):
        subset = [r for r in rows if r["arm"] == arm and r["id"] in keys]
        return dict(
            direct=sum(r["direct"] for r in subset),
            cited=sum(r["cited"] for r in subset),
            returned_bytes=sum(r["returned_bytes"] for r in subset),
            elapsed_ms=float(sum(Decimal(str(r["elapsed_ms"])) for r in subset)),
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
            ("neither", {r["id"] for r in rows} - wins - baseline),
        )
    }


def _validate(profile, plan, events, grades, check_dispatch):
    """Validate each raw receipt, then enforce the study's dispatch protocol."""
    questions = _manifest(profile, plan)
    _fields(grades, "reviews controls")
    reviews = {}
    require(
        isinstance(grades["reviews"], list) and isinstance(events, list),
        "Expected lists",
    )
    for r in grades["reviews"]:
        _fields(r, REVIEW)
        require(
            _text(r["id"]) and r["arm"] in ARMS and _digest(r["answer_sha256"]),
            "Invalid review identity",
        )
        key = (r["id"], r["arm"])
        require(key not in reviews, "Duplicate review")
        reviews[key] = r
    rows = []
    requests = {a: dict(attempts=0, failures=0) for a in ARMS}
    points = {a: {} for a in ARMS}
    supported = {a: set() for a in ARMS}
    for event in events:
        _fields(event, EVENT)
        key, arm = event["id"], event["arm"]
        require(_text(key) and key in questions and arm in ARMS, "Unknown attempt")
        q = questions[key]
        require(
            all(event[k] == q[k] for k in ("repo", "sha", "question_sha256"))
            and event["model"] == plan["model"]
            and event["build"] == plan["builds"][arm]
            and dump(event["limits"]) == dump(plan["limits"]),
            "Attempt differs from plan",
        )
        review = reviews.pop((key, arm), None)
        require(
            review and event["answer_sha256"] == review["answer_sha256"],
            "Missing or mismatched review",
        )
        costs, points[arm][key] = _measure(event, review)
        requests[arm]["attempts"] += len(event["requests"])
        requests[arm]["failures"] += sum(not c["ok"] for c in event["requests"])
        if review["status"] == "supported":
            supported[arm].add(key)
        rows.append(
            dict(
                id=key,
                arm=arm,
                repo=q["repo"],
                sha=q["sha"],
                multihop=q["multihop"],
                budget_bytes=event["limits"]["budget_bytes"],
                **costs,
                **{
                    k: review[k]
                    for k in ("status", "direct", "cited", "calls_to_evidence")
                },
            )
        )
    require(not reviews, "Unused review")
    check_dispatch(events)
    result = score(dict(attempts=rows, controls=grades["controls"]))
    result.update(
        requests=requests,
        paired_outcomes={
            a: _paired_outcomes(rows, supported, a) for a in ("git", "stable")
        },
        evidence_points=points,
        lost_decisions={
            a: sorted(supported[a] - supported["managed"]) for a in ("git", "stable")
        },
    )
    return result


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
        report = validate(profile, *docs)
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
        return 0 if report["reported_thresholds_met"] else 1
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
