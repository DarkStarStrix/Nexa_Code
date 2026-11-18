"""On-demand, deterministic search/read replay on historical Nexa snapshots.

Run with the installed package: python evaluation/replay.py /path/to/Nexa_compute
"""

import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

from lab_memory_mcp.config import LabMemoryConfig, RegistrySource
from nexa_code import build_index, read_code, retrieve_context
from nexa_code.repository import Revision

BASE = "c6151c41d34043648872a358b303cf7ea5a048d9"
OLD = "d37c6ed35d13edca2afbb74270504c576500ca56"
BROKER = "nexa_compute/workflows/control_plane.py"
TRAIN = "nexa_train/core/training/"
# Evidence line labels were selected from the pre-fix Git blobs. The Git arm
# gets a manually chosen search literal, never a gold path or line number.
CASES = [
    (
        BASE,
        "Where can a stale worker release a GPU reservation?",
        "release",
        "",
        [(BROKER, 269), ("tests/workflows/test_control_plane_expansion.py", 58)],
    ),
    (
        BASE,
        "How are expired allocation leases filtered during load?",
        "expires_at",
        "nexa_compute/workflows",
        [(BROKER, 217)],
    ),
    (
        BASE,
        "How does checkpoint recovery restore model weights from the saved trainer payload?",
        "model_state",
        "nexa_train",
        [(TRAIN + "trainer.py", 291)],
    ),
    (
        BASE,
        "When does CheckpointSaver change its best score on validation?",
        "best_score",
        "",
        [(TRAIN + "callbacks.py", 151), ("tests/training/test_training_units.py", 167)],
    ),
    (
        BASE,
        "How is a failed distributed launch handled?",
        "distributed_launch_failed",
        "nexa_train",
        [(TRAIN + "distributed.py", 85)],
    ),
    (
        BASE,
        "How are launcher backend overrides applied to configuration?",
        "override",
        "nexa_train",
        [("nexa_train/launcher.py", 65)],
    ),
    (
        BASE,
        "Where does the Unsloth parser apply backend params to default arguments?",
        "parse_args",
        "nexa_train/backends",
        [("nexa_train/backends/unsloth.py", 254)],
    ),
    (
        OLD,
        "When does gradient accumulation perform an optimizer step?",
        "accumulation_steps",
        "nexa_train",
        [(TRAIN + "trainer.py", 161)],
    ),
    (
        OLD,
        "How does the KS statistic advance its two empirical distributions?",
        "ecdf",
        "rust/nexa_stats",
        [("rust/nexa_stats/src/tests.rs", 18)],
    ),
    (BASE, "NexaAbsentSignature55719", "NexaAbsentSignature55719", "nexa_train", []),
]
LIMIT = 8


# Same maximum number of locations, 12-line windows and 600 excerpt bytes per location.
def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def direct(root, sha, seed, scope, allowed):
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "grep",
            "--no-color",
            "--no-textconv",
            "-I",
            "-n",
            "-z",
            "-F",
            "-e",
            seed,
            sha,
            "--",
            *([scope] if scope else []),
        ],
        stdout=subprocess.PIPE,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError("git grep failed")
    data = proc.stdout
    pos = 0
    hits = []
    while pos < len(data) and len(hits) < LIMIT:
        end = data.index(b"\0", pos)
        path = os.fsdecode(data[pos:end]).removeprefix(sha + ":")
        number_end = data.index(b"\0", end + 1)
        line = int(data[end + 1 : number_end])
        pos = data.index(b"\n", number_end + 1) + 1
        if path in allowed:
            hits.append((path, line))
    return hits


