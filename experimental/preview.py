"""Print candidate identities from the open pilot. No labels or reference input."""

import json
import sys
import time
from pathlib import Path

from nexa_code.config import load_config
from experimental.navigator import Session
from experimental.navigator.search import Catalog
from nexa_code.repository import Revision

tasks = json.loads((Path(sys.argv[1]) / "tasks.json").read_bytes())
catalog = Catalog(Revision(load_config(), tasks["repo"], tasks["sha"]))
for i, question in enumerate(tasks["questions"]):
    start = time.monotonic()
    s = Session(load_config(), catalog=catalog, repo=tasks["repo"], sha=tasks["sha"])
    p = s.run("discover", question=question, budget=3000, limit=9)
    elapsed = time.monotonic() - start
    print(
        i,
        round(elapsed * 1000),
        s.remaining,
        [(x["path"].split("/")[-1], x["name"]) for x in p["items"]],
        flush=True,
    )
    time.sleep(elapsed * 8)
