"""Read completed signed-in trials offline. No model calls or promotion."""

import json
from collections import Counter, defaultdict

from .inputs import read, verified, check_path
from .metrics import CAPS, quantile, require, timing, evidence
from .replay import check_charge, inspected, lines, selected_spans
from .runner import check_pin, requests

PROJECTS = ("code", "nexa", "inference")


def status(root):
    q = check_path(root / "qual")
    require(q.is_dir(), "Missing qualification directory")
    attempts = [read(p) for p in (q / "attempts").glob("*.json")]
    ids = {(x["key"], x["v"], x["cap"]) for x in attempts}
    require(
        len(ids) == len(attempts) == len({x["thread"] for x in attempts}),
        "Duplicate attempt or thread",
    )
    return dict(
        attempts=len(ids),
        remaining=360 - len(ids),
        reviews=len(list((q / "grades").glob("*.json"))),
        over_budget=sum(x["bytes"] > x["cap"] for x in attempts),
        unverified=True,
    )


def validate_grade(r, g, i):
    require(
        str(g["id"]) == str(i) and type(g["full"]) is type(g["wrong"]) is bool,
        "Invalid blind grade",
    )
    require(
        len(g["direct"]) == r["n"] == len(r["valid"])
        and all(type(t) is bool for t in g["direct"] + r["valid"]),
        "Citation count mismatch",
    )
    full = bool(g["full"] and not g["wrong"] and r["valid"] and all(r["valid"]))
    direct = sum(a and b for a, b in zip(r["valid"], g["direct"]))
    require(
        r["full"] == full and r["wrong"] == g["wrong"] and r["direct"] == direct,
        "Grade differs from blind response",
    )


def delivered(attempt, repo, sha):
    """Separate initial inspected source from follow-ups, ignoring addresses."""
    pages = attempt.get("pages")
    if pages:
        require(
            len(pages)
            == len(attempt["actions"])
            == len(attempt["elapsed"])
            == len(attempt["times"])
            <= 4,
            "Page ledger mismatch",
        )
        for i, page in enumerate(pages):
            check_pin(page, repo, sha)
            if i:
                action = attempt["actions"][i - 1]
                require(
                    action["action"] == page["read"]
                    and attempt["elapsed"][i - 1]
                    <= action["offset"]
                    <= attempt["elapsed"][i] - attempt["times"][i],
                    "Missing prior decision",
                )
        return pages[0]["items"], [item for page in pages[1:] for item in page["items"]]
    d, page = attempt.get("legacy", attempt)["data"]
    check_pin(d, repo, sha)
    if page:
        check_pin(page, repo, sha)
    follow = []
    if "follow" in attempt:
        choice = attempt["actions"][0]
        require(choice["offset_ms"] < attempt["returned_ms"], "Late decision")
        check_pin(choice, repo, sha)
        follow = [
            s[:4]
            for s in selected_spans(requests(page, choice), attempt["follow"], choice)
        ]
    return inspected(d, page), follow


def check_attempt(a, logged):
    actions = a["actions"]
    require(
        actions
        and actions == logged
        and actions[-1]["action"] == "stop"
        and all(act["reason"].strip() for act in actions)
        and all(act["action"] != "stop" for act in actions[:-1]),
        "Decision ledger mismatch",
    )
    pages = a.get("pages")
    if not pages:
        pages = list(a.get("legacy", a)["data"])
        if "follow" in a:
            pages.append(a["follow"])
        require(len(actions) == 1 + ("follow" in a), "Unexpected legacy action")
    check_charge(pages, a["bytes"], a["cap"])


