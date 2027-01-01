"""Replay only sealed managed replies, offline. No new grades or accuracy estimates.

experimental/run -m benchmarks.audit.view_replay TRIAL --seal SHA256
Bytes cover reply text including metadata and errors. The 16 KiB comparison is
observational. The larger local rendering limit avoids dropping recorded lines.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter_ns

from benchmarks.inputs import digest
from benchmarks.metrics import quantile, require
from benchmarks.qualification import ARMS, RELEASE_BUDGET, _unique
from benchmarks.store import restore
from experimental.decision_view import DecisionView
from experimental.local_storage import check_path, local_only


def _decode(rendered, files, displayed):
    """Reconstruct only what was printed, independent of client state."""
    for line in rendered.split("\n")[1:]:
        header = re.fullmatch(r"([A-Z]+) (.+)", line)
        if header:
            label, path = header.groups()
            require(label not in files, "Duplicate displayed file label")
            files[label] = json.loads(path)
            continue
        source = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)([|>=])(.*)", line)
        require(source, "Malformed displayed source")
        label, number, mode, text = source.groups()
        if mode == "=":
            text = json.loads(text)
        elif mode == ">":
            tail = text.lstrip("\t")
            text = "    " * (len(text) - len(tail)) + tail
        key = files[label], int(number)
        require(key not in displayed, "Repeated displayed line")
        displayed[key] = text


def _citations(raw, view, lines):
    if not raw.strip():
        return dict(empty_answers=1)
    try:
        obj = json.loads(raw, object_pairs_hook=_unique)
    except ValueError:
        return dict(invalid_answers=1)
    if not isinstance(obj, dict) or not isinstance(obj.get("citations"), list):
        return dict(invalid_answers=1)
    hits = 0
    for row in obj["citations"]:
        if not isinstance(row, list) or len(row) != 3:
            continue
        path, a, b = row
        if not (
            isinstance(path, str)
            and type(a) is type(b) is int
            and 1 <= a <= b < a + len(lines)
            and all((path, n) in lines for n in range(a, b + 1))
        ):
            continue
        label = view.refs.files.get(path)
        require(
            label and view.refs.resolve(f"{label}{a}-{b}") == row,
            "Previously visible citation lost",
        )
        hits += 1
    count = len(obj["citations"])
    return dict(citations=count, citation_hits=hits, invalid_citations=count - hits)


def _task(record, key, times):
    event, calls, raw = record["event"], record["events"], record["raw_answer"]
    require(
        (event["id"], event["arm"]) == (key, "managed")
        and event["limits"]["budget_bytes"] == RELEASE_BUDGET
        and event["requests"] == [call["request"] for call in calls]
        and event["answer_sha256"] == sha256(raw.encode()).hexdigest(),
        "Attempt does not match schedule, limits or transcript",
    )
    pin = dict(repo=event["repo"], sha=event["sha"], scope="")
    view = DecisionView(**pin, max_bytes=65536)
    lines, files, displayed = {}, {}, {}
    old = new = failed = failed_bytes = delivered = 0
    for call in calls:
        request = call["request"]
        size = request["returned_bytes"]
        require(
            type(request["ok"]) is bool
            and type(size) is int
            and size == len(call["result"].encode()),
            "Wrong recorded charge",
        )
        old += size
        if not request["ok"]:
            require(not call["rows"], "Failed reply contains source")
            failed += 1
            failed_bytes += size
            new += size
            continue
        page = json.loads(call["result"], object_pairs_hook=_unique)
        require(all(page.get(k, v) == v for k, v in pin.items()), "Wrong page pin")
        rows = call["rows"]
        if call["name"] == "inspect":
            # Only the index-to-path mapping is trusted from the sealed rows.
            items = page["items"]
            require(len(items) == len(rows), "Different inspection count")
            for (index, a, b, text, enc), row in zip(items, rows, strict=True):
                require(
                    type(index) is int
                    and index >= 0
                    and type(a) is type(b) is int
                    and enc == "utf-8"
                    and [a, b, text] == row[1:],
                    "Different inspection range, text or encoding",
                )
        else:
            require(page["items"] == rows, "Different rows")
        page.update(**pin, items=rows)
        for path, a, b, text in rows:
            require(text.count("\n") == b - a, "Invalid recorded range")
            delivered += b - a + 1
            for n, line in enumerate(text.split("\n"), a):
                require(lines.setdefault((path, n), line) == line, "Conflicting lines")
        start = perf_counter_ns()
        rendered = view.deliver(page)
        times.append((perf_counter_ns() - start) / 1e6)
        new += len(rendered.encode())
        _decode(rendered, files, displayed)
        require(displayed == lines == view.lines, "Source coverage changed")
        require(
            files == {t: p for p, t in view.refs.files.items()}, "Wrong file labels"
        )
    return dict(
        tasks=1,
        calls=len(calls),
        failed_calls=failed,
        failed_bytes=failed_bytes,
        original_bytes=old,
        view_bytes=new,
        delta_bytes=new - old,
        original_over_16k=old > RELEASE_BUDGET,
        view_over_16k=new > RELEASE_BUDGET,
        delivered_lines=delivered,
        unique_lines=len(lines),
        retained_lines=len(view.lines),
        **_citations(raw, view, lines),
    )


def replay(trial, seal):
    local_only()
    root = check_path(trial)

    def checked(name, expected):
        path = root / name
        require(check_path(path) == path, f"Redirected input: {name}")
        require(digest(path) == expected, f"Digest mismatch: {name}")
        return path

    def document(name, expected):
        return json.loads(
            checked(name, expected).read_bytes(), object_pairs_hook=_unique
        )

    files = document("decision-seal.json", seal)["sha256"]
    schedule = document("schedule.json", files["schedule.json"])
    slots = {}
    for i, (key, arm) in enumerate(schedule):
        require(arm in ARMS, "Unknown arm")
        if arm == "managed":
            require(key not in slots, "Duplicate managed attempt")
            slots[key] = f"attempts/{i:03d}.gz"
    require(slots, "No managed attempts")
    totals = Counter(
        empty_answers=0,
        invalid_answers=0,
        invalid_citations=0,
        citations=0,
        citation_hits=0,
    )
    times = []
    for key, name in slots.items():
        totals.update(_task(restore(checked(name, files[name])), key, times))
    # Never follow arbitrary manifest entries into keys, grades or sibling trials.
    for name in ("schedule.json", *slots.values()):
        checked(name, files[name])
    checked("decision-seal.json", seal)
    return dict(
        measurement="Offline reply replay only. No new grades or accuracy estimates.",
        seal=seal,
        model_calls=0,
        rendered_calls=len(times),
        render_p95_ms=quantile(times) if times else None,
        **totals,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--seal", required=True)
    args = parser.parse_args()
    print(json.dumps(replay(args.trial, args.seal), indent=2, sort_keys=True))
