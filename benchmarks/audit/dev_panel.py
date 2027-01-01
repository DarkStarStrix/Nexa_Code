"""Choose a small repeatable development screen from a completed comparison.

No live calls, new grades or qualification. Only questions and pins may leave
the selector. Historical costs are reported after selection, never used by it.
"""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import combinations
import json
import os
from pathlib import Path
from subprocess import SubprocessError
import sys

from benchmarks.audit.trial_receipts import validate
from benchmarks.audit.completed import CompletedTrial
from benchmarks.inputs import dump, load
from benchmarks.metrics import require
from benchmarks.store import output
from experimental.local_storage import active_root, local_only

KINDS = ("missing_source", "opened_all", "supported_git", "supported_native")


def _kind(row):
    opened, total = row["opened_pins"], row["total_pins"]
    require(
        type(opened) is type(total) is int and 0 <= opened <= total and total > 0,
        "Invalid source counts",
    )
    if row["status"] != "supported":
        return "missing_source" if opened < total else "opened_all"
    return (
        "supported_git"
        if any(t.startswith("git_") for t in row["tools"])
        else "supported_native"
    )


def _choose(keys, kind, multi):
    """Cover distinct outcomes first, then balance misses and multi-hop cases."""

    def priority(group):
        kinds = [kind[k] for k in group]
        misses = sum(x in KINDS[:2] for x in kinds)
        return -len(set(kinds)), abs(2 - misses), abs(2 - sum(multi[k] for k in group))

    # At most 4,845 groups per repo. Input order breaks ties by question hash.
    return min(combinations(keys, 4), key=priority)


def select(profile, plan, events, grades, tasks, details):
    validate(profile, plan, events, grades)
    questions = {q["id"]: q for q in plan["questions"]}
    require(tasks.keys() == details.keys() == questions.keys(), "Different task sets")
    managed = {e["id"]: e for e in events if e["arm"] == "managed"}
    statuses = {
        r["id"]: r["status"] for r in grades["reviews"] if r["arm"] == "managed"
    }
    kind = {}
    for key, q in questions.items():
        task, row = tasks[key], details[key]["managed"]
        require(
            task["repo"] == q["repo"]
            and sha256(task["question"].encode()).hexdigest() == q["question_sha256"],
            "Task differs from frozen plan",
        )
        require(
            row["status"] == statuses[key]
            and isinstance(row["tools"], list)
            and all(isinstance(t, str) for t in row["tools"])
            and len(row["tools"]) == len(managed[key]["requests"]),
            "Inconsistent review details",
        )
        kind[key] = _kind(row)

    multi = {k: q["multihop"] for k, q in questions.items()}
    order = sorted(questions, key=lambda k: (questions[k]["question_sha256"], k))
    selected, coverage = set(), {}
    for repo in sorted(profile["repos"]):
        keys = [k for k in order if questions[k]["repo"] == repo]
        require(len(keys) == 20, "Expected 20 questions per repo")
        group = _choose(keys, kind, multi)
        selected.update(group)
        counts = Counter(kind[k] for k in group)
        coverage[repo] = {name: counts[name] for name in KINDS}

    prompts = [
        dict(
            repo=questions[k]["repo"],
            sha=questions[k]["sha"],
            question=tasks[k]["question"],
        )
        for k in order
        if k in selected
    ]
    elapsed = sum(managed[k]["ended_ns"] - managed[k]["started_ns"] for k in selected)
    report = dict(
        development_only=True,
        model_calls=0,
        questions=len(prompts),
        multihop=sum(multi[k] for k in selected),
        prior_outcomes=coverage,
        archived_answer_seconds=elapsed / 1e9,
        panel_sha256=sha256(dump(prompts).encode()).hexdigest(),
    )
    return report, prompts


def screen(profile, trial, seal, out=None):
    archive = CompletedTrial(trial, seal)
    names = (
        "plan.json",
        "events.json",
        "unblinded.json",
        "tasks.json",
        "review-details.json",
    )
    report, prompts = select(profile, *(archive.read(name) for name in names))
    archive.recheck()
    if out is not None:
        path = output(out)
        require(
            path.is_relative_to(active_root())
            and not path.is_relative_to(archive.root),
            "Keep development prompts in private storage outside the trial",
        )
        with open(
            path, "x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)
        ) as f:
            f.write(dump(prompts))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--seal", required=True)
    parser.add_argument("--out", type=Path, help="New private development prompt file")
    args = parser.parse_args(argv)
    try:
        local_only()
        report = screen(load(args.profile), args.trial, args.seal, args.out)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        AttributeError,
        SubprocessError,
    ) as exc:
        print(f"Invalid development input: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    sys.exit(main())
