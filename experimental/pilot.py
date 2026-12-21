"""Local open pilot. Input is one JSON request per line, with no access to labels."""

import json
from pathlib import Path
import sys
import time

from nexa_code.config import load_config
from nexa_code.repository import Revision
from nexa_code.retrieval import index_reader_session
from experimental.navigator import Session
from experimental.navigator.search import Catalog


def main(tasks, output):
    config = load_config()
    t0 = time.monotonic()
    catalog = Catalog(Revision(config, tasks["repo"], tasks["sha"]))
    sessions = {}
    print(
        json.dumps(
            dict(
                questions=tasks["questions"],
                prepare_ms=round((time.monotonic() - t0) * 1000, 2),
            )
        ),
        flush=True,
    )
    with index_reader_session(), output.open("x") as log:
        for line in sys.stdin:
            start = time.monotonic()
            try:
                args = json.loads(line)
                index = args.pop("id")
                if type(index) is not int or not 0 <= index < len(tasks["questions"]):
                    raise ValueError("Invalid question")
                if index not in sessions:
                    if args.get("op") != "discover" or set(args) - {
                        "op",
                        "budget",
                        "limit",
                    }:
                        raise ValueError("First request must be unhinted discovery")
                    sessions[index] = Session(
                        config,
                        repo=tasks["repo"],
                        sha=tasks["sha"],
                        max_bytes=tasks["max_bytes"],
                        max_calls=tasks["max_calls"],
                        catalog=catalog,
                        seconds=1800,
                    )
                    args["question"] = tasks["questions"][index]
                s = sessions[index]
                result = s.run(**args)
                elapsed = time.monotonic() - start
                row = dict(
                    id=index,
                    args=args,
                    result=result,
                    remaining=s.remaining,
                    calls_left=s.calls_left,
                    seconds=elapsed,
                )
                print(json.dumps(row), file=log, flush=True)
                print(
                    json.dumps(
                        dict(
                            id=index,
                            remaining=s.remaining,
                            calls_left=s.calls_left,
                            items=result["items"],
                            omitted=result["omitted"],
                            next_offset=result.get("next_offset"),
                        ),
                        separators=(",", ":"),
                    ),
                    flush=True,
                )
                time.sleep(elapsed * 8)
            except (TypeError, ValueError, KeyError) as e:
                print(json.dumps(dict(error=str(e))), flush=True)


if __name__ == "__main__":
    main(json.loads(Path(sys.argv[1]).read_bytes()), Path(sys.argv[2]))
