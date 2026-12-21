"""Prepare a published 0.5.7 index for the interactive server, outside request time."""

import argparse
import json
import time
from nexa_code.config import load_config
from experimental.navigator import Session
from experimental.navigator.search import Catalog
from experimental.navigator.projection import publish


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo")
    parser.add_argument("--sha")
    parser.add_argument("--workspace")
    args = parser.parse_args()
    start = time.monotonic()
    session = Session(load_config(), **vars(args))
    catalog = Catalog(session.rev, prepared=False)
    path = publish(catalog)
    print(
        json.dumps(
            dict(
                repo=session.rev.repo,
                sha=session.rev.sha,
                definitions=len(catalog.nodes),
                bytes=path.stat().st_size,
                prepare_ms=round(1000 * (time.monotonic() - start), 2),
            )
        )
    )


if __name__ == "__main__":
    main()
