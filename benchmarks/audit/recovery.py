"""Time local recovery in a disposable two-file Git fixture. No private input needed."""

import json
import time

from nexa_code.evidence import result_size
from experimental.tests.test_managed_rollout import Rollout, body


def measure(known_path):
    fixture = Rollout()
    try:
        fixture.setUp()
        with fixture.server(True) as call:
            start = time.monotonic_ns()
            first = call(
                "investigate",
                workspace=str(fixture.root),
                question="Which callers invoke launch?",
                relation="callers",
                context=[],
                max_calls=2,
                **({"path": "app.py"} if known_path else {"symbols": ["app.launch"]}),
            )
            arrived = time.monotonic_ns()
            if first["sha"] != fixture.a or first.get("source") != "missing":
                raise ValueError(
                    "Fixture was not cold or the server selected a different commit"
                )
            if known_path and first["items"] != [["app.py", 1, 2, body(1)]]:
                raise ValueError("Known path did not yield the committed file")
            if not known_path and first["items"]:
                raise ValueError("Unindexed symbol received a fabricated match")
            # Deliberately collect immediately on this dedicated connection so
            # the polling interval is not counted as time spent preparing data.
            sent = time.monotonic_ns()
            final = call("investigate", resume=first["resume"], collect="wait")
            finish = time.monotonic_ns()
            rows = first["items"] + final["items"]
            if (
                final["sha"] != fixture.a
                or final["calls_left"]
                or final["state"] != "ready"
                or final["links"][0]["site"][:2] != ["cli.py", 3]
                or ["app.py", 1, 2, body(1)] not in rows
            ):
                raise ValueError("Recovered chain incomplete or on a different commit")
            for path, a, b, text in rows:
                actual = fixture.git("show", fixture.a + ":" + path).split("\n")
                if "\n".join(actual[a - 1 : b]) != text:
                    raise ValueError("Source did not match fixture")
            return dict(
                anchor="path" if known_path else "symbol",
                calls=2,
                returned_bytes=result_size(first) + result_size(final),
                first_reply_ms=(arrived - start) / 1e6,
                first_source_ms=((arrived if known_path else finish) - start) / 1e6,
                remaining_wait_and_read_ms=(finish - sent) / 1e6,
                through_verified_link_ms=(finish - start) / 1e6,
            )
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "fixture": "two Python files, empty managed profile",
                "measurements": [measure(True), measure(False)],
            },
            indent=2,
        )
    )
