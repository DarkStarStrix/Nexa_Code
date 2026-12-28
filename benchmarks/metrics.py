"""Shared denominators for pinned reads and independently graded decisions."""

from collections import Counter
from math import ceil, isfinite
from statistics import mean


CAPS = (8192, 16384)
COHORTS = ("primary", "earlier", "transfer", "reserved", "fresh")
TARGETS = {8192: (200, 932, 442, 1852, 5), 16384: (239, 1041, 492, 2195, 15)}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def quantile(values, p=0.95):
    data = sorted(values)
    require(data and all(isfinite(v) and v >= 0 for v in data), "Invalid measurement")
    return data[ceil(p * len(data)) - 1]


def evidence(spans, key):
    """An excerpt must include a nonblank support line. Count overlapping reads separately."""
    pins = {(p, n): text for p, n, text in key["pins"]}
    require(pins and len(pins) == len(key["pins"]), "Missing or duplicate evidence pin")
    used = 0
    hits = set()
    for path, first, last, text in spans:
        lines = text.split("\n")
        require(
            1 <= first <= last and len(lines) == last - first + 1,
            "Invalid excerpt boundaries",
        )
        useful = False
        for n, line in enumerate(lines, first):
            if not line.strip():
                continue
            if (path, n) in pins:
                require(
                    pins[path, n] == line, "Source differs from committed reference"
                )
                hits.add((path, n))
            useful |= any(p == path and lo <= n <= hi for p, lo, hi in key["support"])
        used += useful
    return dict(
        hits=sorted(hits),
        complete=len(hits) == len(pins),
        useful=used,
        count=len(spans),
    )


def timing(rows):
    return dict(
        request_p95_ms=quantile(t for r in rows for t in r["times"]),
        question_p95_ms=quantile(sum(r["times"]) for r in rows),
        first_median_ms=quantile((r["times"][0] for r in rows), 0.5),
        mean_bytes=round(mean(r["bytes"] for r in rows), 1),
    )


def summarize(rows, full):
    out = []
    for cap in CAPS:
        batch = [r for r in rows if r["cap"] == cap]
        groups = Counter(r["group"] for r in batch)
        if full:
            require(groups == {g: 60 for g in COHORTS}, "Missing historical cohort")
        require(
            batch and len({(r["group"], r["key"]) for r in batch}) == len(batch),
            "Missing or duplicate cases",
        )
        require(
            all(0 < r["bytes"] <= cap and r["times"] for r in batch),
            "Invalid session budget or timing",
        )
        totals = timing(batch)

        def score(part, arm):
            return dict(
                complete=sum(r[arm]["complete"] for r in part),
                hits=sum(len(r[arm]["hits"]) for r in part),
                useful=sum(r[arm]["useful"] for r in part),
                count=sum(r[arm]["count"] for r in part),
            )

        arms = {a: score(batch, a) for a in ("connected", "planned", "candidate")}
        losses = []
        changes = []
        waste = 0
        bad = []
        for group in sorted(groups) + ["all"]:
            part = [r for r in batch if group == "all" or r["group"] == group]
            a = score(part, "connected")
            b = score(part, "candidate")
            if not b["count"] or b["useful"] * a["count"] < a["useful"] * b["count"]:
                bad.append(group)
        for r in batch:
            base = r["connected"]
            candidate = r["candidate"]
            old = {
                tuple(pin) for arm in ("connected", "planned") for pin in r[arm]["hits"]
            }
            missed = old - set(map(tuple, candidate["hits"]))
            name = r["group"] + "/" + r["key"]
            if missed:
                losses.append([name, sorted(missed)])
            if candidate != base or candidate != r["planned"]:
                changes.append(name)
            if r["group"] != "fresh" and base["complete"]:
                waste += max(0, candidate["count"] - base["count"])
        gates = dict(
            no_lost_pins=not losses,
            precision=not bad,
            latency=totals["request_p95_ms"] <= 100
            and totals["question_p95_ms"] <= 200,
        )
        if full:
            min_complete, min_hits, useful, count, max_extra = TARGETS[cap]
            require(
                (arms["connected"]["useful"], arms["connected"]["count"])
                == (useful, count)
                and (arms["planned"]["complete"], arms["planned"]["hits"])
                == (min_complete, min_hits),
                "Frozen baseline mismatch",
            )
            gates.update(
                complete=arms["candidate"]["complete"] >= min_complete,
                exact=arms["candidate"]["hits"] >= min_hits,
                extra=waste <= max_extra,
            )
        out.append(
            dict(
                cap=cap,
                cases=len(batch),
                arms=arms,
                losses=losses,
                changed=changes,
                extra=waste,
                precision_failures=bad,
                gates=gates,
                **totals,
            )
        )
    return out
