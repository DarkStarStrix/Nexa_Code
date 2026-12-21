"""Check a local pilot's recorded evidence. Never modifies a running server."""

import hashlib
import json
from pathlib import Path
import statistics
import sys
from experimental.qualify import BASE, FRESH, MANIFEST, screens, source
from experimental.trial import ORDER, TASK

HERE = Path(__file__).resolve().parent


def compare(trial):
    if (
        trial["order"],
        trial["max_calls"],
        trial["max_bytes"],
        trial["timeout"],
        trial["task"],
    ) != (ORDER, 8, 16384, 240, TASK):
        raise ValueError("Trial controls changed")
    rows = trial["cases"]
    if [r["id"] for r in rows] != [str(i) + arm for i, arm in enumerate(ORDER)]:
        raise ValueError("Missing or reordered trials")
    # Keep the original control, including its budget violation. Only a single
    # invalid local control may be supplemented. Never replace an edit failure.
    extra = trial.get("extra_control")
    if extra is not None:
        invalid = [
            r
            for r in rows
            if r["id"].endswith("A") and r["local_bytes_estimate"] > 16384
        ]
        if (
            len(invalid) != 1
            or not invalid[0]["original_pass"]
            or not invalid[0]["policy_pass"]
            or extra["id"] != f"{len(rows)}A"
        ):
            raise ValueError("Unexpected additional control")
        rows = [*rows, extra]
    for r in rows:
        arm = r["id"][-1]
        if (
            any(
                type(r[key]) is not int or r[key] < 0
                for key in (
                    "navigation_bytes",
                    "navigation_calls",
                    "local_bytes_estimate",
                    "local_searches",
                )
            )
            or (arm == "A" and (r["navigation_bytes"] or r["navigation_calls"]))
            or (arm == "B" and (r["local_bytes_estimate"] or r["local_searches"]))
            or (arm != "A" and not r["navigation_calls"])
            or not 0 <= r["relevant"] <= r["citations"]
        ):
            raise ValueError("Wrong trial arm or counts")
    summary = {}
    for arm in "ABC":
        group = [x for x in rows if x["id"][1] == arm]
        timed = [
            r["verify_s"]
            for r in group
            if r["original_pass"]
            and r["policy_pass"]
            and r["in_budget"]
            and 0 < r["verify_s"] <= 240
            and 0 < r["navigation_calls"] + r["local_searches"] <= 8
            and 0 < r["navigation_bytes"] + r["local_bytes_estimate"] <= 16384
        ]
        cited = sum(x["citations"] for x in group)
        valid = sum(x["relevant"] for x in group)
        if not 0 <= valid <= cited or any(r["citations"] <= 0 for r in group):
            raise ValueError("Incomplete citation review")
        summary[arm] = dict(
            attempts=len(group),
            passed=len(timed),
            median_s=statistics.median(timed) if timed else None,
            citation_precision=valid / cited,
        )
    return summary


def assess(folder):
    def read(name):
        return json.loads((folder / f"{name}-0.6.json").read_text())

    capture = read("release")
    history = capture["historical"]
    review = read("decisions")
    bodies = read("passages")
    trial = read("trial-expanded")
    build = source()
    if (
        any(data["source"] != build for data in (history, review, bodies))
        or trial["build"] != build
        or trial["client"]
        != hashlib.sha256((HERE / "lookup.py").read_bytes()).hexdigest()
        or trial["check"]
        != hashlib.sha256((HERE / "trial.py").read_bytes()).hexdigest()
    ):
        raise ValueError("Unmatched source")
    if (
        history["sha"] != bodies["sha"]
        or any(
            x["manifest"] != MANIFEST or x["baseline"] != BASE
            for x in (history, bodies)
        )
        or review["manifest"] != FRESH
    ):
        raise ValueError("Unmatched workload")
    if (history["questions"], bodies["count"], review["cases"]) != (400, 400, 40):
        raise ValueError("Incomplete replay")
    results = compare(trial)
    local = results["A"]
    initial_local = [
        r["verify_s"]
        for r in trial["cases"]
        if r["id"].endswith("A") and r["original_pass"] and r["policy_pass"]
    ]
    checks = screens(history, capture["holdout"])
    checks.update(
        verified_source_preservation=bodies["returned_lines"]["unreachable_lines"] == 0,
        precision=review["gates"]["precision"]
        and 100 * review["relevant"] >= 85 * review["citations"] > 0,
        complete=review["gates"]["complete"] and review["complete"] >= 30,
        multi=review["gates"]["multi"] and review["multi"] >= 15,
        verified_edits=all(r["passed"] == 3 for r in results.values()),
        edit_precision=all(
            r["citation_precision"] >= local["citation_precision"]
            for r in results.values()
        ),
        integrated_gain=results["C"]["passed"] == 3
        and local["passed"] == 3
        and results["C"]["median_s"] < local["median_s"]
        and len(initial_local) == 3
        and results["C"]["median_s"] < statistics.median(initial_local),
    )
    return dict(
        status="pilot_pass" if all(checks.values()) else "blocked",
        source=build,
        client=trial["client"],
        checks=checks,
        engineering=results,
        original_local_median_including_overruns=statistics.median(initial_local)
        if initial_local
        else None,
        scope="One controlled cross-module maintenance task and one frozen repository. No deployment.",
    )


if __name__ == "__main__":
    report = assess(HERE / "results")
    print(json.dumps(report, indent=2))
    sys.exit(int(report["status"] == "blocked"))
