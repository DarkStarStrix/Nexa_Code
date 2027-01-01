"""Space admission for a shared profile. Only published navigation is disposable."""

from contextlib import closing
from hashlib import sha256
import os
import sqlite3
import stat
import tempfile
import time

from nexa_code.index import db_path, identity
from experimental.local_storage import local_db
from .projection import MANAGED_CACHE_ID, path_for, path_for_pin


GIB = 1024**3
PROFILE_BUDGET = GIB
RECENT = 2
GRACE_SECONDS = 3600
WARM_SECONDS = 1800


def recently_used(workspace, home, *, mark=False):
    """An empty per-checkout hint. It never authorizes a read or selects a pin."""
    name = sha256(os.fsencode(os.path.realpath(workspace))).hexdigest()
    marker = home / ("recent-" + name)
    try:
        try:
            info = marker.lstat()
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_nlink != 1
            ):
                return False
            age = time.time() - info.st_mtime
        except FileNotFoundError:
            age = WARM_SECONDS
        if mark and (age >= 60 or age < 0):
            # Replace, never touch an arbitrary existing target.
            with tempfile.TemporaryDirectory(dir=home) as tmp:
                file = os.path.join(tmp, "recent")
                os.close(os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
                os.replace(file, marker)
        return 0 <= age < WARM_SECONDS
    except OSError:
        # A missing hint defers optional warming. Required reads still run.
        return False


def profile_bytes(home):
    """The profile has two flat cache directories. Never follow links or read bodies."""
    total = 0
    for directory in (home, home / "nav", home / "context"):
        if not directory.exists():
            continue
        if directory.is_symlink():
            raise OSError("Redirected cache directory")
        for path in directory.iterdir():
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
    return total


def _heads(rev):
    pins = {rev.sha}
    for block in rev.git("worktree", "list", "--porcelain", "-z").split(b"\0\0"):
        fields = dict(item.partition(b" ")[::2] for item in block.split(b"\0"))
        if b"worktree" not in fields or b"bare" in fields:
            continue
        if b"HEAD" not in fields:
            raise ValueError("Cannot verify active Git worktrees")
        pins.add(fields[b"HEAD"].decode("ascii"))
    return pins


def retire_navigation(rev):
    """Called under the maintenance lock. Preserve active and recent revision pins."""
    source = local_db(db_path(rev.config))
    if not source.is_file() or path_for(rev).parent != source.parent / "nav":
        return 0
    repo, root, _, policy = identity(rev)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as db:
        pins = db.execute(
            "SELECT sha FROM snapshots WHERE repo=? AND root=? AND policy=?",
            (repo, root, policy),
        ).fetchall()
    if len(pins) <= RECENT + 1:
        return 0
    protected = _heads(rev)
    candidates = []
    for (sha,) in pins:
        if sha in protected:
            continue
        path = path_for_pin(rev.config, (repo, root, sha, policy))
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if (
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and info.st_nlink == 1
        ):
            candidates.append((info.st_mtime_ns, path, sha, info))
    freed = 0
    for _, path, sha, info in sorted(candidates, reverse=True)[RECENT:]:
        if time.time() - info.st_mtime < GRACE_SECONDS:
            continue
        try:
            uri = local_db(path).as_uri() + "?mode=ro&immutable=1"
            with closing(sqlite3.connect(uri, uri=True)) as db:
                if db.execute("PRAGMA application_id").fetchone() != (
                    MANAGED_CACHE_ID,
                ):
                    continue
            if sha in _heads(rev) or not os.path.samestat(info, path.lstat()):
                continue
            path.unlink()
            freed += info.st_size
        except (OSError, sqlite3.Error):
            # Unreadable or busy caches still count towards storage admission.
            continue
    return freed


def admit(rev, free):
    home = db_path(rev.config).parent
    # Reserve at least one typical projection for temporary publication, even
    # with a new empty profile. This is an admission limit, not a disk quota.
    reserve = max(
        64 * 1024**2,
        max(
            (item.lstat().st_size for item in (home / "nav").glob("*.sqlite")),
            default=0,
        ),
    )
    if free < GIB + reserve:
        raise OSError("Insufficient space for preparation")
    freed = retire_navigation(rev)
    used = profile_bytes(home)
    if used + reserve > PROFILE_BUDGET:
        raise OSError("Managed index budget reached. Existing snapshots preserved.")
    return dict(profile_bytes_before=used, retired_bytes=freed)
