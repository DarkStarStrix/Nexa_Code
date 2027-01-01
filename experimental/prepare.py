"""Prepare a published 0.5.7 index for the interactive server, outside request time."""

import argparse
import json
import fcntl
import time
from pathlib import Path
from nexa_code.config import load_config
from nexa_code.index import db_path, build_index, MissingIndex
from nexa_code.repository import Revision
from experimental.local_storage import check_path, local_only
from experimental.navigator.context_index import prepare_manifest
from experimental.navigator import Session
from experimental.navigator.search import Catalog
from experimental.navigator.projection import VERSION, path_for, publish


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo")
    parser.add_argument("--sha")
    parser.add_argument("--workspace")
    parser.add_argument(
        "--worktrees", action="store_true", help="Refresh active commits serially"
    )
    parser.add_argument("--context-root", type=Path)
    parser.add_argument(
        "--manifests", type=Path, help="Approved <sha>.json collections"
    )
    args = parser.parse_args()
    if args.worktrees:
        if (
            not args.repo
            or args.sha
            or args.workspace
            or bool(args.context_root) != bool(args.manifests)
        ):
            parser.error(
                "Supply --repo and optionally both --context-root and --manifests"
            )
        local_only()
        for result in worktrees(
            load_config(), args.repo, args.context_root, args.manifests
        ):
            print(json.dumps(result), flush=True)
        return
    if args.manifests or args.context_root:
        parser.error("Context collections require --worktrees")
    del args.worktrees, args.context_root, args.manifests
    print(json.dumps(prepare(load_config(), **vars(args))))


def worktrees(config, repo, context_root=None, manifests=None):
    """Maintenance only. Pin Git's inventory once, including detached worktrees."""
    source = Revision.at_head(config, repo)
    seen = set()
    for record in source.git("worktree", "list", "--porcelain", "-z").split(b"\0\0"):
        fields = dict(item.partition(b" ")[::2] for item in record.split(b"\0"))
        if b"prunable" in fields or b"HEAD" not in fields:
            continue
        sha = fields[b"HEAD"].decode("ascii")
        if sha in seen:
            continue
        seen.add(sha)
        try:
            result = prepare(config, repo=repo, sha=sha)
        except MissingIndex:
            build_index(config, repo, sha)
            result = prepare(config, repo=repo, sha=sha)
        if manifests is not None:
            source_file = check_path(manifests / (sha + ".json"))
            result["context"] = "no_manifest"
            if source_file.is_file():
                result["context"] = prepare_manifest(
                    context_root, Revision(config, repo, sha), source_file
                )
        yield result


def prepare(config, **target):
    start = time.monotonic()
    session = Session(config, **target)
    path = path_for(session.rev)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Serialize refreshes across worktrees. A queued duplicate reuses the winner.
    with (
        path.parent / db_path(config).with_suffix(f".navigator-v{VERSION}.lock").name
    ).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        catalog = Catalog(session.rev)
        if not catalog.prepared:
            publish(catalog)
        return dict(
            repo=session.rev.repo,
            sha=session.rev.sha,
            definitions=len(catalog.nodes),
            reused=catalog.prepared is not None,
            bytes=path.stat().st_size,
            prepare_ms=round(1000 * (time.monotonic() - start), 2),
            **getattr(catalog, "statement_counts", {}),
        )


if __name__ == "__main__":
    main()
