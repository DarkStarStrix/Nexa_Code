"""Audit inspect capacity on initial file misses. Only the last read uses the answer key."""

from collections import Counter
import json
from pathlib import Path
import sys
import statistics
import time

from nexa_code.config import load_config
from nexa_code.repository import Revision
from experimental.inspect_audit import select
from experimental.qualify import (
    PRIOR,
    fingerprint,
    journey,
    pace,
    source,
    verify,
)
from experimental.real import inputs, measure
from experimental.replay import server


def audit(root, first):
    if fingerprint(first) != PRIOR:
        raise ValueError("Unexpected discovery capture")
    sha, cases, _ = inputs(root)
    config = load_config()
    rev = Revision(config, "nexa", sha)
    counts = Counter()
    largest = 0
    entries = {e.path: e for e in rev.entries()}
    available = []
    with server(43) as (child, _), rev.reader() as reader:
        for c in cases:
            groups = [
                g
                for g in c.get("acceptable_alternative_groups", [])
                if g["all_required"]
            ]
            targets = [{x["path"] for x in g["all_required"]} for g in groups]
            old = first[c["id"]]["items"]
            paths = {x["path"] for x in old}
            if not targets or any(t <= paths for t in targets):
                continue
            start = time.monotonic()
            counts["missing_files"] += 1

            def select_reads(items):
                # Only the last inspection is answer-key assisted.
                choices = [refs for g in groups if (refs := select(g, items))]
                return min(choices, key=len) if choices else []

            responses, full, _, size = journey(
                child, sha, c["question"], select_reads=select_reads
            )
            verify(reader, entries, full["items"] + full["reads"])
            if [i["ref"] for i in full["first"]] != [x["ref"] for x in old]:
                raise ValueError("Changed discovery")
            files = {x["path"] for x in full["items"]}
            counts["files_found"] += any(t <= files for t in targets)
            counts["ranges_found"] += bool(select_reads(full["items"]))
            actual = {
                (x["path"], n)
                for x in full["reads"]
                for n in range(x["span"][0], x["span"][1] + 1)
            }
            counts["all_lines_read"] += any(
                all(
                    (r["path"], n) in actual
                    for r in g["all_required"]
                    for n in range(r["line_start"], r["line_end"] + 1)
                )
                for g in groups
            )
            largest = max(largest, size)
            spent = sum(
                len(
                    json.dumps(
                        dict(page, session="0" * 21), separators=(",", ":")
                    ).encode()
                )
                for key, page in responses.items()
                if key != "inspect"
            )
            available.append(8192 - spent)
            pace(start)
    if largest > 8192 or counts["missing_files"] != 40:
        raise ValueError("Unexpected audit population or budget")
    return dict(
        sha=sha,
        source=source(),
        max_bytes_used=largest,
        median_read_budget=statistics.median(available),
        minimum_read_budget=min(available),
        answer_key_assisted_inspect=True,
        **counts,
    )


if __name__ == "__main__":
    archive = Path(sys.argv[1])
    capture = {}
    measure(archive, 1, capture=capture)
    data = {
        k: {name: v for name, v in a.items() if name != "session"}
        for k, (a, _) in capture.items()
    }
    print(json.dumps(audit(archive, data), indent=2))
