"""Inventory development receipts and compare only aggregate results with matching keys."""

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import sys


def inventory(root, dest):
    groups = defaultdict(list)
    for parent in ("development", "evaluation", "research", "model"):
        for p in (root / parent).iterdir():
            if match := re.match(
                r"(?:dev|(?:statement(?:-fresh|-build|-open)?|assembly|operation|decisions|outcomes|behavior|coverage|handoffs?|program|receiver|state)-)(\d+)\b",
                p.name,
            ):
                groups[int(match[1])].append(p)
    base = json.loads((root / "development/dev237-fresh.json").read_bytes())
    totals = Counter()
    with dest.open("w", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            "dev artifacts earlier_coverage earlier_multi fresh_complete fresh_multi fresh_cross relevant excerpts median_ms p95_ms historical_lost historical_regressed new_proofs".split()
        )
        for version in range(1, max(groups) + 1):
            row = [version, len(groups[version])]
            old = root / f"development/dev{version}-coverage.json"
            early = {}
            if old.exists():
                data = json.loads(old.read_bytes())
                if (
                    data["baseline"].get("capture")
                    == "009a86d8154cc83a5276e08a4008ea9a294d60991d940459c633231e88bba0c4"
                ):
                    early = data["candidate"]
                    totals["earlier"] += 1
            row.extend([early.get("full_ranges"), early.get("multi")])
            new = root / f"development/dev{version}-fresh.json"
            if new.exists():
                record = json.loads(new.read_bytes())
                if any(
                    record.get(k) != base[k]
                    for k in ("manifest", "sha", "max_bytes", "questions")
                ):
                    raise ValueError(f"Incompatible aggregate: {new.name}")
                a = record["candidate"]["accuracy"]
                t = record["candidate"]["timings"]["warm"]
                row.extend(
                    a.get(k)
                    for k in (
                        "complete",
                        "multi",
                        "cross_complete",
                        "relevant",
                        "total",
                    )
                )
                row.extend([t["median_ms"], t["p95_ms"]])
                totals["fresh"] += 1
            row += [""] * (11 - len(row))
            prior = root / f"development/dev{version}-historical.json"
            if prior.exists():
                a = json.loads(prior.read_bytes())
                if (
                    a["baseline"]
                    == "cbdbb999918aa550d413a892fd670a5ae2acc593d03f709eb977ed32024a24d0"
                ):
                    row.extend(a.get(k) for k in ("lost", "regressions", "new_proofs"))
                    totals["historical"] += 1
            writer.writerow(row + [""] * (14 - len(row)))
            totals["documented"] += int(bool(groups[version]))
    print(totals)


if __name__ == "__main__":
    inventory(Path(sys.argv[1]), Path(sys.argv[2]))
