"""Validate final citations and score independent reviews of frozen decisions."""

import json
from pathlib import Path
import sys

from nexa_code.config import load_config
from nexa_code.repository import Revision
from experimental.qualify import FRESH, FRESH_BASE, checked, fingerprint, source, verify

REVIEW = "6dd3d71f279fddd3bf7a7433df8d26b9f0b6fc85a3c33f52930a0879ec33cb3d"


def packets(folder, root):
    spec = json.loads(checked(root / "manifest.json", FRESH))
    rows = (
        checked(root / "cases.tsv", spec["checksums"]["cases.tsv"])
        .decode()
        .splitlines()
    )
    rev = Revision(load_config(), "nexa", spec["sha"])
    entries = {e.path: e for e in rev.entries()}
    build = source()
    with rev.reader() as reader:
        for i, line in enumerate(rows, 1):
            anchors, q, requirements = line.split("\t")
            receipt = json.loads((folder / f"{i}.read").read_text())
            answers = json.loads((folder / f"{i}.answer").read_text())
            if (receipt["sha"], receipt["build"], receipt["manifest"]) != (
                rev.sha,
                build,
                FRESH,
            ) or not 0 < receipt["size"] <= 8192:
                raise ValueError("Wrong capture")
            reads = receipt["reads"]
            verify(reader, entries, reads)
            citations = []
            covered = set()
            for j, a, b in answers["citations"]:
                if not all(type(n) is int for n in (j, a, b)) or not 0 <= j < len(
                    reads
                ):
                    raise ValueError(f"Unknown citation in case {i}")
                r = reads[j]
                lo, hi = r["span"]
                if not lo <= a <= b <= hi:
                    raise ValueError(f"Outside a read in case {i}")
                path = r["path"]
                covered.update((path, n) for n in range(a, b + 1))
                text = "\n".join(r["text"].split("\n")[a - lo : b - lo + 1])
                citations.append([path, a, b, text])
            needed = set()
            for ref in anchors.split():
                a, b = map(int, ref[1:].split("-"))
                needed.update(
                    (spec["files"][ref[0]]["path"], n) for n in range(a, b + 1)
                )
            yield dict(
                id=i,
                question=q,
                requirements=requirements,
                decision=answers["decision"],
                citations=citations,
                anchors_covered=needed <= covered,
            )


def score(root, folder):
    spec = json.loads(checked(root / "manifest.json", FRESH))
    base = json.loads(checked(root / "dev143-review.json", REVIEW))["baseline"]
    checked(root / "baseline.json", FRESH_BASE)
    if base["sha256"] != FRESH_BASE:
        raise ValueError("Unexpected baseline")
    labels = list(base["labels"].values())
    prior = sum(r["complete"] for r in labels)
    positives = sum(r["relevance"].count("Y") for r in labels)
    total = sum(len(r["relevance"]) for r in labels)
    decisions = list(packets(folder, root))
    if len(decisions) != 40:
        raise ValueError("Incomplete evaluation")
    reviews = []
    complete = set()
    marks = ""
    for packet in decisions:
        i = packet["id"]
        review = json.loads((folder / f"{i}.review").read_text())
        mark = review["marks"]
        if (
            set(mark) - set("YN")
            or len(mark) != len(packet["citations"])
            or type(review["complete"]) is not bool
            or not review["reason"].strip()
            or review["packet"] != fingerprint(packet)
        ):
            raise ValueError(f"Invalid review {i}")
        if review["complete"]:
            if "Y" not in mark or not packet["decision"].strip():
                raise ValueError("Unsupported decision")
            complete.add(i)
        reviews.append(review)
        marks += mark
    relevant = marks.count("Y")
    multi = len(complete.intersection(spec["multi"]))
    return dict(
        source=source(),
        manifest=FRESH,
        packets=fingerprint(decisions),
        reviews=fingerprint(reviews),
        cases=40,
        complete=len(complete),
        multi=multi,
        cross_module=len(complete.intersection(spec["cross_module"])),
        relevant=relevant,
        citations=len(marks),
        abstentions=sum(not x["citations"] for x in decisions),
        gates=dict(
            precision=bool(marks)
            and 100 * relevant >= 85 * len(marks)
            and relevant * total >= positives * len(marks),
            complete=len(complete) >= max(30, prior),
            multi=3 * multi >= 2 * len(spec["multi"]),
        ),
    )


if __name__ == "__main__":
    root = Path(sys.argv[1]) / "context-quality/evaluation/fresh_v3"
    folder = Path(sys.argv[2])
    if sys.argv[3] == "packets":
        for packet in packets(folder, root):
            (folder / f"{packet['id']}.packet").write_text(json.dumps(packet))
    else:
        report = score(root, folder)
        print(json.dumps(report, indent=2))
        sys.exit(int(not all(report["gates"].values())))
