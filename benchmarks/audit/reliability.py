"""Serial prepared-server controls. No model, answer keys or autonomous decisions."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import time

from experimental.local_storage import active_root, local_only
from benchmarks.inputs import digest, dump, fingerprint, load, read
from benchmarks.metrics import COHORTS, quantile, require
from benchmarks.replay import source
from benchmarks.runner import MANAGED_VERSIONS, server, wire
from benchmarks.store import output, restore, save

CAP = 16384
RELATIONS = ("callers", "callees", "test")
REQUIRED = ["observable effect"]


def panel(profile):
    jobs = {repo: [] for repo in profile["repos"]}
    for group in COHORTS:
        questions = read(Path(profile["reference"]) / group / "questions.json")
        require(len(questions) == 60, "Question count changed")
        for key, row in sorted(questions.items()):
            jobs[row["repo"]].append((group, key, row["question"]))
    require(all(len(rows) == 100 for rows in jobs.values()), "Unbalanced panel")
    return jobs


def anchor(items):
    # Exercise a real selectable location. This policy does not know the desired answer.
    first_python = None
    for index, (path, first, _, text) in enumerate(items):
        if not path.endswith(".py"):
            continue
        if first_python is None:
            first_python = (index, first)
        for line, value in enumerate(text.split("\n"), first):
            if value.lstrip().startswith(("def ", "async def ")):
                return index, line
    return first_python


def check_page(page, seen, git_lines):
    require(
        page["state"] in ("ready", "partial") and "resume" not in page,
        "Unexpected repair on a prepared index",
    )
    for path, a, b, text in page["items"]:
        lines = git_lines(path)
        require(
            1 <= a <= b <= len(lines) and b"\n".join(lines[a - 1 : b]) == text.encode(),
            "Source differs from Git",
        )
        coords = {(path, n) for n in range(a, b + 1)}
        require(not seen.intersection(coords), "Repeated source")
        seen.update(coords)


def check_packet(page, seen, question):
    require(
        page["required_outcomes"] == REQUIRED
        and page["question"] == question
        and page["packet"]
        and page["ranges"],
        "Missing decision coordinates",
    )
    labels = {}
    for label, path, lo, hi in page["ranges"]:
        require(
            label
            and labels.setdefault(label, path) == path
            and 0 < lo <= hi < lo + len(seen)
            and all((path, n) in seen for n in range(lo, hi + 1)),
            "Unopened decision coordinates",
        )


def probe(call, repo, sha, question, relation, git_lines, events):
    seen = set()
    left = CAP
    sid = None

    def ask(op, **args):
        nonlocal left, sid
        name = "investigate" if op in (*RELATIONS, "seed") else "check_decision"
        row = dict(repo=repo, op=op, ok=False)
        events.append(row)
        start = time.perf_counter_ns()
        try:
            page, ms = call(name, **args)
            size = len(wire(page))
            row.update(
                ms=ms,
                returned_bytes=size,
                reply={k: v for k, v in page.items() if k not in ("session", "packet")},
            )
            require(
                (page["repo"], page["sha"], page["scope"]) == (repo, sha, ""),
                "Unexpected pin",
            )
            room = left - size
            left = page["bytes_left"]
            require(
                0 <= room - left <= 1
                and left >= 0
                and page["calls_left"] == 8 - len(events),
                "Invalid response ledger",
            )
            if name == "investigate":
                require(
                    page["session"] and (sid is None or sid == page["session"]),
                    "Session changed",
                )
                sid = page["session"]
                check_page(page, seen, git_lines)
            elif op == "packet":
                check_packet(page, seen, question)
            else:
                audit = page["audit"]
                require(
                    audit["support_status"] == "not_assessed"
                    and audit["citation_status"] == "none"
                    and audit["gaps"] == REQUIRED
                    and not page["decision"]["citations"],
                    "Unsupported decision accepted",
                )
            row["ok"] = True
            return page
        except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
            row.setdefault("ms", (time.perf_counter_ns() - start) / 1e6)
            row["error"] = type(exc).__name__ + ": " + str(exc)[:160]
            if isinstance(exc, OSError):
                raise
            return None

    seed = ask(
        "seed",
        question=question,
        repo=repo,
        sha=sha,
        context=[],
        required_outcomes=REQUIRED,
        max_bytes=CAP,
    )
    if seed is None:
        return
    chosen = anchor(seed["items"])
    if chosen and left >= 2048:
        at, line = chosen
        if (
            ask(
                relation,
                session=sid,
                question="Follow this implementation.",
                context=[],
                at=at,
                line=line,
                relation=relation,
            )
            is None
        ):
            return
    if seen and left >= 4096:
        packet = ask("packet", session=sid)
        if packet and left >= 2048:
            ask(
                "gap",
                session=sid,
                packet=packet["packet"],
                draft=dump({"outcomes": {REQUIRED[0]: None}}),
            )


def report(rows):
    calls = [event for row in rows for event in row["events"]]

    def stats(group):
        ms = [c["ms"] for c in group]
        return dict(
            attempts=len(group),
            failures=sum(not c["ok"] for c in group),
            p50_ms=quantile(ms, 0.5),
            p95_ms=quantile(ms),
            p99_ms=quantile(ms, 0.99),
        )

    edges = [c["reply"] for c in calls if c["op"] in RELATIONS and c["ok"]]
    return dict(
        study="prepared development workload",
        sessions=len(rows),
        models=0,
        total=stats(calls),
        by_operation={
            key: stats([c for c in calls if c["op"] == key])
            for key in sorted({c["op"] for c in calls})
        },
        by_repository={
            key: stats([c for c in calls if c["repo"] == key])
            for key in sorted({c["repo"] for c in calls})
        },
        source_seeds=sum(
            c["op"] == "seed" and c["ok"] and bool(c["reply"]["items"]) for c in calls
        ),
        edges_with_links=sum(bool(page.get("links")) for page in edges),
        edge_gaps=dict(Counter(gap for page in edges for gap in page["gaps"])),
        failures=dict(Counter(c["error"] for c in calls if not c["ok"])),
    )


def run(path, expected):
    local_only()
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    profile = load(path)
    require(profile["version"] in MANAGED_VERSIONS, "Expected managed candidate")
    script = digest(Path(__file__))

    def verify():
        require(
            digest(Path(__file__)) == script
            and load(path) == profile
            and fingerprint(profile)[0] == expected,
            "Study inputs changed",
        )

    verify()
    jobs = panel(profile)
    folder = output(Path(tempfile.mkdtemp(dir=active_root(), prefix="reliability-")))
    print(folder, flush=True)
    plan = dict(
        candidate=expected,
        protocol=script,
        panel=sha256(dump(jobs).encode()).hexdigest(),
        budget=CAP,
        relations=RELATIONS,
        required=REQUIRED,
    )
    save(folder / "plan.gz", plan)
    rows = []
    for repo, questions in sorted(jobs.items()):
        opt = profile["repos"][repo]

        def git_lines(path):
            return source(profile["git"], opt["root"], opt["sha"], path)

        with server(profile, repo, output(folder / ("context-" + repo))) as call:
            for i, (group, key, question) in enumerate(questions):
                row = dict(repo=repo, group=group, key=key, events=[])
                rows.append(row)
                try:
                    probe(
                        call,
                        repo,
                        opt["sha"],
                        question,
                        RELATIONS[i % 3],
                        git_lines,
                        row["events"],
                    )
                finally:
                    save(folder / f"{repo}-{i:03d}.gz", row)
                time.sleep(0.10)
        source.cache_clear()
        print(repo, len(questions), "sessions", flush=True)
    verify()
    result = report(rows)
    files = sorted(folder.glob("*.gz"))
    require(
        len(files) == 301
        and all(
            restore(p) == row
            for p, row in zip(
                [p for p in files if p.name != "plan.gz"], rows, strict=True
            )
        ),
        "Missing or changed receipt",
    )
    save(
        folder / "results.gz",
        dict(report=result, files={p.name: digest(p) for p in files}),
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("fingerprint")
    args = parser.parse_args()
    summary = run(args.profile, args.fingerprint)
    print(json.dumps(summary, indent=2))
    return int(bool(summary["total"]["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
