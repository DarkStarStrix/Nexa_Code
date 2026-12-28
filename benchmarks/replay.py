"""Compare inspected source at the same pin and budget before counting a hit."""

from functools import lru_cache
from pathlib import Path
import gzip
import json
import subprocess

from .inputs import read, verified
from .metrics import CAPS, COHORTS, require, evidence
from .runner import check_pin, requests, wire


def lines(path):
    with gzip.open(path, "rt") if path.suffix == ".gz" else path.open() as f:
        yield from map(json.loads, f)


def cases(profile, smoke):
    root = Path(profile["reference"])
    jobs = {}
    panel = {}
    for group in COHORTS:
        qs = read(root / group / "questions.json")
        keys = read(root / group / "keys.json")
        require(
            len(qs) == 60 and qs.keys() == keys.keys(),
            "Historical questions and keys disagree",
        )
        for act in lines(Path(profile["choices"]) / group / "reviewed.jsonl"):
            k, c = act["key"], act["cap"]
            repo = qs[k]["repo"]
            check_pin(act, repo, profile["repos"][repo]["sha"])
            tag = group, k, c
            require(c in CAPS and tag not in jobs, "Invalid replay cell")
            jobs[tag] = (qs[k]["question"], act)
            # A fixed exposed diagnostic panel. Prefer a case exercising inspect.
            label = repo, keys[k]["type"]
            panel[label] = min(
                panel.get(label, (True, group, k)), (not act["selections"], group, k)
            )
        require(sum(g == group for g, _, _ in jobs) == 120, "Missing decision")
    if smoke:
        require(len(panel) == 9, "Incomplete smoke panel")
        return {
            (g, k, c): jobs[g, k, c] for _, g, k in sorted(panel.values()) for c in CAPS
        }
    return jobs


def inspected(d, page):
    spans = [
        (d["items"][i][0], a, b, text) for i, a, b, text, _ in page.get("items", [])
    ]
    spans.extend(
        (x["path"], x["start"], x["end"], x["text"])
        for x in page.get("expansion", {}).get("items", [])
    )
    return spans


def check_charge(pages, charged, cap):
    """These frozen protocols remove one 21-character ASCII handle per response."""
    total = 0
    for page in pages:
        if page:
            require("session" not in page, "Expected redacted session handle")
            total += len(wire(dict(page, session="0" * 21)))
    require(0 < total == charged <= cap, "Response byte ledger mismatch")


def frozen(profile, group):
    root = Path(profile["reference"]) / group
    raw = {r["h"]: r["data"] for r in lines(root / "raw.json.gz")}
    base = {}
    for r in lines(root / "runs.jsonl"):
        if r["rep"] != 1:
            continue
        tag = r["key"], r["cap"], r["mode"]
        require(
            tag not in base
            and (r["v"], r["mode"]) in {(15, "connected"), (16, "planned")}
            and r["bytes"] <= r["cap"],
            "Invalid baseline",
        )
        d, page = raw[r["h"]]
        check_charge((d, page), r["bytes"], r["cap"])
        spans = inspected(d, page)
        base[tag] = (d, spans)
    return base


@lru_cache(128)
def source(git, root, sha, path):
    require(
        path and not Path(path).is_absolute() and ".." not in Path(path).parts,
        "Invalid source path",
    )
    return subprocess.check_output([git, "-C", root, "show", sha + ":" + path]).split(
        b"\n"
    )


def checked_spans(row, choice):
    seed = row["seed"]
    check_pin(seed, choice["repo"], choice["sha"])
    spans = [
        (*item, seed.get("encodings", {}).get(str(i)))
        for i, item in enumerate(seed["items"])
    ]
    refs = requests(seed, choice)
    follow = row["follow"]
    require(
        bool(refs) == (follow is not None) and len(row["ms"]) == 1 + bool(refs),
        "Missing or unexpected follow-up",
    )
    if follow is not None:
        spans.extend(selected_spans(refs, follow, choice))
    return spans


