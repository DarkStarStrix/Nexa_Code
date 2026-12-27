"""Generate a separate, fail-closed self-evaluation registry before indexing."""

import argparse
from dataclasses import replace
import json
from pathlib import Path

from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.repository import Revision
from experimental.local_storage import check_path, local_only

# This policy is deliberately local to self-evaluation. Other repositories may
# have production modules called "history" or "results".
ARCHIVES = {
    "archive",
    "artifacts",
    "history",
    "verification",
    "results",
    "benchmarks",
    "evaluation",
    "frozen",
    "holdout",
    "answer_keys",
    "bench",
    "eval",
    "evals",
    "benchmark",
}
HARNESS = {
    "README.md",
    "AGENTS.md",
    "ITERATIONS.md",
    "history.py",
    "CONNECT.md",
    "CONTEXT.md",
    "serving-version-README.md",
    "history.csv",
    "connect_replay.py",
    "passage_replay.py",
    "decision_review.py",
    "control.py",
    "decisions.py",
    "freeze.py",
    "inspect_audit.py",
    "outline_trace.py",
    "pilot.py",
    "preview.py",
    "production.py",
    "qualify.py",
    "real.py",
    "related_audit.py",
    "replay.py",
    "scale.py",
    "score.py",
    "trial.py",
    "cases.py",
    "cases.json",
    "questions.json",
    "answers.json",
    "answer_key.json",
    "paired.csv",
    "scorecard.md",
    "context_probe.py",
    "interactive-0.6.md",
    "developer-workflow.md",
    "engineering-context-plan.md",
    "test_qualify.py",
}


def policy(root):
    base = CodeConfig(
        sources=[RegistrySource("self", root.resolve())], default_repo="self"
    )
    return replace(
        base,
        ignore_dirs=base.ignore_dirs | ARCHIVES,
        ignore_names=base.ignore_names | HARNESS,
        ignore_exts=base.ignore_exts | {".jsonl", ".bundle"},
    )


def preflight(rev):
    count = 0
    for entry in rev.entries():
        path = Path(entry.path)
        if (
            ARCHIVES.intersection(path.parts[:-1])
            or path.name in HARNESS
            or path.suffix in (".jsonl", ".bundle")
        ):
            raise ValueError(f"Evaluation input is searchable: {entry.path}")
        count += 1
    if not count:
        raise ValueError("No searchable implementation")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    local_only()
    cfg = policy(args.checkout)
    rev = Revision(cfg, "self", args.sha)
    count = preflight(rev)
    if args.output:
        args.output = check_path(args.output, output=True)
        if args.output.resolve().is_relative_to(rev.root):
            parser.error("Keep the evaluation registry outside the checkout")
        with args.output.open("x") as f:
            print(
                "code_index_path =",
                json.dumps(str(args.output.with_suffix(".sqlite"))),
                file=f,
            )
            for field in ("ignore_dirs", "ignore_names", "ignore_exts"):
                print(field, "=", json.dumps(sorted(getattr(cfg, field))), file=f)
            print(
                'default_repo = "self"\n[repositories.self]\npath =',
                json.dumps(str(rev.root), ensure_ascii=False),
                file=f,
            )
    print(json.dumps(dict(sha=rev.sha, searchable=count)))


if __name__ == "__main__":
    main()
