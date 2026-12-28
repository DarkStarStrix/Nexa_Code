"""Keep one private copy of each measured session per fingerprint and timing series."""

import fcntl
import gzip
import hashlib
import json
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from experimental.local_storage import check_path, active_root

from .inputs import dump, fingerprint
from .metrics import require, summarize
from .replay import cases, score
from .runner import server, replay


def directory(identity, series):
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,48}", series), "Invalid timing label")
    path = active_root() / "suite" / identity / series
    require(check_path(path, output=True) == path, "Redirected result store")
    return path


def output(path):
    require(
        check_path(path, output=True) == path and not path.is_symlink(),
        "Redirected benchmark output",
    )
    return path


@contextmanager
def locked(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    with output(path / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def save(path, data):
    require(
        check_path(path, output=True) == path and not path.exists(),
        "Existing or redirected output",
    )
    payload = dump(data).encode()
    encoded = hashlib.sha256(payload).hexdigest().encode() + b"\n" + payload

    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(gzip.compress(encoded, compresslevel=2))
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def restore(path):
    checksum, body = gzip.decompress(check_path(path).read_bytes()).split(b"\n", 1)
    require(
        checksum.decode() == hashlib.sha256(body).hexdigest(), "Corrupt benchmark cell"
    )
    return json.loads(body)


def cell(path, tag):
    return path / (hashlib.sha256(dump(tag).encode()).hexdigest() + ".gz")


def existing(path, identity, jobs):
    results = {}
    for tag, (_, choice) in jobs.items():
        p = cell(path, tag)
        if p.exists():
            record = restore(p)
            row = record["row"]
            require(
                record["fingerprint"] == identity
                and record["choice"] == choice
                and (row["group"], row["k"], row["c"]) == tag,
                "Stale benchmark cell",
            )
            results[tag] = row
    return results


def run(profile, identity, path, jobs, results):
    # Stage results until inputs have been checked a second time. Only validated
    # sessions can be resumed, even after a process dies between repositories.
    for repo in profile["repos"]:
        missing = [
            t for t, (_, a) in jobs.items() if a["repo"] == repo and t not in results
        ]
        if not missing:
            continue
        pending = {}
        with (
            server(profile, repo, output(path / "context")) as call,
            output(path / "actions.jsonl").open("a") as log,
        ):
            for tag in missing:
                text, choice = jobs[tag]

                def note():
                    print(dump(dict(group=tag[0], choice=choice)), file=log, flush=True)

                pending[tag] = replay(call, tag[0], text, choice, note)
                time.sleep(0.15)
        require(
            fingerprint(profile)[0] == identity, "Inputs changed during measurement"
        )
        for tag, row in pending.items():
            save(
                cell(path, tag),
                dict(fingerprint=identity, choice=jobs[tag][1], row=row),
            )
        results.update(pending)


def execute(profile, identity, path, action):
    all_jobs = cases(profile, False)
    smoke = cases(profile, True)
    if action == "plan":
        results = existing(path, identity, all_jobs)
        n = len(results)
        missing = len(smoke.keys() - results.keys())
        return dict(
            fingerprint=identity,
            store=str(path),
            cached=n,
            smoke_remaining=missing,
            replay_remaining=len(all_jobs) - n,
            model_calls=0,
            next="smoke"
            if missing
            else "check smoke gates then resume replay"
            if n < len(all_jobs)
            else "rescore saved responses",
        )
    stages = []
    with locked(path):
        results = existing(path, identity, all_jobs)
        for name, jobs in (("smoke", smoke), ("replay", all_jobs)):
            before = len(results)
            run(profile, identity, path, jobs, results)
            rows = score(profile, jobs, {t: results[t] for t in jobs})
            summary = summarize(rows, name == "replay")
            # Small panels detect evidence regressions. Their p95 is descriptive.
            gates = (
                ["no_lost_pins", "precision"]
                if name == "smoke"
                else summary[0]["gates"]
            )
            passed = all(s["gates"][k] for s in summary for k in gates)
            stages.append(
                dict(
                    stage=name,
                    measured=len(results) - before,
                    reused=len(jobs) - (len(results) - before),
                    passed=passed,
                    results=summary,
                )
            )
            if not passed or name == action:
                break
        require(fingerprint(profile)[0] == identity, "Benchmark inputs changed")
        report = dict(
            fingerprint=identity,
            store=str(path),
            stages=stages,
            passed=passed,
            model_calls=0,
        )
        # Keep each measurement's summary and raw data. Cache reads create no copies.
        dest = path / (name + ".json")
        if not dest.exists():
            with dest.open("x") as f:
                print(dump(report), file=f)
        return report
