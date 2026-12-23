"""Low-duty synthetic capacity probe. Repeated modules exercise name collisions."""

import json
import os
from pathlib import Path
import resource
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

from nexa_code import index
from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.repository import Revision
from experimental.fixture_storage import check_fixture_space
from experimental.local_storage import active_root
from experimental.navigator import Session
from experimental.navigator.search import Catalog


def cpu():
    t = os.times()
    return t.user + t.system + t.children_user + t.children_system


def paced_build(config, sha):
    start = time.monotonic()
    work = cpu()
    original = index.cache_variant

    def throttled(*args):
        value = original(*args)
        gap = 12 * (cpu() - work) - (time.monotonic() - start)
        if gap > 0.08:
            time.sleep(gap)
        return value

    with patch.object(index, "cache_variant", throttled):
        result = index.build_index(config, "fixture", sha)
    return dict(
        mode=result["update_mode"],
        files=result["indexed_files"],
        cpu_s=round(cpu() - work, 3),
        paced_s=round(time.monotonic() - start, 3),
    )


def module(family):
    lines = []
    for action in range(10):
        lines.extend(
            [f"def estimate_{action}(value):", f"    current = value + {family}"]
        )
        lines.extend(f"    current += {i}" for i in range(96))
        lines.extend(["    return current", ""])
    return "\n".join(lines) + "\n"


def run(root):
    check_fixture_space(root, "index.sqlite")
    repo = root / "project"
    repo.mkdir()
    config = CodeConfig(
        sources=[RegistrySource("fixture", repo)], default_repo="fixture"
    )
    db = root / "index.sqlite"

    def git(*args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=repo,
            text=True,
            stderr=subprocess.PIPE,
        ).strip()

    git("init", "-b", "main")
    start = 0
    records = []
    with patch.dict(os.environ, NEXA_CODE_INDEX_PATH=str(db)):
        for count in (700, 1000):
            for i in range(start, count):
                (repo / f"solver_{i}.py").write_text(module(i % 10))
            start = count
            git("add", ".")
            git("commit", "-m", str(count))
            sha = git("rev-parse", "HEAD")
            record = paced_build(config, sha)
            with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
                lines = conn.execute(
                    """SELECT SUM(length) FROM (
                 SELECT v.id,MAX(s.end) length FROM snapshots z JOIN members m ON z.id=m.snapshot
                 JOIN variants v ON v.id=m.variant JOIN spans s ON v.key=s.key
                 WHERE z.sha=? GROUP BY v.id)""",
                    (sha,),
                ).fetchone()[0]
            if lines != count * 1000:
                raise ValueError("Missing indexed lines")
            record.update(lines=lines, db_bytes=db.stat().st_size)
            mark = time.monotonic()
            catalog = Catalog(Revision(config, "fixture", sha))
            load = time.monotonic() - mark
            record.update(
                catalog_ms=round(load * 1000, 1), definitions=len(catalog.nodes)
            )
            time.sleep(10 * load)
            timings = []
            for i in range(20):
                method = f"solver_{i * 31}.estimate_{i % 10}"
                t = time.monotonic()
                session = Session(config, repo="fixture", sha=sha, catalog=catalog)
                hit = session.run(
                    "discover", question="Show " + method, symbols=[method], limit=1
                )["items"][0]
                text = session.run("inspect", refs=[hit["ref"]])["items"][0]
                elapsed = time.monotonic() - t
                if (
                    hit["name"] != method
                    or text["path"] != f"solver_{i * 31}.py"
                    or text["text"]
                    != (
                        "\n".join(
                            module(i * 31 % 10).splitlines()[
                                i % 10 * 100 : i % 10 * 100 + 99
                            ]
                        )
                    )
                ):
                    raise ValueError("Incorrect definition")
                timings.append(elapsed * 1000)
                time.sleep(10 * elapsed)
            record.update(
                correct=len(timings),
                median_ms=round(statistics.median(timings), 2),
                p95_ms=round(sorted(timings)[18], 2),
            )
            records.append(record)
            print(count, "files complete", file=sys.stderr, flush=True)
    return dict(
        note="Repeated Python files. Explicit symbol discovery and inspection only.",
        peak_rss_native_units=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        platform=sys.platform,
        records=records,
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=active_root(), prefix="scale-") as directory:
        print(json.dumps(run(Path(directory).resolve()), indent=2))
