"""Measure source coverage independently of agent answers and grading."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from statistics import mean, median
import subprocess
import sys
import tempfile
from time import perf_counter_ns, sleep

from benchmarks.metrics import quantile, require
from . import fixture, readers

METHODS = ("nexa_code", "git_grep", "grep")
REPEATS = 3


def elapsed(start):
    return round((perf_counter_ns() - start) / 1e6, 3)


def pins(case, source):
    keys = [
        (f"experimental/navigator/{path}", number)
        for path, numbers in case["pins"].items()
        for number in numbers
    ]
    require(keys and len(set(keys)) == len(keys), "Missing or duplicate pin")
    for path, number in keys:
        require(
            type(number) is int
            and 1 <= number <= len(source[path])
            and source[path][number - 1].strip(),
            "Expected a nonblank line inside the public fixture",
        )
    return set(keys)


def score(rows, source, required):
    visible = set()
    for path, first, last, text in rows:
        require(
            path in source
            and type(first) is type(last) is int
            and 1 <= first <= last <= len(source[path])
            and source[path][first - 1 : last] == text.split("\n"),
            "Returned text or position differs from Git",
        )
        visible.update((path, i) for i in range(first, last + 1))
    visible_files = {path for path, _ in visible}
    return dict(
        all_files={path for path, _ in required} <= visible_files,
        hits=len(visible & required),
        complete=required <= visible,
        missing=sorted(required - visible),
        returned_lines=len(visible),
        ranges=[[p, a, b] for p, a, b, _ in rows],
    )


def measure(cases, repo, source, env, servers, *, cap, sha=fixture.SHA, pause=0):
    methods = (*servers, "git_grep", "grep")
    files = tuple(sorted(source))
    results = []
    for case in cases:
        required = pins(case, source)
        results.append(
            dict(
                id=case["id"],
                question=case["question"],
                grep_pattern=case["pattern"],
                required=sorted(required),
                methods={},
            )
        )
    for iteration in range(REPEATS + 1):
        for case, record in zip(cases, results):
            required = set(record["required"])
            for index in range(len(methods)):
                method = methods[(index + iteration) % len(methods)]
                if pause:
                    sleep(pause)
                start = perf_counter_ns()
                if method in servers:
                    raw = servers[method](case["question"])
                    ms = elapsed(start)
                    rows, size, capped = readers.mcp_rows(raw, cap=cap, sha=sha)
                else:
                    raw = readers.grep_request(
                        method, case["pattern"], repo, env, files=files
                    )
                    ms = elapsed(start)
                    rows, size, capped = readers.grep_rows(raw, method, cap=cap)
                observation = dict(
                    **score(rows, source, required),
                    bytes=size,
                    truncated=capped,
                )
                if method not in servers:
                    # Grep has already emitted full stdout. Inspect it after the clock
                    # stops to distinguish a missed match from a clipped match.
                    observation["raw_hits"] = observation["hits"]
                    if capped:
                        full, _, _ = readers.grep_rows(raw, method, cap=len(raw))
                        observation["raw_hits"] = score(full, source, required)["hits"]
                    observation["raw_bytes"] = len(raw)
                if iteration == 0:
                    record["methods"][method] = dict(result=observation, times_ms=[])
                else:
                    prior = record["methods"][method]
                    require(
                        prior["result"] == observation,
                        f"Unstable {method} on {case['id']}",
                    )
                    prior["times_ms"].append(ms)
    return results


def summarize(results, method):
    cells = [row["methods"][method] for row in results]
    times = [ms for cell in cells for ms in cell["times_ms"]]
    return dict(
        calls=len(times),
        hits=sum(cell["result"]["hits"] for cell in cells),
        complete=sum(cell["result"]["complete"] for cell in cells),
        all_files=sum(cell["result"]["all_files"] for cell in cells),
        mean_bytes=round(mean(cell["result"]["bytes"] for cell in cells), 1),
        median_ms=round(median(times), 3),
        p95_ms=quantile(times),
    )


def bootstrap(root, directory, env):
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(root / "experimental/bootstrap.py"),
        ],
        cwd=directory,
        env=env,
        check=True,
        timeout=60,
        stdout=sys.stderr,
    )


def benchmark(*, terms=False, cap=readers.CAP):
    raw = Path(__file__).with_name("cases.json").read_bytes().replace(b"\r\n", b"\n")
    cases = json.loads(raw)
    require(len(cases) == len({c["id"] for c in cases}) == 8, "Unexpected casebook")
    if terms:
        for case in cases:
            case["pattern"] = readers.question_pattern(case["question"])
    with tempfile.TemporaryDirectory(prefix="nexa-public-") as tmp:
        directory = Path(tmp).resolve()
        env = fixture.environment(directory)
        setup = {}
        start = perf_counter_ns()
        bootstrap(fixture.ROOT, directory, env)
        setup["bootstrap"] = elapsed(start)
        start = perf_counter_ns()
        repo, source = fixture.build(directory, env)
        setup["fixture"] = elapsed(start)
        start = perf_counter_ns()
        command = readers.prepare(directory, repo, env)
        setup["index"] = elapsed(start)
        start = perf_counter_ns()
        with readers.managed(command, repo, env, cap=cap) as ask:
            setup["startup"] = elapsed(start)
            results = measure(cases, repo, source, env, {"nexa_code": ask}, cap=cap)
        fixture.verify(repo, env)
    return dict(
        schema=1,
        version=readers.VERSION,
        grep_input="question_terms" if terms else "published_patterns",
        fixture_sha=fixture.SHA,
        casebook_sha256=sha256(raw).hexdigest(),
        platform=platform.system(),
        python=platform.python_version(),
        file_count=len(source),
        line_count=sum(map(len, source.values())),
        case_count=len(results),
        pin_count=sum(len(r["required"]) for r in results),
        cap_bytes=cap,
        repeats=REPEATS,
        setup_ms=setup,
        summary={method: summarize(results, method) for method in METHODS},
        cases=results,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", action="store_true", help="Include per-case observations"
    )
    parser.add_argument(
        "--terms",
        action="store_true",
        help="Use words of length 4+ from each question instead of hand-written grep patterns",
    )
    parser.add_argument(
        "--kib",
        type=int,
        default=8,
        choices=(8, 16),
        help="Visible KiB per request for every method (default 8, server default 16)",
    )
    opts = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Use Python 3.11 or newer with SQLite FTS5")
    os.umask(0o077)
    try:
        report = benchmark(terms=opts.terms, cap=opts.kib * 1024)
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:
        sys.exit(f"Benchmark failed: {exc}")
    if opts.json:
        print(json.dumps(report, indent=2))
        return
    print(
        f"Nexa_Code {report['version']} · {report['file_count']} files · {report['fixture_sha']}"
    )
    print(
        f"One request per question, {report['cap_bytes']} bytes, {REPEATS} timed passes"
    )
    print(f"Grep input   {report['grep_input']}")
    print(
        "Method       Lines   All files  Complete    Mean bytes    Median ms    p95 ms"
    )
    for method, row in report["summary"].items():
        print(
            f"{method:<12} {row['hits']:2}/{report['pin_count']:<3}    "
            f"{row['all_files']}/{report['case_count']}        "
            f"{row['complete']}/{report['case_count']}  {row['mean_bytes']:11.1f}  "
            f"{row['median_ms']:11.2f}  {row['p95_ms']:8.2f}"
        )
    print(
        "Setup (ms)  "
        + "  ".join(f"{k} {v:.1f}" for k, v in report["setup_ms"].items())
    )
    print(
        "Public fixture retrieval only. Use --json for every observed range and timing."
    )


if __name__ == "__main__":
    main()
