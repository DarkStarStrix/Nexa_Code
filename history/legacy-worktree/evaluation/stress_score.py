"""Score a complete replay with per-question output, leaving original measurements intact."""

import argparse
import collections
import json
import math
import statistics
from pathlib import Path

from stress_replay import REAL_REPO_MANIFESTS, frozen_manifest


def grade(kind, row):
    if "error" in row:
        return "error"
    ranks = row["ranks"]
    evidence = {role for hit in ranks for role in hit}
    if kind == "pair":
        return ("miss", "partial", "complete")[len(evidence)]
    if kind == "inverted" and "witness" in evidence:
        return "counterevidence"
    if kind == "ambiguous":
        return "claimed_unique" if row["link"] else "no_unique_claim"
    if not ranks:
        return "abstained" if row["status"] in ("empty", "insufficient_evidence") else "other_empty"
    return "unwarranted_pair" if row["link"] else "unlinked_candidates"


def summarize(manifest, observations):
    spec = frozen_manifest(manifest)
    cases = {case["id"]: case for case in spec["cases"]}
    data = [json.loads(line) for line in observations.read_text().splitlines()]
    digest = REAL_REPO_MANIFESTS.get(manifest.name)
    if digest and any(r.get("manifest_sha256") != digest or r["sha"] != spec["base_sha"] for r in data):
        raise ValueError("Observation does not match the frozen real-repository suite")
    shas = {r["sha"] for r in data}
    if len(shas) != 1:
        raise ValueError("Expected one SHA per replay")
    rounds = sorted({r["round"] for r in data})
    if len(rounds) < 2 or rounds != list(range(len(rounds))):
        raise ValueError("Incomplete rounds")
    expected = {(arm, name, n) for arm in ("mcp", "git") for name in cases for n in rounds}
    keys = {(r["arm"], r["id"], r["round"]) for r in data}
    if len(data) != len(expected) or keys != expected:
        raise ValueError("Missing or duplicate observations")
    out = dict(sha=shas.pop(), rounds=len(rounds) - 1, arms={})
    for arm in ("mcp", "git"):
        rows = [r for r in data if r["arm"] == arm and r["round"]]
        times = sorted(r["ms"] for r in rows if "error" not in r)
        counts = collections.defaultdict(collections.Counter)
        by_case = {}
        for id, case in cases.items():
            copies = sorted((r for r in rows if r["id"] == id), key=lambda r: r["round"])
            first = copies[0]
            stable = (
                len({json.dumps([r.get(k) for k in ("status", "link", "ranks", "places", "error")]) for r in copies})
                == 1
            )
            outcome = grade(case["kind"], first)
            counts[case["kind"]][outcome] += 1
            by_case[id] = dict(
                outcome=outcome,
                stable=stable,
                rank1=bool(first.get("ranks") and first["ranks"][0]),
                status=first.get("status"),
                link=first.get("link"),
                ranks=first.get("ranks"),
                places=first.get("places"),
            )
            if first.get("halo_trace_id"):
                by_case[id]["halo_trace_id"] = first["halo_trace_id"]
        out["arms"][arm] = dict(
            p50_ms=statistics.median(times) if times else None,
            p95_ms=times[math.ceil(0.95 * len(times)) - 1] if times else None,
            timed_calls=len(rows),
            errors=sum("error" in r for r in rows),
            errors_including_warmup=sum("error" in r for r in data if r["arm"] == arm),
            unstable=sum(not c["stable"] for c in by_case.values()),
            counts=counts,
            cases=by_case,
        )
    return out


def brief(summary):
    """Show quality, latency and one trace to inspect without dumping every coordinate."""
    compact = dict(sha=summary["sha"], rounds=summary["rounds"], arms={})
    for arm, result in summary["arms"].items():
        counts = result["counts"]
        pairs = counts.get("pair", {})
        compact["arms"][arm] = {
            "complete_pairs": [pairs.get("complete", 0), sum(pairs.values())],
            "controls": {k: v for k, v in counts.items() if k != "pair"},
            "p95_ms": result["p95_ms"],
            "errors_including_warmup": result["errors_including_warmup"],
            "unstable": result["unstable"],
        }
    for name, case in summary["arms"]["mcp"]["cases"].items():
        if case["outcome"] in {"error", "miss", "partial", "unwarranted_pair", "claimed_unique"}:
            compact["first_failure"] = {
                "case": name, "outcome": case["outcome"], "status": case["status"],
                "halo_trace_id": case.get("halo_trace_id"),
            }
            break
    return compact


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("stress_v1.json"))
    parser.add_argument("--brief", action="store_true", help="Print a short agent-facing scorecard and first failure")
    args = parser.parse_args()
    summary = summarize(args.manifest, args.observations)
    print(json.dumps(brief(summary) if args.brief else summary, indent=2))
