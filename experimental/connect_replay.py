"""Serial negative-control replay through opt-in stdio. Emit only aggregate diagnostics."""

from collections import Counter
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys
import time

from nexa_code.config import load_config
from nexa_code.evidence import result_size, verified_blob
from nexa_code.repository import Revision
from experimental.navigator.connect_protocol import TOOL
from experimental.qualify import source
from experimental.real import inputs


def request(child, method, **params):
    data = (
        json.dumps(dict(jsonrpc="2.0", id=1, method=method, params=params)).encode()
        + b"\n"
    )
    start = time.monotonic()
    child.stdin.write(data)
    child.stdin.flush()
    line = child.stdout.readline()
    elapsed = 1000 * (time.monotonic() - start)
    response = json.loads(line)
    if "error" in response or response["result"].get("isError"):
        raise ValueError("Unexpected protocol or tool error")
    return response["result"], elapsed, len(data) + len(line)


def check(result, sha, entries, read):
    """Check the wire shape, source bytes and edge references independently."""
    data = result["structuredContent"]
    if data != json.loads(result["content"][0]["text"]) or result_size(data) > 8192:
        raise ValueError("Inconsistent or oversized response")
    schema = TOOL["outputSchema"]
    if set(data) != set(schema["required"]) or (
        data["version"],
        data["repo"],
        data["sha"],
        data["scope"],
    ) != ("connect.v1", "nexa", sha, ""):
        raise ValueError("Unexpected claim or snapshot")
    for name in ("edges", "files", "spans", "gaps"):
        spec = schema["properties"][name]
        if len(data[name]) > spec["maxItems"] or any(
            set(row) != set(spec["items"]["required"]) for row in data[name]
        ):
            raise ValueError("Unexpected row or overflow")
    spans = data["spans"]
    if {s["file"] for s in spans} != set(range(len(data["files"]))):
        raise ValueError("Invalid file reference")
    cache = {}
    for s in spans:
        file = data["files"][s["file"]]
        entry = entries[file["path"]]
        if entry.oid not in cache:
            cache[entry.oid] = verified_blob(read, entry).split(b"\n")
        lines = cache[entry.oid]
        if entry.oid != file["blob"] or not 1 <= s["start"] <= s["end"] <= len(
            lines
        ) - int(not lines[-1]):
            raise ValueError("Invalid citation")
        if "test" in s["roles"] or s["text"].encode(s["encoding"]) != b"\n".join(
            lines[s["start"] - 1 : s["end"]]
        ):
            raise ValueError("Unexpected test or mismatched quote")
    for edge in data["edges"]:
        path = [edge["src"], *edge["via"], edge["dst"]]
        if len(set(path)) != len(path) or not all(0 <= i < len(spans) for i in path):
            raise ValueError("Dangling or repeated edge index")
        expected = {
            "guard": "static",
            "call": "static",
            "local_value": "static",
            "module_arg": "candidate",
            "field_match": "candidate",
        }
        if expected.get(edge["kind"]) != edge["basis"]:
            raise ValueError("Unexpected relationship")
    if not spans:
        if data["status"] != "insufficient" or not data["gaps"]:
            raise ValueError("Empty evidence without explicit uncertainty")
    elif data["gaps"]:
        if data["status"] != "partial":
            raise ValueError("Unqualified result with gaps")
    elif (
        data["status"] != "linked"
        or data["truncated"]
        or not data["edges"]
        or any(e["basis"] != "static" for e in data["edges"])
    ):
        raise ValueError("Linked status lacks its minimum structural support")
    for gap in data["gaps"]:
        if gap["at"] is not None and not 0 <= gap["at"] < len(spans):
            raise ValueError("Dangling gap")
    return data


def replay(root):
    sha, cases, _ = inputs(root)
    rev = Revision(load_config(), "nexa", sha)
    entries = {entry.path: entry for entry in rev.entries()}
    build = source()
    status = Counter()
    timings = []
    spans = wire = largest = 0
    with (
        rev.reader() as read,
        subprocess.Popen(
            [
                sys.executable,
                "-P",
                "-B",
                "-m",
                "experimental.navigator",
                "--enable-connect",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as child,
    ):
        try:
            request(child, "initialize")
            for case in sorted(cases, key=lambda row: row["id"]):
                if case["split"] != "adversarial":
                    continue
                result, ms, size = request(
                    child,
                    "tools/call",
                    name="connect",
                    arguments=dict(
                        repo="nexa",
                        workspace=str(rev.root),
                        sha=sha,
                        question=case["question"],
                    ),
                )
                data = check(result, sha, entries, read)
                wire += size
                largest = max(largest, result_size(data))
                spans += len(data["spans"])
                status[data["status"]] += 1
                timings.append(ms)
                time.sleep(max(0.05, ms * 0.0017))
        finally:
            child.stdin.close()
    if child.returncode or build != source() or len(timings) != 100:
        raise ValueError("Incomplete or mixed-build run")
    return dict(
        source=build,
        sha=sha,
        questions=len(timings),
        statuses=dict(status),
        verified_spans=spans,
        wire_bytes=wire,
        largest_structured_bytes=largest,
        median_ms=round(statistics.median(timings), 2),
        p95_ms=round(sorted(timings)[math.ceil(0.95 * len(timings)) - 1], 2),
    )


if __name__ == "__main__":
    print(json.dumps(replay(Path(sys.argv[1])), indent=2))