def receipt(root, version):
    q = check_path(root / "qual")
    versions = (15, 16, version)
    require(version > 16, "Expected a candidate after dev16")
    verified(
        root,
        [
            "before",
            "repos.json",
            "candidate.sha256",
            "qual/questions.json",
            "qual/keys.json",
            "qual/input.before",
            "qual/input.after",
            "qual/run.log",
            "qual/actions.jsonl",
        ],
    )
    require(
        (root / "before").read_bytes()
        == (q / "input.before").read_bytes()
        == (q / "input.after").read_bytes(),
        "Qualification inputs changed",
    )
    require(
        "deterministic 360" in (q / "run.log").read_text().splitlines(),
        "Missing deterministic replay confirmation",
    )
    repos = read(root / "repos.json")
    questions = read(q / "questions.json")
    keys = read(q / "keys.json")
    require(
        set(keys) == set(questions) and len(keys) == 60, "Expected 60 matched questions"
    )
    counts = Counter((questions[k]["repo"], key["type"]) for k, key in keys.items())
    require(
        counts
        == {
            (repo, t): n
            for repo in PROJECTS
            for t, n in (("guard", 8), ("test", 6), ("chain", 6))
        },
        "Unexpected question mix",
    )
    files = [
        p
        for folder, pattern in (
            ("attempts", "*.json"),
            ("grades", "*.json"),
            ("grades", "*.raw"),
        )
        for p in (q / folder).glob(pattern)
    ]
    require(len(files) == 480, "Incomplete trial or extra submissions")
    expected = {
        f"qual/attempts/{k}-{v}-{c}.json" for k in keys for v in versions for c in CAPS
    }
    expected.update(f"qual/grades/{k}.{ext}" for k in keys for ext in ("json", "raw"))
    require(
        {str(p.relative_to(root)) for p in files} == expected, "Unexpected trial matrix"
    )
    verified(root, expected)
    ledger = defaultdict(list)
    for action in lines(q / "actions.jsonl"):
        ledger[action["key"], action["v"], action["cap"]].append(action)
    require(len(ledger) == 360, "Incomplete decision ledger")
    threads = set()
    models = set()
    rows = {}
    for k, key in keys.items():
        raw = read(q / "grades" / (k + ".raw"))
        threads.add(raw["thread"])
        grades = json.loads(
            raw["answer"]
            .strip()
            .removeprefix("```json")
            .removeprefix("```")
            .removesuffix("```")
        )
        results = read(q / "grades" / (k + ".json"))
        require(len(grades) == len(results) == 6, "Incomplete blind review")
        pins = {(p, n) for p, n, _ in key["pins"]}
        require(pins and len(pins) == len(key["pins"]), "Invalid pins")
        for i, r in enumerate(results):
            v, c = r["v"], r["c"]
            require(
                r["k"] == k
                and r["kind"] == key["type"]
                and v in versions
                and c in CAPS
                and (k, v, c) not in rows,
                "Missing or duplicate grade",
            )
            a = read(q / "attempts" / f"{k}-{v}-{c}.json")
            threads.add(a["thread"])
            models.add(a["model"])
            require(
                (a["key"], a["v"], a["cap"]) == (k, v, c)
                and 0 < a["bytes"] == r["bytes"] <= c,
                "Mismatched attempt or budget",
            )
            check_attempt(a, ledger.get((k, v, c)))
            times = a.get("times")
            if times is None:
                times = [a["discovery_ms"], a["ms"] - a["discovery_ms"]]
                if "extra_ms" in a:
                    times.append(a["extra_ms"])
            require(
                times == r["ms"]
                and sum(times) == r["total"]
                and r["submit_ms"] == a.get("submit_ms", a.get("submitted_ms")),
                "Timing mismatch",
            )
            hits = set(map(tuple, r["hits"]))
            require(
                len(hits) == len(r["hits"])
                and hits <= pins
                and r["pins"] == len(pins)
                and r["retrieved"] == (hits == pins)
                and 0 <= r["useful"] <= r["spans"],
                "Invalid retrieval grade",
            )
            repo = questions[k]["repo"]
            initial, extra = delivered(a, repo, repos[repo]["sha"])
            first = evidence(initial, key)
            observed = evidence(initial + extra, key)
            require(
                set(observed["hits"]) == hits
                and observed["count"] == r["spans"]
                and observed["useful"] == r["useful"],
                "Grade differs from delivered evidence",
            )
            validate_grade(r, grades[i], i)
            rows[k, v, c] = dict(
                r,
                repo=repo,
                times=times,
                usage=a.get("usage"),
                initial_hits=len(first["hits"]),
                initial_complete=first["complete"],
                accepted=[
                    v and d
                    for v, d in zip(r["valid"], grades[i]["direct"], strict=True)
                ],
            )
    require(
        len(threads) == 420 and all(threads) and len(models) == 1,
        "Expected 420 distinct threads with matched attempt models",
    )
    return rows