def selected_spans(refs, follow, choice):
    spans = []
    check_pin(follow, choice["repo"], choice["sha"])
    require(
        sorted(item[0] for item in follow["items"]) == list(range(len(refs))),
        "Follow-up omitted a selection",
    )
    for i, a, b, text, enc in follow["items"]:
        require(
            (a, b) == (refs[i]["start"], refs[i]["end"]), "Follow-up range mismatch"
        )
        spans.append((choice["selections"][i]["path"], a, b, text, enc))
    return spans


def score(profile, jobs, results):
    require(results.keys() == jobs.keys(), "Missing or unexpected session")
    rows = []
    for group in COHORTS:
        if not any(g == group for g, _, _ in jobs):
            continue
        keys = read(Path(profile["reference"]) / group / "keys.json")
        base = frozen(profile, group)
        for tag, (_, choice) in jobs.items():
            g, k, c = tag
            if g != group:
                continue
            repo = choice["repo"]
            opt = profile["repos"][repo]

            def load(path):
                return source(profile["git"], opt["root"], opt["sha"], path)

            key = keys[k]
            for p, n, t in key["pins"]:
                require(
                    n > 0 and load(p)[n - 1].decode() == t,
                    "Reference pin differs from Git",
                )
            row = results[tag]
            require((row["group"], row["k"], row["c"]) == tag, "Cell identity mismatch")
            candidate = []
            for p, a, b, t, enc in checked_spans(row, choice):
                data = load(p)
                require(
                    1 <= a <= b <= len(data)
                    and b"\n".join(data[a - 1 : b]).decode(enc or "utf-8") == t,
                    "Returned source differs from Git",
                )
                candidate.append((p, a, b, t))
            stats = dict(
                group=g,
                key=k,
                cap=c,
                bytes=row["bytes"],
                times=row["ms"],
                candidate=evidence(candidate, key),
            )
            for arm in ("connected", "planned"):
                d, spans = base[k, c, arm]
                check_pin(d, repo, opt["sha"])
                stats[arm] = evidence(spans, key)
            rows.append(stats)
    return rows


def archived(root, identity, jobs):
    verified(
        root,
        [
            "final.gz",
            "final.actions",
            "before",
            "after",
            "candidate.sha256",
            "repos.json",
        ],
    )
    require(
        (root / "before").read_bytes() == (root / "after").read_bytes(),
        "Index changed during run",
    )
    hashes = {
        name: h
        for h, name in (
            s.split("  ", 1)
            for s in (root / "candidate.sha256").read_text().splitlines()
        )
    }
    require(
        {
            n: h
            for n, h in hashes.items()
            if n.endswith(".py") and not n.startswith("experimental/tests/")
        }
        == identity["source"],
        "Candidate differs from archive",
    )
    pins = {
        (r, name): h
        for r, name, h in (
            s.split() for s in (root / "before").read_text().splitlines()
        )
    }
    for repo, opt in identity["profile"]["repos"].items():
        require(
            read(root / "repos.json")[repo] == {k: opt[k] for k in ("sha", "root")},
            "Archive revision mismatch",
        )
        for name in ("index", "config", "catalog", "ranking"):
            if name in opt:
                path = opt[name]
                require(
                    pins[repo, Path(path).name] == identity["pins"][path],
                    "Different archive input",
                )
        require(
            pins.get((repo, Path(opt["index"]).name + "-wal"))
            == identity["pins"].get(opt["index"] + "-wal"),
            "Different index WAL",
        )
    require(
        identity["profile"]["version"] == "0.6.1.dev18",
        "Unsupported historical seed format",
    )
    actions = {}
    for r in lines(root / "final.actions"):
        tag = r["group"], r["k"], r["c"]
        require(tag not in actions, "Duplicate decision")
        actions[tag] = r["action"]
    require(
        actions == {tag: a for tag, (_, a) in jobs.items()}, "Action ledger mismatch"
    )
    out = {}
    for r in lines(root / "final.gz"):
        tag = r["group"], r["k"], r["c"]
        require(tag not in out, "Duplicate session")
        check_charge((r["seed"], r["follow"]), r["bytes"], r["c"])
        out[tag] = r
    return out
