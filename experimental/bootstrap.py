"""Prepare the archived dependency locally. No installation or live configuration changes."""

import compileall
from hashlib import sha256
import os
import py_compile
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RUNTIME = "6e4a233ae288d9be141abbd0f1ce3ee938b438537bbde76d8e21cd56dc90cbdf"
PINNED = "986527ae75543b159f7ae420874679238d69a1e9dac712ea74e486d012461046"


def verify(folder, expected=PINNED):
    digest = sha256()
    for p in sorted((folder / "nexa_code").glob("*.py")):
        digest.update(p.name.encode() + b"\0" + sha256(p.read_bytes()).digest())
    if digest.hexdigest() != expected:
        raise ValueError("Unexpected runtime digest")


def prepare(source, *, frozen=False):
    dest = HERE / ".runtime-pin"
    if dest.exists():
        verify(dest)
        return
    if not (source / "nexa_code/_version.py").is_file():
        raise ValueError(
            "Provide the archived retrieval-definition-context/source directory"
        )
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        folder = Path(temp)
        (folder / "nexa_code").mkdir()
        for p in (source / "nexa_code").glob("*.py"):
            shutil.copyfile(p, folder / "nexa_code" / p.name)
        if not frozen:
            subprocess.run(
                ["git", "apply", "--no-index", str(HERE / "runtime-0.5.7.patch")],
                cwd=folder,
                check=True,
            )
        verify(folder, RUNTIME)
        subprocess.run(
            ["git", "apply", "--no-index", str(HERE / "runtime-pin.patch")],
            cwd=folder,
            check=True,
        )
        verify(folder)
        folder.rename(dest)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        prepare(Path(sys.argv[1]))
    elif source := os.environ.get("NEXA_CODE_057_SOURCE"):
        prepare(Path(source), frozen=True)
    else:
        prepare(HERE.parent / "artifacts/retrieval-definition-context/source")
    # The serving process runs with -B. Prepare validated bytecode once, locally.
    if not compileall.compile_dir(
        HERE / ".runtime-pin" / "nexa_code",
        quiet=1,
        workers=1,
        invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH,
    ):
        raise SystemExit("Could not prepare the local Python runtime")
