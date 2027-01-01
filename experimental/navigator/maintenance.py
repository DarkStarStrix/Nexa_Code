"""Admission, publication and bounded maintenance of a single local revision."""

import fcntl
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from nexa_code.index import build_index, db_path, identity
from nexa_code.repository import Revision
from nexa_code.workspace import workspace_revision

from experimental.local_storage import (
    CloudPlaceholder,
    check_path,
    local_db as local_db,
    local_only,
)
from experimental.prepare import prepare

from .context_index import key as context_key
from .context_index import location, prepare_manifest
from .projection import path_for, prepared_for, source_device
from .retention import admit, recently_used


def configure(home, *, create=True):
    """The opt-in launcher never inherits the installed server's writable paths."""
    local_only()
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    home = Path(home).expanduser()
    if not home.is_absolute() or check_path(home, output=True) != home:
        raise ValueError("Use an absolute, local, non-redirected managed home")
    for path in (home, home / "nav", home / "context"):
        if check_path(path, output=True) != path:
            raise ValueError("Redirected managed storage")
        if create:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        elif not path.exists():
            continue
        info = path.stat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
        ):
            raise PermissionError("Managed directories must be private")
    os.environ["NEXA_CODE_INDEX_PATH"] = str(home / "source.sqlite")
    os.environ["NEXA_CODE_NAVIGATION_ROOT"] = str(home / "nav")
    os.environ.pop("NEXA_CODE_PREPARED_RANK_DB", None)
    return home


def resolve(config, *, workspace=None, repo=None, sha=None, ref=None):
    if not workspace and not (repo and (sha or ref)):
        raise ValueError(
            "Provide a registered worktree or an explicit repository and revision"
        )
    if workspace is not None:
        repo, head = workspace_revision(config, repo, workspace)
    else:
        head = None
    if ref is not None:
        if (
            sha is not None
            or not isinstance(ref, str)
            or not ref.startswith(("refs/heads/", "refs/remotes/", "refs/tags/"))
        ):
            raise ValueError("Select a full local ref or a commit, never both")
        root = Revision.at_head(config, repo)
        root.git("check-ref-format", ref)
        sha = root.git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
    if sha is None:
        sha = head
    return (
        Revision(config, repo, sha)
        if sha is not None
        else Revision.at_head(config, repo)
    )


def _receipt_path(rev):
    path = db_path(rev.config).with_suffix(f".{context_key(rev)}.prepare.json")
    if check_path(path, output=True) != path:
        raise OSError("Redirected preparation receipt")
    return path


def _record(rev, state, reason):
    path = _receipt_path(rev)
    entry = dict(
        snapshot=context_key(rev),
        status=state,
        reason=reason,
        finished_ns=time.time_ns(),
    )
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / "receipt"
        stage.write_text(json.dumps(entry), encoding="utf-8")
        stage.chmod(0o600)
        os.replace(stage, path)


def _last_preparation(rev):
    path = _receipt_path(rev)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
            or info.st_size > 1024
        ):
            raise ValueError("Invalid preparation receipt")
        entry = json.loads(stream.read(1025))
    if (
        not isinstance(entry, dict)
        or set(entry) != {"snapshot", "status", "reason", "finished_ns"}
        or entry["snapshot"] != context_key(rev)
        or entry["status"] not in ("ready", "failed")
        or type(entry["finished_ns"]) is not int
        or not isinstance(entry["reason"], str)
    ):
        raise ValueError("Mismatched preparation receipt")
    return entry


def _size(path):
    return path.stat().st_size if path.is_file() else 0


def _probe_source(rev, path, status, cached):
    """Never create WAL sidecars on a cold diagnostic or ignore committed WAL rows."""
    wal = _size(Path(str(path) + "-wal"))
    status["storage_bytes"]["source"] = _size(path) + wal
    if not path.exists():
        return
    if not path.is_file() or _size(Path(str(path) + "-journal")):
        raise OSError("Index is not a regular file or needs journal recovery")
    if wal and not Path(str(path) + "-shm").is_file():
        raise OSError("Live index needs a local WAL reader")
    uri = path.as_uri() + ("?mode=ro" if wal else "?mode=ro&immutable=1")
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        row = db.execute(
            "SELECT id FROM snapshots WHERE (repo,root,sha,policy)=(?,?,?,?)",
            identity(rev),
        ).fetchone()
        if row is None:
            return
        status["source"] = "ready"
        nav = local_db(path_for(rev))
        status["storage_bytes"]["navigation"] = _size(nav)
        if not nav.is_file():
            status["navigation"] = "missing"
        elif cached is not None and cached.prepared is not None and cached.current(rev):
            status["navigation"] = "ready"
        elif prepared_for(rev, db, row[0]) is None:
            status["navigation"] = "mismatch"
        else:
            status["navigation"] = "ready"


