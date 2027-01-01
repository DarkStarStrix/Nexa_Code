"""Local-only policy shared by the development launcher and private replay tools."""

import os
from pathlib import Path
import stat
import sys

ACTIVE = Path.home() / ".local/share/nexa-code/benchmarks/active"
HISTORY = ".local-benchmark-runs"


class CloudPlaceholder(OSError):
    """File content is not available without materialization."""


def local_only() -> None:
    """Block materialization even inside SQLite and subprocesses on macOS."""
    if sys.platform != "darwin":
        return
    import ctypes

    # <sys/resource.h> IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES,
    # IOPOL_SCOPE_PROCESS, IOPOL_MATERIALIZE_DATALESS_FILES_OFF.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.setiopolicy_np(3, 0, 1) or libc.getiopolicy_np(3, 0) != 1:
        raise OSError(
            ctypes.get_errno(), "Cannot disable cloud downloads for benchmark"
        )


def check_path(path: Path, *, output: bool = False) -> Path:
    """Check both the supplied location and its target. Never read file contents."""
    resolved = path.resolve()
    for candidate in (path, resolved):
        parts = {part.casefold() for part in candidate.parts}
        if HISTORY in parts:
            raise ValueError(
                f"Historical benchmark path blocked: {path}. Stage a local input."
            )
        if output and ".local-releases" in parts:
            raise ValueError(f"Cannot write benchmark output into a release: {path}")
    try:
        info = resolved.stat()
    except FileNotFoundError:
        return resolved
    if getattr(info, "st_flags", 0) & getattr(stat, "SF_DATALESS", 0x40000000):
        raise CloudPlaceholder(
            f"Cloud placeholder blocked: {path}. Stage a local input."
        )
    return resolved


def check_index(path: Path) -> Path:
    base = check_path(path)
    for suffix in ("-wal", "-shm", "-journal"):
        check_path(base.with_name(base.name + suffix))
    return base


def active_root() -> Path:
    root = check_path(ACTIVE, output=True)
    if root != ACTIVE:
        raise ValueError(f"Refusing redirected active storage: {ACTIVE}")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = root.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError(f"Expected a private benchmark directory: {root}")
    return root


def local_db(path: Path) -> Path:
    """Reject redirected files and implicit SQLite reads outside local storage."""
    if check_index(path) != path or any(
        Path(str(path) + ext).is_symlink() for ext in ("-wal", "-shm", "-journal")
    ):
        raise OSError("Redirected database")
    return path
