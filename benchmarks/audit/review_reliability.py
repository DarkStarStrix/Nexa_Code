"""Only after collection, compare the recorded single hops with development pins."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path

from experimental.local_storage import ACTIVE, check_path, local_only
from benchmarks.inputs import digest, dump, fingerprint, load, read
from benchmarks.metrics import COHORTS, evidence, quantile, require
from benchmarks.replay import source
from benchmarks.store import restore
from . import reliability as study


def summarize(rows, keys):
    totals = Counter()
    navigation = []
    for row in rows:
        key = keys[row["group"]][row["key"]]
        seed = None
        more = []
        for call in row["events"]:
            if call["op"] in ("packet", "gap"):
                continue
            navigation.append(call["ms"])
            if not call["ok"]:
                continue
            reply = call["reply"]
            if call["op"] == "seed":
                seed = reply["items"]
            else:
                more.extend(reply["items"])
                totals["links"] += bool(reply.get("links"))
                if not reply.get("links"):
                    # Keep mutually exclusive reasons. Additional flags can co-occur.
                    if "work_cap" in reply["gaps"]:
                        totals["no_link_at_work_cap"] += 1
                    elif "unresolved_binding" in reply["gaps"]:
                        totals["no_link_with_unresolved_binding"] += 1
                    else:
                        totals["other_no_link"] += 1
        before = evidence(seed or [], key)
        after = evidence((seed or []) + more, key)
        totals.update(
            sessions=1,
            refs=len(key["pins"]),
            seed_pins=len(before["hits"]),
            seed_complete=before["complete"],
            after_pins=len(after["hits"]),
            after_complete=after["complete"],
            additional_source=bool(more),
            improved=after["hits"] != before["hits"],
        )
    return dict(
        totals=totals,
        source_requests=len(navigation),
        source_p95_ms=quantile(navigation),
        source_p99_ms=quantile(navigation, 0.99),
    )


def review(profile_path, folder, checksum):
    local_only()
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    folder = check_path(folder)
    require(
        folder.parent == ACTIVE and digest(folder / "results.gz") == checksum,
        "Expected private receipt",
    )
    results = restore(folder / "results.gz")
    profile = load(profile_path)
    jobs = study.panel(profile)
    files = results["files"]

    def opened(name):
        path = folder / name
        require(digest(path) == files[name], "Cell changed")
        return restore(path)

    plan = opened("plan.gz")
    require(
        plan["candidate"] == fingerprint(profile)[0]
        and plan["protocol"] == digest(Path(study.__file__))
        and plan["panel"] == sha256(dump(jobs).encode()).hexdigest(),
        "Unmatched collection",
    )
    rows = []
    for repo, questions in sorted(jobs.items()):
        opt = profile["repos"][repo]

        def git_lines(path):
            return source(profile["git"], opt["root"], opt["sha"], path)

        for i, (group, key, question) in enumerate(questions):
            row = opened(f"{repo}-{i:03d}.gz")
            require(
                (row["repo"], row["group"], row["key"]) == (repo, group, key),
                "Unmatched case",
            )
            seen = set()
            for event in row["events"]:
                if not event["ok"]:
                    continue
                page = event["reply"]
                require(
                    (page["repo"], page["sha"], page["scope"])
                    == (repo, opt["sha"], ""),
                    "Wrong pin",
                )
                if event["op"] == "packet":
                    # The transport checked the token before redacting it.
                    require(
                        "packet" not in page
                        and page["question"] == question
                        and page["required_outcomes"] == study.REQUIRED
                        and page["ranges"],
                        "Unexpected label plan",
                    )
                    for _, path, first, last in page["ranges"]:
                        require(
                            0 < first <= last < first + len(seen)
                            and all((path, n) in seen for n in range(first, last + 1)),
                            "Unopened decision coordinates",
                        )
                elif event["op"] == "gap":
                    audit = page["audit"]
                    require(
                        audit["support_status"] == "not_assessed"
                        and audit["gaps"] == study.REQUIRED
                        and audit["citation_status"] == "none"
                        and not page["decision"]["citations"],
                        "Unproven outcome",
                    )
                else:
                    study.check_page(page, seen, git_lines)
            rows.append(row)
        source.cache_clear()
    require(
        len(files) == 301 and study.report(rows) == results["report"],
        "Summary mismatch",
    )
    keys = {g: read(Path(profile["reference"]) / g / "keys.json") for g in COHORTS}
    summary = summarize(rows, keys)
    require(fingerprint(profile)[0] == plan["candidate"], "Inputs changed")
    return dict(measured=results["report"], coverage=summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("receipt_folder", type=Path)
    parser.add_argument("results_sha256")
    args = parser.parse_args()
    print(
        json.dumps(
            review(args.profile, args.receipt_folder, args.results_sha256), indent=2
        )
    )