def health(rev, root=None, cached=None):
    status = dict(
        repo=rev.repo,
        sha=rev.sha,
        policy=identity(rev)[-1],
        git="ready",
        source="missing",
        navigation="pending",
        storage_bytes=dict(source=None, navigation=None),
        last_preparation=None,
        repair_reasons=[],
    )
    reasons = status["repair_reasons"]
    try:
        _probe_source(rev, local_db(db_path(rev.config)), status, cached)
    except (OSError, sqlite3.Error, ValueError) as exc:
        part = "navigation" if status["source"] == "ready" else "source"
        status[part] = "unavailable"
        if isinstance(exc, CloudPlaceholder):
            reasons.append(f"{part}_cloud_placeholder")
    for part in ("source", "navigation"):
        if status[part] not in ("ready", "pending"):
            reasons.append(f"{part}_{status[part]}")
    if root is not None:
        status["storage_bytes"]["context"] = None
        try:
            path = local_db(location(root, rev))
            status["storage_bytes"]["context"] = _size(path)
            status["context"] = "missing"
            if path.is_file():
                with closing(
                    sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
                ) as db:
                    valid = db.execute("SELECT snapshot FROM meta").fetchone() == (
                        context_key(rev),
                    )
                    status["context"] = "ready" if valid else "mismatch"
        except (sqlite3.Error, OSError, ValueError) as exc:
            status["context"] = "unavailable"
            if isinstance(exc, CloudPlaceholder):
                reasons.append("context_cloud_placeholder")
        if status["context"] in ("unavailable", "mismatch"):
            reasons.append("context_" + status["context"])
    try:
        status["last_preparation"] = _last_preparation(rev)
    except (OSError, ValueError, RecursionError):
        reasons.append("receipt_unavailable")
    return status


def repair(rev, *, manifest=None, current_workspace=None, when_active=False):
    """The lock is shared with the hook entry point. Always recheck after waiting."""
    local_only()
    path = local_db(db_path(rev.config))
    check_path(path, output=True)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    lock = path.with_suffix(".maintenance.lock")
    with os.fdopen(
        os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+"
    ) as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        if current_workspace is not None:
            current = resolve(rev.config, workspace=current_workspace, repo=rev.repo)
            if current.sha != rev.sha:
                return dict(skipped="superseded", current_sha=current.sha)
        reason = "storage_unavailable"
        try:
            _receipt_path(rev)
            check_path(local_db(path_for(rev)), output=True)
            state = health(rev)
            if "unavailable" in state.values():
                raise OSError("Cannot safely access local storage")
            result = dict(reused=True, extracted_blobs=0, update_mode="cached")
            if state["navigation"] != "ready" or manifest is not None:
                reason = "insufficient_storage"
                result.update(admit(rev, shutil.disk_usage(path.parent).free))
            if state["source"] == "missing":
                reason = "source_failed"
                built = build_index(rev.config, rev.repo, rev.sha)
                for field in (
                    "update_mode",
                    "extracted_blobs",
                    "reused_entries",
                    "indexed_files",
                    "changed_paths",
                ):
                    result[field] = built[field]
                result["parse_failures"] = len(built["parse_failures"])
            reason = "source_origin_failed"
            source_device(path, path.stat(), register=True)
            if (
                current_workspace is not None
                and state["navigation"] == "ready"
                and manifest is None
            ):
                return result
            if when_active and not recently_used(current_workspace, path.parent):
                return dict(result, navigation_deferred=True, reused=False)
            if state["navigation"] != "ready":
                reason = "navigation_failed"
                prepared = prepare(rev.config, repo=rev.repo, sha=rev.sha)
                for field in (
                    "reused",
                    "prepare_ms",
                    "statement_blobs_reused",
                    "statement_blobs_extracted",
                ):
                    if field in prepared:
                        result[field] = prepared[field]
                if health(rev)["navigation"] != "ready":
                    raise ValueError("Publication validation failed")
            if manifest is not None:
                reason = "context_failed"
                manifest = Path(manifest).absolute()
                if check_path(manifest) != manifest:
                    raise ValueError("Redirected collection manifest")
                result["context_generation"] = prepare_manifest(
                    path.parent / "context", rev, manifest
                )
        except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError) as exc:
            try:
                _record(rev, "failed", reason)
            except (OSError, ValueError):
                exc.add_note("Could not publish preparation receipt")
            raise
        action = "reused" if result["reused"] else "published"
        _record(rev, "ready", "context_prepared" if manifest is not None else action)
        return result


class Maintenance:
    """One worker, bounded queue and failure cooldown. Only revision pins cross it."""

    def __init__(self, worker=repair):
        self.worker = worker
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="nexa-prepare")
        self.jobs = {}
        self.failed = {}

    def submit(self, rev):
        key = identity(rev)
        now = time.monotonic()
        for pin, f in list(self.jobs.items()):
            if f.done():
                del self.jobs[pin]
                if f.cancelled() or f.exception() is not None:
                    self.failed[pin] = now + 30
        self.failed = {k: v for k, v in self.failed.items() if v > now}
        if key in self.failed:
            raise ValueError("Repair failed recently. Check local index health.")
        if key not in self.jobs:
            if len(self.jobs) >= 8:
                raise ValueError("Maintenance queue full")
            self.jobs[key] = self.pool.submit(self.worker, rev)
        return self.jobs[key]

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=True)
