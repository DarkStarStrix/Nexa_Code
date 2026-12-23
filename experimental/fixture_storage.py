"""Disk admission for benchmarks that build their own mutable Git fixtures."""

import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile

from experimental.local_storage import (
    ACTIVE,
    active_root,
    check_index,
    check_path,
    local_only,
)

GIB = 1024**3


def check_fixture_space(root: Path, index_name: str) -> None:
    """Require a fresh cache and headroom on the volume actually used."""
    root = check_path(root, output=True)
    limit = int(os.environ.get("NEXA_BENCHMARK_LIMIT_GIB", "6")) * GIB
    floor = int(os.environ.get("NEXA_BENCHMARK_FREE_GIB", "10")) * GIB
    if min(limit, floor) <= 0:
        raise ValueError("Storage limits must be positive whole GiB")
    if any(root.glob(index_name + "*")):
        raise FileExistsError("Fixture index already exists, use a fresh directory")
    if shutil.disk_usage(root).free < floor + GIB:
        raise OSError("Insufficient free space for benchmark and disk reserve")
    if root.is_relative_to(ACTIVE):
        seen = set()
        used = 0
        for folder, _, files in os.walk(ACTIVE, onerror=_raise):
            for name in files:
                info = (Path(folder) / name).lstat()
                if not stat.S_ISREG(info.st_mode):
                    continue
                if info.st_nlink > 1:
                    key = (info.st_dev, info.st_ino)
                    if key in seen:
                        continue
                    seen.add(key)
                used += info.st_blocks * 512
                if used + GIB > limit:
                    raise OSError("Benchmark storage budget exceeded")


def _raise(error):
    raise error


def launch(args: list[str]) -> None:
    # The trial verifier is frozen. Enforce policy before executing it or any
    # other development command, including children that open projections.
    local_only()
    for key in ("NEXA_CODE_INDEX_PATH", "NEXA_CODE_PREPARED_RANK_DB"):
        if value := os.environ.get(key):
            check_index(Path(value))
    if args[:2] == ["-m", "experimental.trial"]:
        if args[2:] == ["prepare"]:
            root = active_root()
            check_fixture_space(root, "trial.sqlite")
            trial = tempfile.mkdtemp(dir=root, prefix="trial-")
            args.append(trial)
            print(f"Trial directory: {trial}", file=sys.stderr, flush=True)
        elif len(args) >= 4:
            folder = check_path(Path(args[3]), output=True)
            if args[2] == "prepare":
                check_fixture_space(folder, "trial.sqlite")
            elif args[2] in ("navigate", "lookup"):
                check_index(folder.parent / "trial.sqlite")
    os.execv(sys.executable, [sys.executable, "-P", "-B", *args])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--launch"]:
        launch(sys.argv[2:])
    else:
        local_only()
        check_fixture_space(Path(sys.argv[1]).resolve(strict=True), "trial.sqlite")
