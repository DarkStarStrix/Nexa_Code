"""Unhinted discovery on historical questions. No rubric enters the MCP process."""

import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

from nexa_code.config import load_config
from nexa_code.evidence import result_size, verified_blob
from nexa_code.repository import Revision
from experimental.replay import rpc

MANIFEST = "6d4da2bd3bdd1cb8e157942a8ae615c303100aec510c238da9b9f295e81c9154"
BASE = "cbdbb999918aa550d413a892fd670a5ae2acc593d03f709eb977ed32024a24d0"


def checked(file, digest):
    raw = file.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Frozen input changed")
    return raw


def inputs(root):
    folder = root / "nexa-code-qualification-v4/evaluation"
    manifest = json.loads(checked(folder / "frozen/manifest.json", MANIFEST))
    cases = []
    for name, meta in sorted(manifest["files"].items()):
        raw = checked(folder / name, meta["sha256"])
        if name.endswith(".jsonl"):
            cases.extend(map(json.loads, raw.splitlines()))
    base = checked(
        root / ".local-releases/0.5.8.dev122/verification/0.5.7-original.jsonl", BASE
    )
    before = {k: spans for k, _, spans in map(json.loads, base.splitlines())}
    if (
        len(cases) != 400
        or {c["id"] for c in cases} != before.keys()
        or len(before) != 400
    ):
        raise ValueError("Unexpected case set")
    return manifest["source_commit"], cases, before


def metrics(samples):
    return dict(
        n=len(samples),
        median_ms=round(statistics.median(samples), 2),
        p95_ms=round(sorted(samples)[int(0.95 * len(samples) - 1e-9)], 2),
        over_100_ms=sum(t > 100 for t in samples),
    )