def decision_gates(s, base):
    return dict(
        supported=s["full"] >= max(45, base["full"]),
        multi=s["multi"] >= 24,
        citations=s["cited"] > 0 and s["direct"] * 100 >= 85 * s["cited"],
        no_false_claims=not s["wrong"],
        no_lost_pins=not s["losses"],
        precision=s["excerpts"] > 0
        and s["useful"] * base["excerpts"] >= base["useful"] * s["excerpts"],
        latency=s["request_p95_ms"] <= 100 and s["question_p95_ms"] <= 200,
    )


def compare(rows, version):
    summaries = []
    for cap in CAPS:
        for v in (15, 16, version):
            part = [r for (k, arm, c), r in rows.items() if c == cap and arm == v]
            require(len(part) == 60, "Incomplete benchmark")

            def total(field):
                return sum(r[field] for r in part)

            def median(field, accepted=False):
                values = [
                    r[field]
                    for r in part
                    if r[field] is not None and (not accepted or r["full"])
                ]
                return quantile(values, 0.5) if values else None

            s = dict(
                cap=cap,
                v=v,
                full=total("full"),
                multi=sum(r["full"] and r["kind"] != "guard" for r in part),
                direct=total("direct"),
                cited=total("n"),
                wrong=[r["k"] for r in part if r["wrong"]],
                exact=sum(len(r["hits"]) for r in part),
                pins=total("pins"),
                covered=total("retrieved"),
                initial_covered=total("initial_complete"),
                initial_hits=total("initial_hits"),
                follow_gained=sum(len(r["hits"]) > r["initial_hits"] for r in part),
                follow_closed=sum(
                    r["retrieved"] and not r["initial_complete"] for r in part
                ),
                useful=total("useful"),
                excerpts=total("spans"),
                follow=total("follow"),
                by_repo={
                    repo: sum(r["full"] for r in part if r["repo"] == repo)
                    for repo in PROJECTS
                },
                by_kind={
                    kind: sum(r["full"] for r in part if r["kind"] == kind)
                    for kind in ("chain", "guard", "test")
                },
                verified_ms=median("submit_ms", True),
                submitted_ms=median("submit_ms"),
                verified_per_minute=round(60000 * total("full") / total("submit_ms"), 3)
                if total("submit_ms")
                else None,
                response_bytes_per_verified=round(total("bytes") / total("full"), 1)
                if total("full")
                else None,
                model_tokens=sum(r["usage"]["totalTokens"] for r in part)
                if all(r["usage"] for r in part)
                else None,
                attempt_seconds=round(total("submit_ms") / 1000, 2),
                first_evidence_ms=median("first_ms"),
                first_pin_ms=median("first_hit_ms"),
                losses={},
                failed_with_all_pins=[
                    r["k"] for r in part if not r["full"] and r["retrieved"]
                ],
                failed_missing_pins=[
                    r["k"] for r in part if not r["full"] and not r["retrieved"]
                ],
                supported_without_all_pins=[
                    r["k"] for r in part if r["full"] and not r["retrieved"]
                ],
                gained=[],
                lost=[],
                **timing(part),
            )
            for r in part:
                k = r["k"]
                b = rows[k, 15, cap]
                lost = [a for a in b["hits"] if a not in r["hits"]]
                if lost:
                    s["losses"][k] = lost
                if r["full"] != b["full"]:
                    s["gained" if r["full"] else "lost"].append(k)
            if v == 15:
                base = s
            s["gates"] = decision_gates(s, base)
            summaries.append(s)
    return summaries
