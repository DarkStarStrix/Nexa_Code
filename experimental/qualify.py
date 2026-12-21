"""Run the read-only release screen. Navigation coverage cannot certify engineering work."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from nexa_code.config import load_config
from nexa_code.evidence import result_size, verified_blob
from nexa_code.repository import Revision
from experimental.bootstrap import verify as verify_runtime
from experimental.real import MANIFEST, BASE, checked, coverage, inputs, metrics
from experimental.replay import rpc

FRESH = "3df1610e1bbb8a79c59932b5889eef5bcfda9f7123c66b75f22530694163ff87"
PRIOR = "c272477ed678130425e97b1b9fe9eb44922c7a2fbb8cafe3c05be2750d716202"
HERE = Path(__file__).resolve().parent


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def source():
    import nexa_code

    if Path(nexa_code.__file__).resolve().parent != HERE / ".runtime" / "nexa_code":
        raise ValueError("Use the bootstrapped runtime for release checks")
    verify_runtime(HERE / ".runtime")
    return fingerprint(
        {
            str(p.relative_to(HERE)): hashlib.sha256(p.read_bytes()).hexdigest()
            for folder in (HERE / "navigator", HERE / ".runtime" / "nexa_code")
            for p in sorted(folder.rglob("*.py"))
        }
    )


@contextmanager
def server(seed):
    with subprocess.Popen(
        [sys.executable, "-P", "-B", "-m", "experimental.navigator"],
        env=dict(os.environ, PYTHONHASHSEED=str(seed)),
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:
        try:
            info = rpc(child, "initialize")["serverInfo"]
            yield child, info
        finally:
            child.stdin.close()
    if child.returncode:
        raise RuntimeError("Server exited unsuccessfully")


RESERVE = 2560


def journey(child, sha, question, first_only=False, *, select_reads=None):
    """Unhinted discovery, alternate source lookup, guide and one reserved read."""
    responses = {}
    timings = {}
    remaining = 8192
    sid = None

    def call(stage, name, columns, coverage=None, **args):
        nonlocal remaining, sid
        if sid:
            args["session"] = sid
        start = time.monotonic()
        data = rpc(child, "tools/call", name=name, arguments=args)["structuredContent"]
        timings[stage] = 1000 * (time.monotonic() - start)
        size = result_size(data)
        if size > args.get("budget", remaining) or size > remaining:
            raise ValueError("Budget exceeded")
        remaining -= size
        if name != "inspect" and remaining < RESERVE:
            raise ValueError("Read reserve spent")
        actual = data.pop("session")
        if (
            not actual
            or (sid and actual != sid)
            or (data["repo"], data["sha"], data["scope"], data["operation"])
            != ("nexa", sha, "", name)
        ):
            raise ValueError("Source or session changed")
        sid = actual
        allowed = {
            "repo",
            "sha",
            "scope",
            "operation",
            "items",
            "omitted",
            "next_offset",
            "columns",
        }
        if coverage:
            allowed.update(("coverage", "truncated"))
        if stage == "guide":
            allowed.add("files")
        if stage == "inspect":
            allowed.add("omitted_indices")
        if (
            data.keys() - allowed
            or data.get("coverage") != coverage
            or data["columns"] != columns
        ):
            raise ValueError("Unexpected claim or response schema")
        responses[stage] = data
        return data["items"]

    base = ["path", "ref", "start", "end", "name"]
    rows = call(
        "discover",
        "discover",
        base + ["line", "preview", "match"],
        repo="nexa",
        sha=sha,
        question=question,
        budget=4096,
        limit=8,
        compact=True,
        reserve_bytes=RESERVE,
    )
    first = []
    for path, ref, a, b, name, line, preview, match in rows:
        if match not in ("symbol", "definition", "text"):
            raise ValueError("Unexpected preview type")
        first.append(
            dict(
                path=path,
                ref=ref,
                span=[a, b],
                name=name,
                line=line,
                preview=preview,
                match=match,
            )
        )
    items = first.copy()
    passages = []
    reads = []
    if not first_only:
        if remaining >= RESERVE + 384:
            addresses = call(
                "passages",
                "discover",
                base + ["text"],
                "source_only",
                question=question,
                passages=True,
                compact=True,
            )
            for path, ref, a, b, name, text in addresses:
                if text is not None:
                    raise ValueError("Unexpected body")
                passages.append(dict(path=path, ref=ref, span=[a, b], name=name))
            items.extend(passages)
        if first and remaining >= RESERVE + 384:
            directory = call(
                "guide",
                "follow",
                ["file", "ref", "start", "end", "name"],
                "candidate_ranges_only",
                direction="guide",
                refs=[x["ref"] for x in first],
            )
            paths = responses["guide"]["files"]
            for i, ref, a, b, name in directory:
                if type(i) is not int or not -len(paths) <= i < len(first):
                    raise ValueError("Invalid file reference")
                path = first[i]["path"] if i >= 0 else paths[-1 - i]
                items.append(dict(path=path, ref=ref, span=[a, b], name=name))
        if select_reads is None:
            selected = [
                dict(ref=x["ref"], start=x["span"][0], end=x["span"][1])
                for x in passages[:16]
            ]
            if not selected and first:
                x = first[0]
                selected = [
                    dict(
                        ref=x["ref"],
                        start=max(x["span"][0], x["line"] - 4),
                        end=min(x["span"][1], x["line"] + 8),
                    )
                ]
        else:
            selected = select_reads(items)
        if selected:
            lookup = {x["ref"]: x for x in items}
            returned = call(
                "inspect",
                "inspect",
                ["input", "start", "end", "text", "encoding"],
                refs=selected,
                compact=True,
            )
            result = responses["inspect"]
            omitted = result.get("omitted_indices", [])
            if [selected[i]["ref"] for i in omitted] != result["omitted"]:
                raise ValueError("Omission mismatch")
            expected = [
                i
                for i in range(result.get("next_offset", len(selected)))
                if i not in omitted
            ]
            for index, (i, a, b, text, encoding) in zip(
                expected, returned, strict=True
            ):
                req = selected[index]
                x = lookup[req["ref"]]
                if (i, a, b) != (index, req["start"], req["end"]) or encoding not in (
                    "utf-8",
                    "latin-1",
                ):
                    raise ValueError("Wrong read")
                reads.append(
                    dict(path=x["path"], span=[a, b], text=text, encoding=encoding)
                )
    timings["total"] = sum(timings.values())
    return (
        responses,
        dict(items=items, first=first, reads=reads),
        timings,
        8192 - remaining,
    )


def verify(reader, entries, items):
    paths = {}
    for x in items:
        path = x["path"]
        if path not in paths:
            paths[path] = verified_blob(reader, entries[path]).split(b"\n")
        lines = paths[path]
        a, b = x["span"]
        if not 1 <= a <= b <= len(lines) - (not lines[-1]):
            raise ValueError("Invalid Git range")
        if "text" in x and b"\n".join(lines[a - 1 : b]) != x["text"].encode(
            x["encoding"]
        ):
            raise ValueError("Source bytes differ")
        if "preview" in x and (
            not a <= x["line"] <= b
            or x["preview"] != lines[x["line"] - 1].decode("utf8", "replace")[:144]
        ):
            raise ValueError("Bad preview")


def pace(start):
    time.sleep(max(0.04, 3 * (time.monotonic() - start)))


def cold(sha, questions, expected):
    samples = {"initialize": [], "first_request": [], "launch_to_candidates": []}
    for i in range(10):
        c = questions[i * 39]
        start = time.monotonic()
        with server(i + 10) as (child, _):
            ready = time.monotonic()
            response, _, times, _ = journey(child, sha, c["question"], True)
            end = time.monotonic()
            if response["discover"] != expected[c["id"]]:
                raise ValueError("Cold discovery changed")
        samples["initialize"].append(1000 * (ready - start))
        samples["first_request"].append(times["discover"])
        samples["launch_to_candidates"].append(1000 * (end - start))
        pace(start)
    return {k: metrics(v) for k, v in samples.items()}


def history(root):
    sha, cases, before = inputs(root)
    questions = sorted(cases, key=lambda c: c["id"])
    rev = Revision(load_config(), "nexa", sha)
    entries = {e.path: e for e in rev.entries()}
    report = dict(
        source=source(),
        sha=sha,
        manifest=MANIFEST,
        baseline=BASE,
        prior_discovery=PRIOR,
        questions=len(cases),
        adversarial=sum(c["split"] == "adversarial" for c in cases),
        budget=8192,
        runs=[],
        changed=0,
    )
    first = {}
    expanded = {}
    ordered = {}
    compact = {}
    reads = {}
    # Verify the full original first page under its original settings separately.
    with server(42) as (child, _):
        for c in questions:
            start = time.monotonic()
            out = rpc(
                child,
                "tools/call",
                name="discover",
                arguments=dict(
                    repo="nexa", sha=sha, question=c["question"], budget=4096, limit=8
                ),
            )["structuredContent"]
            if result_size(out) > 4096:
                raise ValueError("Oversized original page")
            out.pop("session")
            first[c["id"]] = out
            pace(start)
    if fingerprint(first) != PRIOR:
        raise ValueError("Original discovery changed")
    print("Verified original discovery digest", file=sys.stderr, flush=True)
    for seed in (1, 2):
        samples = {}
        sizes = []
        with rev.reader() as reader, server(seed) as (child, info):
            report["server"] = info
            for i, c in enumerate(questions):
                start = time.monotonic()
                data, full, times, size = journey(child, sha, c["question"])
                sizes.append(size)
                key = c["id"]
                if seed == 1:
                    verify(reader, entries, full["items"] + full["reads"])
                    if [
                        {
                            k: v
                            for k, v in x.items()
                            if k not in ("calls", "call_count", "coverage")
                        }
                        for x in first[key]["items"]
                    ] != full["first"]:
                        raise ValueError("Compact discovery changed ranked previews")
                    compact[key] = data["discover"]
                    reads[key] = dict(items=full["reads"])
                    expanded[key] = full
                    ordered[key] = fingerprint(data)
                else:
                    report["changed"] += int(ordered[key] != fingerprint(data))
                if i:
                    for stage, ms in times.items():
                        samples.setdefault(stage, []).append(ms)
                if (i + 1) % 100 == 0:
                    print(
                        "pass",
                        seed,
                        i + 1,
                        metrics(samples["discover"]),
                        file=sys.stderr,
                        flush=True,
                    )
                pace(start)
        report["runs"].append(
            dict(
                seed=seed,
                max_bytes=max(sizes),
                warm={k: metrics(v) for k, v in samples.items()},
            )
        )
    report["ordered_results_sha256"] = fingerprint(first)
    report["workflow_sha256"] = fingerprint(ordered)
    report["previews_checked"] = sum(len(v["items"]) for v in first.values())
    report["ranges_checked"] = sum(len(v["items"]) for v in expanded.values())
    report["discovery"] = coverage(cases, before, first)
    report["navigation"] = coverage(cases, before, expanded)
    report["inspected"] = coverage(cases, before, reads)
    report["cold"] = cold(sha, questions, compact)
    if report["source"] != source():
        raise ValueError("Source changed during replay")
    return report


FRESH_BASE = "236c81f1b2c07d49e423ce1733bf3a380b068d7e1083c1a0894c1e691d5bb29d"


def anchor_counts(spec, rows, results):
    """Mechanical range comparison only. No behavioral or relevance labels."""
    matched = set()
    for i, (row, items) in enumerate(zip(rows, results, strict=True), 1):
        required = set()
        for anchor in row[0].split():
            path = spec["files"][anchor[0]]["path"]
            lo, hi = map(int, anchor[1:].split("-"))
            required.update((path, n) for n in range(lo, hi + 1))
        if required and all(
            any(x["path"] == p and x["span"][0] <= n <= x["span"][1] for x in items)
            for p, n in required
        ):
            matched.add(i)
    return dict(
        all=len(matched),
        multi=len(matched.intersection(spec["multi"])),
        cross_module=len(matched.intersection(spec["cross_module"])),
    )


def holdout(root, report):
    folder = root / "context-quality/evaluation/fresh_v3"
    spec = json.loads(checked(folder / "manifest.json", FRESH))
    for name, digest in spec["checksums"].items():
        checked(folder / name, digest)
    baseline = json.loads(checked(folder / "baseline.json", FRESH_BASE))
    rows = [
        line.split("\t") for line in (folder / "cases.tsv").read_text().splitlines()
    ]
    if (
        len(rows),
        spec["sha"],
        spec["repo"],
        spec["max_bytes"],
        baseline["manifest"],
    ) != (40, report["sha"], "nexa", 8192, FRESH):
        raise ValueError("Holdout mismatch")
    rev = Revision(load_config(), "nexa", spec["sha"])
    entries = {e.path: e for e in rev.entries()}
    if any(entries[f["path"]].oid != f["blob"] for f in spec["files"].values()):
        raise ValueError("Changed reference blob")
    previous = []
    for i, row in enumerate(baseline["records"], 1):
        if row["id"] != i or row["size"] > 8192 or row["version"] != "0.5.7":
            raise ValueError("Invalid baseline")
        old = []
        for hit in row["excerpts"]:
            if entries[hit["path"]].oid != hit["blob"]:
                raise ValueError("Changed baseline blob")
            old.append(
                dict(path=hit["path"], span=[hit["start_line"], hit["end_line"]])
            )
        previous.append(old)
    first, expanded, ordered, read = [], [], [], []
    discovery, workflow = [], []
    with rev.reader() as reader, server(3) as (child, info):
        if report["server"] != info:
            raise ValueError("Unexpected holdout server")
        # Match the historical setup workload. No prompts or labels go into the catalog.
        for question in (
            "How does the runtime receipt store prevent simultaneous updates to a run?",
            "Show the definitions of the registered training workflows.",
        ):
            start = time.monotonic()
            journey(child, rev.sha, question, True)
            pace(start)
        for _, question, _ in rows:
            start = time.monotonic()
            data, full, times, _ = journey(child, rev.sha, question)
            verify(reader, entries, full["items"] + full["reads"])
            ordered.append(fingerprint(data))
            first.append(full["first"])
            read.append(full["reads"])
            expanded.append(full["items"])
            discovery.append(times["discover"])
            workflow.append(times["total"])
            pace(start)
    return dict(
        manifest=FRESH,
        baseline=FRESH_BASE,
        workflow_sha256=fingerprint(ordered),
        count=dict(
            all=len(rows),
            multi=len(spec["multi"]),
            cross_module=len(spec["cross_module"]),
        ),
        baseline_excerpt_anchors=anchor_counts(spec, rows, previous),
        discovery_span_anchors=anchor_counts(spec, rows, first),
        navigation_span_anchors=anchor_counts(spec, rows, expanded),
        inspected_anchors=anchor_counts(spec, rows, read),
        discovery=metrics(discovery),
        total=metrics(workflow),
    )


def screens(report, fresh):
    """Necessary machine checks. Passing does not authorize a release."""
    warm = [r["warm"]["discover"] for r in report["runs"]] + [fresh["discovery"]]
    return dict(
        historical_preservation=report["navigation"]["unreachable_lines"] == 0,
        prior_discovery_unchanged=report["ordered_results_sha256"] == PRIOR,
        repeatability=len(report["runs"]) == 2 and report["changed"] == 0,
        adversarial_candidate_only=report["adversarial"] == 100,
        discovery_median=all(x["median_ms"] <= 50 for x in warm),
        discovery_p95=all(x["p95_ms"] <= 100 for x in warm),
        cold_request_p95=report["cold"]["first_request"]["p95_ms"] <= 100,
    )


def qualify(root, report):
    if source() != report["source"] or (report["manifest"], report["baseline"]) != (
        MANIFEST,
        BASE,
    ):
        raise ValueError("Stale history")
    fresh = holdout(root, report)
    if source() != report["source"]:
        raise ValueError("Source changed during capture")
    checks = screens(report, fresh)
    return dict(
        status="blocked" if not all(checks.values()) else "requires_review",
        machine_checks=checks,
        pending=[
            "Independent end-to-end citation precision and behavioral review against 0.5.7",
            "Current-build repeated three-way verified engineering comparison",
        ],
        historical=report,
        holdout=fresh,
    )


if __name__ == "__main__":
    archive = Path(sys.argv[1])
    result = qualify(archive, history(archive))
    print(json.dumps(result, indent=2))
    sys.exit(1 if result["status"] == "blocked" else 2)
