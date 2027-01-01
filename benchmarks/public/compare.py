"""Compare two local MCP builds and two grep commands on one pinned public tree."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from statistics import median
import tempfile
from time import perf_counter_ns

from benchmarks.metrics import quantile, require
from . import fixture, readers
from .__main__ import REPEATS, bootstrap, elapsed, measure, summarize

STABLE = "0.6.3"
PAUSE = 0.025
SHAS = {
    "original": fixture.SHA,
    "transfer": "0c768a3b0b17870ae00b795a2b7ec3662018d654",
    "fresh": "6111096913b583448a43f49a7dc3ffd2735fb778",
}


def snapshot(stable, suite):
    if suite == "original":
        return fixture.FILES, "Public source retrieval fixture"
    if suite == "transfer":
        modules = set(fixture.MODULES).union(
            "managed_read directed managed session search flow connected discovery "
            "managed_links change_review declarations passages".split()
        )
        files = sorted(f"experimental/navigator/{name}.py" for name in modules)
        require(len(files) == 23, "Unexpected transfer fixture")
    else:
        files = sorted(
            str(p.relative_to(stable))
            for p in (stable / "experimental/navigator").glob("*.py")
            if p.is_file() and not p.is_symlink()
        )
        require(len(files) == 48, "Unexpected fresh fixture")
    return files, f"Public source {suite} fixture"


def load_panel(panel, patterns):
    raw = panel.read_bytes()
    cases = json.loads(raw)
    require(isinstance(cases, list) and cases, "Expected a nonempty JSON array")
    hashes = dict(panel_sha256=sha256(raw).hexdigest())
    overrides = {}
    if patterns is not None:
        raw = patterns.read_bytes()
        hashes["patterns_sha256"] = sha256(raw).hexdigest()
        overrides = json.loads(raw)
        require(isinstance(overrides, dict), "Expected an ID to pattern mapping")
    ids = set()
    for case in cases:
        require(isinstance(case, dict), "Expected a case object")
        for key in ("id", "question"):
            require(
                isinstance(case.get(key), str) and case[key].strip(), f"Invalid {key}"
            )
        name = case["id"]
        require(name not in ids, f"Duplicate case {name}")
        ids.add(name)
        require(
            isinstance(case.get("pins"), dict)
            and all(isinstance(ns, list) and ns for ns in case["pins"].values()),
            f"Invalid pins for {name}",
        )
        if name in overrides:
            case["pattern"] = overrides[name]
        elif "pattern" not in case:
            case["pattern"] = readers.question_pattern(case["question"])
        require(
            isinstance(case["pattern"], str) and case["pattern"].strip(),
            f"Invalid pattern for {name}",
        )
    require(overrides.keys() <= ids, "Unknown case in pattern overrides")
    return cases, hashes


def delivered(record, method):
    return {
        (path, line)
        for path, first, last in record["methods"][method]["result"]["ranges"]
        for line in range(first, last + 1)
    }


def changes(results):
    for record in results:
        baseline = delivered(record, "stable")
        candidate = delivered(record, "candidate")
        required = set(record["required"])
        lost, gained = baseline - candidate, candidate - baseline
        record["delta"] = dict(
            lost_lines=sorted(lost),
            gained_lines=sorted(gained),
            lost_pins=sorted(lost & required),
            gained_pins=sorted(gained & required),
        )
    return {
        key: sum(len(row["delta"][key]) for row in results)
        for key in results[0]["delta"]
    }


def summary(results, method):
    cells = [r["methods"][method]["result"] for r in results]
    sizes = [cell["bytes"] for cell in cells]
    return dict(
        **summarize(results, method),
        median_bytes=median(sizes),
        p95_bytes=quantile(sizes),
        returned_lines=sum(cell["returned_lines"] for cell in cells),
        truncated=sum(cell["truncated"] for cell in cells),
    )


def compare(stable, suite, panel, patterns=None, cap=readers.CAP):
    stable = stable.resolve(strict=True)
    cases, hashes = load_panel(panel, patterns)
    files, message = snapshot(stable, suite)
    sha = SHAS[suite]
    setup = {}
    with tempfile.TemporaryDirectory(prefix="nexa-compare-") as tmp:
        directory = Path(tmp).resolve()
        env = fixture.environment(directory)
        start = perf_counter_ns()
        for root in (stable, fixture.ROOT):
            bootstrap(root, directory, env)
        setup["bootstrap"] = elapsed(start)
        start = perf_counter_ns()
        repo, source = fixture.build(
            directory, env, root=stable, files=files, sha=sha, message=message
        )
        setup["fixture"] = elapsed(start)
        start = perf_counter_ns()
        command = readers.prepare(
            directory, repo, env, root=stable, sha=sha, files=files
        )
        setup["index"] = elapsed(start)
        candidate = [*readers.launcher(directory, fixture.ROOT), "serve"]
        start = perf_counter_ns()
        with (
            readers.managed(command, repo, env, cap=cap, version=STABLE) as control,
            readers.managed(candidate, repo, env, cap=cap) as trial,
        ):
            setup["startup"] = elapsed(start)
            results = measure(
                cases,
                repo,
                source,
                env,
                {"stable": control, "candidate": trial},
                sha=sha,
                cap=cap,
                pause=PAUSE,
            )
        fixture.verify(repo, env, sha=sha)
    return dict(
        schema=1,
        suite=suite,
        fixture_sha=sha,
        **hashes,
        versions=dict(stable=STABLE, candidate=readers.VERSION),
        platform=platform.system(),
        python=platform.python_version(),
        file_count=len(files),
        line_count=sum(map(len, source.values())),
        case_count=len(results),
        pin_count=sum(len(r["required"]) for r in results),
        cap_bytes=cap,
        repeats=REPEATS,
        pause_ms=PAUSE * 1000,
        setup_ms=setup,
        summary={method: summary(results, method) for method in results[0]["methods"]},
        delta=changes(results),
        cases=results,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stable", type=Path, required=True)
    parser.add_argument("--suite", choices=SHAS, required=True)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--patterns", type=Path)
    parser.add_argument("--cap", type=int, choices=(8192, 16384), default=readers.CAP)
    os.umask(0o077)
    print(json.dumps(compare(**vars(parser.parse_args()))))


if __name__ == "__main__":
    main()