def measure(root, repeats=2, *, capture=None):
    sha, cases, before = inputs(root)
    rev = Revision(load_config(), "nexa", sha)
    entries = {e.path: e for e in rev.entries()}
    report = dict(
        sha=sha,
        manifest=MANIFEST,
        baseline=BASE,
        files=len(entries),
        limit=8,
        budget=4096,
        runs=[],
        changed=0 if repeats > 1 else None,
    )
    fingerprints = {}
    expanded = {}
    expansion_ms = []
    questions = sorted(cases, key=lambda c: c["id"])
    for seed in range(repeats):
        with (
            rev.reader() as reader,
            subprocess.Popen(
                [sys.executable, "-P", "-B", "-m", "experimental.navigator"],
                env=dict(os.environ, PYTHONHASHSEED=str(seed + 1)),
                text=True,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            ) as child,
        ):
            try:
                info = rpc(child, "initialize")
                report["server"] = info["serverInfo"]
                times = []
                for i, c in enumerate(questions):
                    args = dict(
                        repo=rev.repo,
                        sha=sha,
                        question=c["question"],
                        budget=report["budget"],
                        limit=report["limit"],
                    )
                    t = time.monotonic()
                    out = rpc(child, "tools/call", name="discover", arguments=args)[
                        "structuredContent"
                    ]
                    duration = time.monotonic() - t
                    times.append(1000 * duration)
                    if (out["repo"], out["sha"], out["scope"]) != (
                        rev.repo,
                        sha,
                        "",
                    ) or result_size(out) > args["budget"]:
                        raise ValueError("Wrong source or byte limit")
                    initial_size = result_size(out)
                    sid = out.pop("session")
                    if seed == 0 and out["items"]:
                        refs = [x["ref"] for x in out["items"]]
                        t2 = time.monotonic()
                        more = rpc(
                            child,
                            "tools/call",
                            name="follow",
                            arguments=dict(
                                session=sid, refs=refs, direction="outline", limit=32
                            ),
                        )["structuredContent"]
                        expansion_ms.append(1000 * (time.monotonic() - t2))
                        if (
                            more["sha"] != sha
                            or more["session"] != sid
                            or more["scope"]
                            or result_size(more) + initial_size > 8192
                        ):
                            raise ValueError("Changed or oversized outline")
                        sources = {x["ref"]: x["path"] for x in out["items"]}
                        for x in more["items"]:
                            if sources[x["origin"]] != x["path"]:
                                raise ValueError("Outline changed path")
                        if capture is not None:
                            capture[c["id"]] = ({**out, "session": sid}, more)
                        expanded[c["id"]] = dict(items=out["items"] + more["items"])
                    elif seed == 0:
                        expanded[c["id"]] = out
                    if set(out) - {
                        "repo",
                        "sha",
                        "scope",
                        "items",
                        "operation",
                        "omitted",
                        "next_offset",
                    }:
                        raise ValueError("Unexpected discovery claim")
                    if seed == 0:
                        fingerprints[c["id"]] = out
                        for x in out["items"]:
                            a, b = x["span"]
                            lines = verified_blob(reader, entries[x["path"]]).split(
                                b"\n"
                            )
                            if (
                                not 1
                                <= a
                                <= x["line"]
                                <= b
                                <= len(lines) - (not lines[-1])
                                or x["preview"]
                                != lines[x["line"] - 1].decode("utf8", "replace")[:144]
                            ):
                                raise ValueError("Bad preview")
                    else:
                        report["changed"] += int(out != fingerprints[c["id"]])
                    if (i + 1) % 100 == 0:
                        print(
                            seed + 1,
                            i + 1,
                            metrics(times[1:]),
                            file=sys.stderr,
                            flush=True,
                        )
                    time.sleep(max(0.06, 5 * (time.monotonic() - t)))
            finally:
                child.stdin.close()
        if child.returncode:
            raise RuntimeError("Server exited unsuccessfully")
        report["runs"].append(
            dict(
                cold_ms=round(times[0], 2), warm=metrics(times[1:]), all=metrics(times)
            )
        )
    report["previews_checked"] = sum(len(r["items"]) for r in fingerprints.values())
    report["ordered_results_sha256"] = hashlib.sha256(
        json.dumps(fingerprints, sort_keys=True).encode()
    ).hexdigest()
    report["coverage"] = coverage(cases, before, fingerprints)
    report["with_outline"] = coverage(cases, before, expanded)
    report["outline_latency"] = metrics(expansion_ms)
    return report


def coverage(cases, before, results):
    scored = full = first = any_hit = prior = miss = protected = 0
    file_hit = paths_complete = 0
    for c in cases:
        groups = [
            {
                (r["path"], i)
                for r in g["all_required"]
                for i in range(r["line_start"], r["line_end"] + 1)
            }
            for g in c.get("acceptable_alternative_groups", [])
            if g["all_required"]
        ]
        if not groups:
            continue
        scored += 1
        relevant = set.union(*groups)
        key = c["id"]
        old = {(p, i) for p, _, a, b in before[key] for i in range(a, b + 1)} & relevant
        prior += len(old)
        paths = {x["path"] for x in results[key]["items"]}
        file_hit += any(p in paths for p, _ in relevant)
        paths_complete += any(all(p in paths for p, _ in group) for group in groups)
        hits = set()
        for j, x in enumerate(results[key]["items"]):
            a, b = x["span"]
            hits.update((x["path"], n) for n in range(a, b + 1))
            if j == 0:
                first += bool(hits & relevant)
        any_hit += bool(hits & relevant)
        full += any(g <= hits for g in groups)
        miss += len(old - hits)
        protected += bool(old - hits)
    return dict(
        with_required_lines=scored,
        any_file=file_hit,
        all_required_files=paths_complete,
        first_overlaps=first,
        any_overlap=any_hit,
        all_required_reachable=full,
        baseline_reference_lines=prior,
        unreachable_lines=miss,
        cases_with_unreachable_lines=protected,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            measure(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 2),
            indent=2,
        )
    )
