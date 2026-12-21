"""Check actual one-call source delivery, independently of the addressability gate."""

import json
from pathlib import Path
import sys
import time
from nexa_code.config import load_config
from nexa_code.evidence import result_size
from nexa_code.repository import Revision
from experimental.qualify import source, verify, pace
from experimental.real import BASE, MANIFEST, coverage, inputs, metrics
from experimental.replay import rpc, server


def replay(root):
    sha, cases, before = inputs(root)
    build = source()
    rev = Revision(load_config(), "nexa", sha)
    entries = {e.path: e for e in rev.entries()}
    samples = []
    reads = {}
    largest = 0
    with server(16) as (child, info), rev.reader() as reader:
        for i, c in enumerate(cases):
            start = time.monotonic()
            result = rpc(
                child,
                "tools/call",
                name="discover",
                arguments=dict(
                    repo=rev.repo,
                    sha=sha,
                    passages=True,
                    question=c["question"],
                    max_calls=1,
                    max_bytes=8192,
                ),
            )["structuredContent"]
            samples.append(1000 * (time.monotonic() - start))
            largest = max(largest, result_size(result))
            if (
                largest > 8192
                or (result["sha"], result["scope"], result["repo"], result["coverage"])
                != (sha, "", rev.repo, "source_only")
                or result.keys()
                - {
                    "items",
                    "omitted",
                    "repo",
                    "scope",
                    "operation",
                    "sha",
                    "columns",
                    "session",
                    "coverage",
                    "truncated",
                }
            ):
                raise ValueError("Unexpected source, claim or budget")
            hits = [
                dict(path=p, span=[a, b], text=text, encoding="utf-8")
                for p, _, a, b, _, text in result["items"]
                if text is not None
            ]
            verify(reader, entries, hits)
            reads[c["id"]] = dict(items=hits)
            if (i + 1) % 100 == 0:
                print(i + 1, file=sys.stderr, flush=True)
            pace(start)
    if source() != build:
        raise ValueError("Source changed")
    return dict(
        server=info,
        source=build,
        sha=sha,
        manifest=MANIFEST,
        baseline=BASE,
        count=len(cases),
        max_bytes=largest,
        latency=metrics(samples),
        verified_bodies=sum(len(x["items"]) for x in reads.values()),
        returned_lines=coverage(cases, before, reads),
    )


if __name__ == "__main__":
    report = replay(Path(sys.argv[1]))
    print(json.dumps(report, indent=2))
    sys.exit(int(report["returned_lines"]["unreachable_lines"] != 0))
