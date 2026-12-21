"""Offline scoring of open receipts. Only complete Git lines get coverage credit."""

from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import statistics
import sys

from nexa_code.config import load_config
from nexa_code.evidence import verified_blob, result_size
from nexa_code.repository import Revision

FROZEN = {
    "tasks": "37d510d09aa61e4c9ce02fe38b16dce46ec43f90697ad1d1045c79a278c2daa7",
    "rubric": "f6db37e2d69993a94621e946b34df061c3d80bae1e7200a395828a365668ba11",
}


def read(root, name):
    raw = (root / (name + ".json")).read_bytes()
    if sha256(raw).hexdigest() != FROZEN[name]:
        raise ValueError("Frozen input changed")
    return json.loads(raw)


def ranges(rev, results):
    hits = set()
    with rev.reader() as reader:
        for result in results:
            if (result["sha"], result["repo"], result["scope"]) != (
                rev.sha,
                rev.repo,
                "",
            ):
                raise ValueError("Unexpected source identity")
            for x in result.get("excerpts", result.get("items", [])):
                if "text" not in x and "preview" not in x:
                    continue
                path = x["path"]
                (entry,) = rev.entries(path)
                if entry.path != path or entry.oid != x.get("blob", entry.oid):
                    raise ValueError("Wrong path or blob")
                lines = verified_blob(reader, entry).split(b"\n")
                if "preview" in x:
                    line = x["line"]
                    expected = lines[line - 1].decode("utf8", "replace")
                    if x["preview"] != expected[:144]:
                        raise ValueError("Preview mismatch")
                    if expected == x["preview"]:
                        hits.add((path, line))
                else:
                    a, b = x["start_line"], x["end_line"]
                    expected = b"\n".join(lines[a - 1 : b])
                    if expected != x["text"].encode(x.get("encoding", "utf-8")):
                        raise ValueError(f"Source mismatch {path} {a}-{b}")
                    hits.update((path, i) for i in range(a, b + 1))
    return hits


def score(root):
    tasks, key = read(root, "tasks"), read(root, "rubric")
    rev = Revision(load_config(), tasks["repo"], tasks["sha"])
    results = {}
    for mode in ("control", "interactive"):
        rows = defaultdict(list)
        for i, row in enumerate(
            map(json.loads, (root / (mode + ".jsonl")).read_bytes().splitlines())
        ):
            rows[row.get("id", i)].append(row)
        if set(rows) != set(range(len(tasks["questions"]))):
            raise ValueError("Incomplete replay")
        detail = []
        for i, reference in enumerate(key["required"]):
            cost = sum(result_size(row["result"]) for row in rows[i])
            if cost > tasks["max_bytes"] or len(rows[i]) > tasks["max_calls"]:
                raise ValueError("Over budget")
            if mode == "interactive":
                first = rows[i][0]["args"]
                if first["question"] != tasks["questions"][i] or set(first) - {
                    "question",
                    "op",
                    "limit",
                    "budget",
                }:
                    raise ValueError("Invalid initial request")
            got = ranges(rev, [row["result"] for row in rows[i]])
            need = {(p, n) for p, a, b in reference for n in range(a, b + 1)}
            detail.append(
                dict(
                    id=i,
                    required=len(need),
                    covered=len(got & need),
                    complete=need <= got,
                    calls=len(rows[i]),
                    bytes=cost,
                    handler_ms=round(sum(x["seconds"] for x in rows[i]) * 1000, 2),
                )
            )
        results[mode] = dict(
            controls=sum(x["complete"] for x in detail if x["id"] in key["controls"]),
            cross=sum(x["complete"] for x in detail if x["id"] not in key["controls"]),
            median_handler_ms=statistics.median(x["handler_ms"] for x in detail),
            total_bytes=sum(x["bytes"] for x in detail),
            cases=detail,
        )
    return dict(sha=tasks["sha"], inputs=FROZEN, results=results)


if __name__ == "__main__":
    print(json.dumps(score(Path(sys.argv[1])), indent=2))
