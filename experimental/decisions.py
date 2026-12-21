"""Blind interactive decisions. Keep questions, source and submissions outside Git."""

import json
import os
from pathlib import Path
import sys
import time

from nexa_code.config import load_config
from nexa_code.repository import Revision
from experimental.qualify import (
    FRESH,
    checked,
    fingerprint,
    journey,
    pace,
    source,
    verify,
)
from experimental.replay import server


def prompts(root):
    folder = root / "context-quality/evaluation/fresh_v3"
    spec = json.loads(checked(folder / "manifest.json", FRESH))
    rows = (
        checked(folder / "cases.tsv", spec["checksums"]["cases.tsv"])
        .decode()
        .splitlines()
    )
    return spec["sha"], [r.split("\t")[1] for r in rows]


def menu(items):
    files = {}
    for i, x in enumerate(items):
        a, b = x["span"]
        title = f"{i} {x['name']} {a}-{b}"
        if "preview" in x:
            title += f" L{x['line']} {x['preview'].strip()}"
        files.setdefault(x["path"], []).append(title)
    return "\n".join(path + "\n" + "\n".join(rows) for path, rows in files.items())


def requests(items, choices):
    if not isinstance(choices, list) or len(choices) > 16:
        raise ValueError("Choose at most 16 ranges")
    out = []
    for choice in choices:
        i = choice if type(choice) is int else choice[0]
        if type(i) is not int or not 0 <= i < len(items):
            raise ValueError("Unknown row")
        x = items[i]
        a, b = x["span"]
        lo, hi = (a, b) if type(choice) is int else choice[1:]
        if type(lo) is not int or type(hi) is not int or not a <= lo <= hi <= b:
            raise ValueError("Outside proposed range")
        out.append(dict(ref=x["ref"], start=lo, end=hi))
    return out


def run(root, folder, ids, choices=None):
    sha, questions = prompts(root)
    rev = Revision(load_config(), "nexa", sha)
    entries = {e.path: e for e in rev.entries()}
    build = source()
    with server(46) as (child, _), rev.reader() as reader:
        for i in ids:
            if not 1 <= i <= len(questions):
                raise ValueError("Bad question ID")
            start = time.monotonic()
            prompt = questions[i - 1]
            listing = folder / f"{i}.menu"
            output = folder / f"{i}.read"

            def choose(items):
                if choices is None:
                    return []
                saved = json.loads(listing.read_text())
                if saved["build"] != build or fingerprint(items) != saved["items"]:
                    raise ValueError("Stale selection")
                return requests(items, choices[str(i)])

            if choices is not None and output.exists():
                raise ValueError("Decision already captured")
            responses, full, _, size = journey(child, sha, prompt, select_reads=choose)
            verify(reader, entries, full["items"] + full["reads"])
            if choices is None:
                record = dict(
                    build=build,
                    items=fingerprint(full["items"]),
                    budget=8192 - size,
                    question=prompt,
                    menu=menu(full["items"]),
                )
                with listing.open("x") as f:
                    json.dump(record, f)
            else:
                receipt = dict(
                    build=build,
                    sha=sha,
                    manifest=FRESH,
                    request=choices[str(i)],
                    digest=fingerprint(responses),
                    size=size,
                    reads=full["reads"],
                )
                with output.open("x") as f:
                    json.dump(receipt, f)
                print(i, prompt, flush=True)
                for j, r in enumerate(full["reads"]):
                    print(f"Read {j} {r['path']}")
                    for n, line in enumerate(r["text"].split("\n"), r["span"][0]):
                        print(n, line)
                print("Source ranges returned", len(full["reads"]), flush=True)
            pace(start)


if __name__ == "__main__":
    os.umask(0o077)
    root = Path(sys.argv[1])
    folder = Path(sys.argv[2])
    if len(sys.argv) == 3:
        folder.mkdir()
        run(root, folder, range(1, 41))
    else:
        selections = json.load(sys.stdin)
        run(root, folder, [int(i) for i in selections], selections)
