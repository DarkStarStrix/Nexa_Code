"""Check paired retrieval receipts, including source retention across different excerpt boundaries."""

import argparse
from collections import Counter
import json
from pathlib import Path

from experimental.local_storage import ACTIVE, local_only
from benchmarks.inputs import fingerprint, load, read
from benchmarks.metrics import CAPS, quantile, require
from benchmarks.replay import cases, checked_spans, check_charge, score
from benchmarks.store import existing
from benchmarks.runner import MANAGED_VERSIONS


def opened(row, choice):
    check_charge((row["seed"], row["follow"]), row["bytes"], row["c"])
    return {
        (p, n, text)
        for p, start, _, body, _ in checked_spans(row, choice)
        for n, text in enumerate(body.split("\n"), start)
    }


def compare(stable, managed):
    a, b = (load(path) for path in (stable, managed))
    require(
        a["version"] == "0.6.1" and b["version"] in MANAGED_VERSIONS,
        "Unexpected build pair",
    )
    require(
        dict(a, candidate=b["candidate"], version=b["version"]) == b,
        "Unmatched profiles",
    )
    jobs = cases(a, False)
    reports = []
    for profile in (a, b):
        identity, _ = fingerprint(profile)
        root = ACTIVE / "suite" / identity / "default"
        report = read(root / "replay.json")
        require(
            report["fingerprint"] == identity
            and report["stages"][-1]["stage"] == "replay",
            "Missing replay",
        )
        cells = existing(root, identity, jobs)
        # Validate every inspected range against the same Git objects again.
        grades = score(profile, jobs, cells)
        require(fingerprint(profile)[0] == identity, "Inputs changed while auditing")
        reports.append((identity, cells, grades))
    result = {}
    for cap in CAPS:
        tags = [t for t in jobs if t[2] == cap]
        totals = Counter()
        for t in tags:
            old, new = (opened(cells[t], jobs[t][1]) for _, cells, _ in reports)
            totals.update(
                unchanged=old == new,
                lost_lines=len(old - new),
                gained_lines=len(new - old),
            )
        row = dict(cases=len(tags), **totals)
        for name, (identity, cells, grades) in zip(
            ("stable", "managed"), reports, strict=True
        ):
            times = [ms for t in tags for ms in cells[t]["ms"]]
            stats = [r["candidate"] for r in grades if r["cap"] == cap]
            row[name] = dict(
                fingerprint=identity,
                requests=len(times),
                p50=quantile(times, 0.50),
                p95=quantile(times),
                p99=quantile(times, 0.99),
                over_200_ms=sum(t > 200 for t in times),
                bytes=sum(cells[t]["bytes"] for t in tags),
                excerpts=sum(g["count"] for g in stats),
                useful=sum(g["useful"] for g in stats),
                complete=sum(g["complete"] for g in stats),
                pins=sum(len(g["hits"]) for g in stats),
            )
        result[cap] = row
    return result


if __name__ == "__main__":
    local_only()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stable", type=Path)
    p.add_argument("managed", type=Path)
    args = p.parse_args()
    rows = compare(args.stable, args.managed)
    print(json.dumps(rows, indent=2))
    raise SystemExit(1 if any(r["lost_lines"] for r in rows.values()) else 0)
