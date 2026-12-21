"""Prepare a published 0.5.7 index for the interactive server, outside request time."""

import argparse
import json
import fcntl
import time
from nexa_code.config import load_config
from nexa_code.index import db_path
from experimental.navigator import Session
from experimental.navigator.search import Catalog
from experimental.navigator.projection import path_for, publish


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo")
    parser.add_argument("--sha")
    parser.add_argument("--workspace")
    args = parser.parse_args()
    print(json.dumps(prepare(load_config(), **vars(args))))


def prepare(config, **target):
    start = time.monotonic()
    session = Session(config, **target)
    path = path_for(session.rev)
    # Serialize refreshes across worktrees. A queued duplicate reuses the winner.
    with db_path(config).with_suffix(".navigator-v3.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        catalog = Catalog(session.rev)
        if not catalog.prepared:
            publish(catalog)
        return dict(
            repo=session.rev.repo,
            sha=session.rev.sha,
            definitions=len(catalog.nodes),
            reused=catalog.prepared is not None,
            bytes=path.stat().st_size,
            prepare_ms=round(1000 * (time.monotonic() - start), 2),
        )


if __name__ == "__main__":
    main()
