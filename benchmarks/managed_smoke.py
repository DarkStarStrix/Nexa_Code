"""Paired first-turn diagnostic on the exposed smoke cases. No model or grading calls."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time

from experimental.local_storage import active_root, check_index, check_path
from .inputs import digest, dump, load, read, verified
from .metrics import CAPS, COHORTS, evidence, quantile, require
from .replay import cases, source
from .runner import MANAGED_VERSIONS, check_pin, server, wire
from .store import output, restore, save

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = {"stable": "0.6.1", "managed": MANAGED_VERSIONS[-1]}


def _build(root):
    folder = check_path(root / "experimental")
    runtime = check_path(folder / ".runtime-pin")
    require((runtime / "nexa_code/_version.py").is_file(), "Missing pinned runtime")
    files = [
        folder / "serve",
        folder / "run",
        *folder.glob("*.py"),
        *check_path(folder / "navigator").rglob("*.py"),
        *runtime.rglob("*.py"),
    ]
    return {str(p): digest(p) for p in files}


def _inputs(path, profile, roots):
    """Only the selected case inputs are needed, never historical responses."""
    require(read(path) == profile, "Profile changed")
    ref = verified(
        Path(profile["reference"]),
        ["repos.json"]
        + [f"{g}/{name}" for g in COHORTS for name in ("questions.json", "keys.json")],
    )
    choices = verified(
        Path(profile["choices"]),
        [
            f"{g}/{name}"
            for g in COHORTS
            for name in ("questions.json", "reviewed.jsonl")
        ],
    )
    for g in COHORTS:
        name = f"{g}/questions.json"
        require(ref[name] == choices[name], "Different replay questions")
    files = {path, Path(profile["git"])}
    for opts in profile["repos"].values():
        files.add(Path(opts["config"]))
        for key in ("index", "catalog", "ranking"):
            if not opts.get(key):
                continue
            db = check_index(Path(opts[key]))
            files.add(db)
            for suffix in ("-wal", "-journal"):
                side = check_path(Path(str(db) + suffix))
                if side.exists() and side.stat().st_size:
                    require(key == "index" and suffix == "-wal", "Unfrozen database")
                    files.add(side)
    files.update(
        ROOT / "benchmarks" / f"{name}.py"
        for name in ("managed_smoke", "runner", "replay", "metrics", "inputs", "store")
    )
    return dict(
        versions=VERSIONS,
        python=sys.version,
        reference=ref,
        choices=choices,
        builds={arm: _build(root) for arm, root in roots.items()},
        files={str(p): digest(p) for p in files},
    )


def _first(call, arm, question, repo, sha, cap):
    args = dict(question=question, repo=repo, sha=sha, max_bytes=cap, context=[])
    if arm == "stable":
        page, elapsed = call("discover", read="seed", **args)
        require(page["read"] == "seed", "Expected directed discovery")
    else:
        page, elapsed = call("investigate", **args)
        require(
            page["state"] in ("ready", "partial") and "resume" not in page,
            "Expected a prepared navigation snapshot",
        )
    check_pin(page, repo, sha)
    size = len(wire(page))
    require(
        page.get("session") and size <= cap, "Invalid first response or byte charge"
    )
    # Retain the complete byte charge but no live session handles.
    return dict(
        page={k: v for k, v in page.items() if k != "session"}, ms=elapsed, bytes=size
    )


def _grade(profile, repo, page, key):
    opts = profile["repos"][repo]

    def lines(path):
        return source(profile["git"], opts["root"], opts["sha"], path)

    for path, n, text in key["pins"]:
        require(
            n > 0 and lines(path)[n - 1].decode() == text,
            "Reference pin differs from Git",
        )
    for i, (path, first, last, text) in enumerate(page["items"]):
        data = lines(path)
        codec = page.get("encodings", {}).get(str(i), "utf-8")
        require(
            1 <= first <= last <= len(data)
            and b"\n".join(data[first - 1 : last]).decode(codec) == text,
            "Returned source differs from Git",
        )
    return evidence(page["items"], key)


def _summarize(rows, cap):
    part = [r for r in rows if r["cap"] == cap]
    require(len(part) == 9, "Incomplete paired panel")
    summary = dict(cap=cap, cases=len(part), pins=sum(r["pins"] for r in part))
    for arm in VERSIONS:
        results = [r[arm] for r in part]
        times = [r["ms"] for r in results]
        summary[arm] = dict(
            hits=sum(len(r["grade"]["hits"]) for r in results),
            complete=sum(r["grade"]["complete"] for r in results),
            median_ms=median(times),
            p95_ms=quantile(times),
            total_bytes=sum(r["bytes"] for r in results),
        )
    for name, left, right in (
        ("lost", "stable", "managed"),
        ("gained", "managed", "stable"),
    ):
        counts = [
            len(set(r[left]["grade"]["hits"]) - set(r[right]["grade"]["hits"]))
            for r in part
        ]
        summary[name] = dict(pins=sum(counts), cases=sum(bool(n) for n in counts))
    return summary


def run(path, stable):
    path = check_path(path)
    roots = dict(stable=check_path(stable), managed=ROOT)
    require(roots["stable"] != ROOT, "Expected separate stable and candidate builds")
    opts = read(path)
    check_path(Path(opts["git"]))
    for repo in opts["repos"].values():
        check_path(Path(repo["root"]))
    profile = load(path)
    require(opts == profile, "Profile changed")
    before = _inputs(path, profile, roots)
    jobs = cases(profile, True)
    require(
        Counter((a["repo"], cap) for (_, _, cap), (_, a) in jobs.items())
        == {(repo, cap): 3 for repo in profile["repos"] for cap in CAPS},
        "Expected three paired questions per project and budget",
    )
    folder = output(Path(tempfile.mkdtemp(dir=active_root(), prefix="managed-smoke-")))
    rows = {}
    for i, repo in enumerate(sorted(profile["repos"])):
        sha = profile["repos"][repo]["sha"]
        # Alternate launch order between projects to limit systematic cache bias.
        for arm in reversed(VERSIONS) if i % 2 else VERSIONS:
            spec = dict(profile, candidate=str(roots[arm]), version=VERSIONS[arm])
            with server(spec, repo, output(folder / f"context-{arm}-{repo}")) as call:
                for tag, (question, choice) in jobs.items():
                    if choice["repo"] != repo:
                        continue
                    group, key, cap = tag
                    row = rows.setdefault(
                        tag, dict(group=group, key=key, cap=cap, repo=repo, sha=sha)
                    )
                    row[arm] = _first(call, arm, question, repo, sha, cap)
                    time.sleep(0.15)
    for row in rows.values():
        key = read(Path(profile["reference"]) / row["group"] / "keys.json")[row["key"]]
        row["pins"] = len(key["pins"])
        for arm in VERSIONS:
            result = row[arm]
            result["grade"] = _grade(profile, row["repo"], result["page"], key)
    after = _inputs(path, profile, roots)
    require(before == after, "Inputs changed during measurement")
    receipt = output(folder / "receipt.gz")
    report = dict(
        stage="exposed first-turn diagnostic",
        model_calls=0,
        versions=VERSIONS,
        receipt=str(receipt),
        results=[_summarize(rows.values(), cap) for cap in CAPS],
    )
    record = dict(
        report=report,
        inputs=before,
        rows=list(rows.values()),
        after_sha256=hashlib.sha256(dump(after).encode()).hexdigest(),
    )
    save(receipt, record)
    require(dump(restore(receipt)) == dump(record), "Receipt mismatch")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--stable", type=Path, required=True)
    args = parser.parse_args()
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    try:
        print(json.dumps(run(args.profile, args.stable), indent=2))
        return 0
    except (
        OSError,
        ValueError,
        LookupError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"Invalid smoke diagnostic: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
