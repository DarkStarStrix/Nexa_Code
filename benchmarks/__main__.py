"""Local Nexa_Code benchmark entrypoint."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from experimental.local_storage import ACTIVE, local_only, check_path
from .inputs import load, fingerprint
from .metrics import summarize
from .replay import archived, cases, score
from .store import directory, execute
from .decisions import compare, receipt, status


def main():
    os.umask(0o077)
    local_only()
    parser = argparse.ArgumentParser(
        description="Serial code retrieval and offline decision scoring. No model calls."
    )
    parser.add_argument("--profile", type=Path, default=ACTIVE / "suite/profile.json")
    parser.add_argument(
        "--series",
        default="default",
        help="New label for an intentional fresh timing run",
    )
    parser.add_argument(
        "--json", action="store_true", help="Include per-case changes and losses"
    )
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("plan", help="Show reusable sessions without starting a server")
    sub.add_parser("smoke", help="Nine exposed questions at two budgets")
    sub.add_parser("replay", help="Smoke then full 300-question paired regression")
    for name, help_text in (
        ("rescore", "Validate a frozen seed archive offline"),
        ("status", "Count unverified attempts"),
        ("review", "Audit completed anonymous grades offline"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("root", type=Path)
        if name == "review":
            p.add_argument("--dev", required=True, type=int)
    args = parser.parse_args()
    if args.action == "status":
        report = status(args.root)
    elif args.action == "review":
        rows = compare(receipt(check_path(args.root), args.dev), args.dev)
        report = dict(
            stage="existing independent receipt",
            results=rows,
            passed=all(all(r["gates"].values()) for r in rows if r["v"] == args.dev),
        )
    else:
        profile = load(args.profile)
        identity, meta = fingerprint(profile)
        use_archive = (
            profile.get("archive")
            and args.series == "default"
            and args.action in (None, "plan", "replay")
        )
        if use_archive and args.action != "replay":
            archive = Path(profile["archive"])
            jobs = cases(profile, False)
            results = archived(check_path(archive), meta, jobs)
            if results.keys() != jobs.keys():
                raise ValueError("Incomplete archive")
            report = dict(
                fingerprint=identity,
                archive=str(archive),
                reusable=len(results),
                model_calls=0,
                replay_remaining=0,
                next="replay to rescore locally, or smoke for a live sample",
            )
        elif args.action == "rescore" or use_archive:
            jobs = cases(profile, False)
            results = archived(
                check_path(Path(profile["archive"]) if use_archive else args.root),
                meta,
                jobs,
            )
            rows = summarize(score(profile, jobs, results), True)
            if fingerprint(profile)[0] != identity:
                raise ValueError("Inputs changed during scoring")
            report = dict(
                stage="archive replay",
                measured=0,
                reused=len(jobs),
                results=rows,
                passed=all(all(r["gates"].values()) for r in rows),
            )
        else:
            report = execute(
                profile,
                identity,
                directory(identity, args.series),
                args.action or "plan",
            )
    if args.json or not ("results" in report or "stages" in report):
        print(json.dumps(report, indent=2))
    else:
        for stage in report.get("stages", [report]):
            label = (
                "smoke (retention and precision only)"
                if stage["stage"] == "smoke"
                else stage["stage"]
            )
            print(label, "PASS" if stage["passed"] else "HOLD", end=" ")
            if "reused" in stage:
                print(f"{stage['measured']} new, {stage['reused']} reused", end="")
            print()
            for row in stage["results"]:
                summary = row.get("arms", {}).get("candidate")
                if summary:
                    line = f"{summary['complete']}/{row['cases']} complete, {summary['hits']} pins, {summary['useful']}/{summary['count']} relevant excerpts"
                else:
                    line = f"dev{row['v']} {row['full']}/60 supported, {row['multi']}/36 linked, {row['direct']}/{row['cited']} direct citations, {len(row['wrong'])} alarms"
                print(
                    f"  {row['cap'] // 1024} KiB  {line}, {row['mean_bytes']} B, p95 {row['request_p95_ms']:.1f}/{row['question_p95_ms']:.1f} ms (call/session)"
                )
                if not summary and row["v"] == args.dev:
                    print(
                        f"    Follow-ups added pinned lines in {row['follow_gained']}/{row['follow']} investigations and completed the reference set in {row['follow_closed']}."
                    )
                    print(
                        f"    {row['verified_per_minute']} supported decisions/min, {row['response_bytes_per_verified']} response bytes per supported decision (all attempts)."
                    )
                    print(
                        f"    Incomplete with missing pins {len(row['failed_missing_pins'])}, with all pins {len(row['failed_with_all_pins'])}. Gained {len(row['gained'])}, lost {len(row['lost'])} decisions vs dev15."
                    )
                failed = [
                    k
                    for k, ok in row["gates"].items()
                    if not ok and not (stage["stage"] == "smoke" and k == "latency")
                ]
                if failed:
                    print("   failed", ", ".join(failed))
    return 0 if report.get("passed", True) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        EOFError,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"Invalid or incomplete benchmark: {exc}", file=sys.stderr)
        sys.exit(2)