def replay(config, root, case, arm, allowed):
    sha, question, seed, scope, gold = case
    started = time.perf_counter()
    if arm == "ranked":
        response = retrieve_context(config, "nexa", sha, question, scope, LIMIT)
        assert response["sha"] == sha and response["scope"] == scope
        hits = [(r["path"], r["start_line"]) for r in response["matches"]]
    else:
        hits = direct(root, sha, seed, scope, allowed)
    latency = (time.perf_counter() - started) * 1000
    elapsed = latency
    first = calls = None
    seen = set()
    irrelevant = 0
    for index, (path, anchor) in enumerate(hits, 1):
        assert path in allowed and (not scope or path.startswith(scope + "/"))
        lo = max(1, anchor - 3)
        t = time.perf_counter()
        if arm == "ranked":
            result = read_code(config, "nexa", sha, path, lo, lo + 11, scope)
            assert (result["sha"], result["path"], result["start_line"]) == (
                sha,
                path,
                lo,
            )
            excerpt = result["text"].encode()
        else:
            excerpt = b"".join(
                git(root, "show", sha + ":" + path).splitlines(keepends=True)[
                    lo - 1 : lo + 11
                ]
            )
        elapsed += (time.perf_counter() - t) * 1000
        expected = b"".join(
            git(root, "show", sha + ":" + path).splitlines(keepends=True)[
                lo - 1 : lo + 11
            ]
        )
        assert excerpt == expected, (sha, path, lo)
        for n, line in enumerate(excerpt[:600].splitlines(keepends=True), lo):
            if (path, n) in gold:
                seen.add((path, n))
                if first is None:
                    first, calls = elapsed, index + 1
            else:
                irrelevant += len(line)
    return {
        "lookup_ms": latency,
        "first_verified_ms": first,
        "calls_to_first": calls,
        "gold_found": len(seen),
        "required": len(gold),
        "irrelevant_bytes": irrelevant,
        "candidates": len(hits),
        "complete": len(seen) == len(gold) and (bool(gold) or not hits),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    with tempfile.TemporaryDirectory() as tmp:
        root = args.repo.resolve()
        cfg = LabMemoryConfig(
            db_path=Path(tmp) / "unused.sqlite",
            sources=[RegistrySource("nexa", root, kind="repository")],
        )
        times = []
        allowed = {}
        for sha in (OLD, BASE):
            begin = time.perf_counter()
            summary = build_index(cfg, "nexa", sha)
            times.append(
                {"sha": sha, "ms": (time.perf_counter() - begin) * 1000, **summary}
            )
            rev = Revision(cfg, "nexa", sha)
            allowed[sha] = {e.path for e in rev.entries()}
        rows = []
        for rep in range(args.repeats):
            for case in CASES:
                for arm in ("ranked", "git") if rep % 2 == 0 else ("git", "ranked"):
                    rows.append(
                        {
                            "question": case[1],
                            "sha": case[0],
                            "scope": case[3],
                            "arm": arm,
                            "repeat": rep,
                            **replay(cfg, root, case, arm, allowed[case[0]]),
                        }
                    )
        report = {}
        for arm in ["git", "ranked"]:
            hits = [r for r in rows if r["arm"] == arm]
            lat = sorted(r["lookup_ms"] for r in hits)
            first = [
                r["first_verified_ms"]
                for r in hits
                if r["first_verified_ms"] is not None
            ]
            report[arm] = {
                "lookup_p50_ms": statistics.median(lat),
                "lookup_p95_ms": lat[(95 * len(lat) + 99) // 100 - 1],
                "median_first_ms_successes_only": statistics.median(first)
                if first
                else None,
                "gold_found": sum(r["gold_found"] for r in hits if r["repeat"] == 0),
                "required": sum(r["required"] for r in hits if r["repeat"] == 0),
                "complete_tasks": sum(r["complete"] for r in hits if r["repeat"] == 0),
                "irrelevant_excerpt_bytes": sum(
                    r["irrelevant_bytes"] for r in hits if r["repeat"] == 0
                ),
            }
        print(
            json.dumps({"builds": times, "summary": report, "trials": rows}, indent=2)
        )


if __name__ == "__main__":
    main()
