"""Local candidate launcher. No mutation of installed server paths or Git hooks."""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from nexa_code.config import DEFAULT_CONFIG_PATH, load_config
from experimental.local_storage import check_path

from .navigator.maintenance import configure, health, repair, resolve
from .navigator.managed import ManagedServer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--home", type=Path, default=Path.home() / ".local/share/nexa-code/managed/v1"
    )
    sub = parser.add_subparsers(dest="action", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument(
        "--additional-registry",
        type=Path,
        action="append",
        default=[],
        metavar="PATH",
        help="Serve a second local registry under its own repository policy",
    )
    for name in ("health", "refresh"):
        p = sub.add_parser(name)
        for arg in ("repo", "workspace", "sha", "ref"):
            p.add_argument("--" + arg)
        if name == "refresh":
            p.add_argument(
                "--manifest", type=Path, help="Explicit collection for this commit"
            )
            p.add_argument(
                "--if-current",
                action="store_true",
                help="Skip a superseded Git event after waiting for the writer",
            )
            p.add_argument(
                "--when-active",
                action="store_true",
                help="Defer navigation for idle checkouts until first investigation",
            )
    opt = parser.parse_args()
    if getattr(opt, "if_current", False) and not (opt.workspace and opt.sha):
        parser.error("--if-current requires --workspace and --sha")
    if getattr(opt, "when_active", False) and (not opt.if_current or opt.manifest):
        parser.error("--when-active requires --if-current and no manifest")
    if opt.action == "serve" and len(opt.additional_registry) > 1:
        serve.error("Only one additional registry is supported")
    os.umask(0o077)
    home = configure(opt.home, create=opt.action != "health")
    registry = (
        Path(os.environ.get("NEXA_CODE_CONFIG", DEFAULT_CONFIG_PATH))
        .expanduser()
        .absolute()
    )
    check_path(registry)
    cfg = load_config(registry)
    if opt.action == "serve":
        if not opt.additional_registry:
            server = ManagedServer(home / "context", cfg, route=True, registry=registry)
        else:
            from .navigator.registry_router import RegistryRouter

            server = RegistryRouter(
                home / "context", registry, cfg, opt.additional_registry[0]
            )
        try:
            server.serve_stdio()
        finally:
            server.close()
    else:
        try:
            rev = resolve(
                cfg, workspace=opt.workspace, repo=opt.repo, sha=opt.sha, ref=opt.ref
            )
        except (ValueError, FileNotFoundError, subprocess.CalledProcessError) as exc:
            cause = exc.__cause__ or exc
            if opt.action != "health" or not (
                isinstance(cause, FileNotFoundError)
                or isinstance(cause, subprocess.CalledProcessError)
                and "rev-parse" in cause.cmd
            ):
                raise
            print(
                json.dumps(
                    dict(
                        repo=opt.repo,
                        sha=None,
                        requested_sha=opt.sha,
                        requested_ref=opt.ref,
                        git="unavailable",
                        source="unknown",
                        navigation="unknown",
                        context="unknown",
                        last_preparation=None,
                        storage_bytes={},
                        repair_reasons=["git_unavailable"],
                    )
                )
            )
            return
        result = {}
        if opt.action == "refresh":
            result = repair(
                rev,
                manifest=opt.manifest,
                when_active=opt.when_active,
                current_workspace=opt.workspace if opt.if_current else None,
            )
            if "skipped" in result:
                print(json.dumps(dict(repo=rev.repo, sha=rev.sha, **result)))
                return
        print(json.dumps({**health(rev, home / "context"), **result}))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        sys.exit(f"Managed profile unavailable: {exc}")
