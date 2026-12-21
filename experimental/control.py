"""Paced, single-response control on the same Git snapshot and structured byte cap."""

import hashlib
import json
from pathlib import Path
import sys
import time

from nexa_code import _version
from nexa_code.config import load_config
from nexa_code.evidence import result_size
from nexa_code.retrieval import index_reader_session, request_index
from nexa_code.repository import Revision
from nexa_code.service import retrieve


def run(root):
    tasks = json.loads((root / "tasks.json").read_bytes())
    config = load_config()
    sha = tasks["sha"]
    rev = Revision(config, tasks["repo"], sha)
    package = Path(_version.__file__).parent
    sources = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(package.glob("*.py"))
    }
    if (
        _version.__version__ != "0.5.7"
        or json.loads((root / "rubric.json").read_bytes())["files"] != sources
    ):
        raise ValueError("Control changed")
    with request_index(rev):
        pass  # Preflight. Never cause an implicit index build during measurement.
    with index_reader_session(), (root / "control.jsonl").open("x") as out:
        for question in tasks["questions"]:
            start = time.monotonic()
            result = retrieve(
                config, question, repo=rev.repo, sha=sha, max_bytes=tasks["max_bytes"]
            )
            elapsed = time.monotonic() - start
            if result["sha"] != sha or result_size(result) > tasks["max_bytes"]:
                raise ValueError("Invalid control")
            print(
                json.dumps(dict(seconds=elapsed, result=result)), file=out, flush=True
            )
            time.sleep(elapsed * 8)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
