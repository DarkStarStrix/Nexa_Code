"""Prepare the archived dependency locally. No installation or live configuration changes."""

import compileall
from hashlib import sha256
import py_compile
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RUNTIME = "6e4a233ae288d9be141abbd0f1ce3ee938b438537bbde76d8e21cd56dc90cbdf"


def verify(folder):
    digest = sha256()
    for p in sorted((folder / "nexa_code").glob("*.py")):
        digest.update(p.name.encode() + b"\0" + sha256(p.read_bytes()).digest())
    if digest.hexdigest() != RUNTIME:
        raise ValueError("Runtime differs from the frozen 0.5.7 source")


def prepare(source):
    dest = HERE / ".runtime"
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
        subprocess.run(
            ["git", "apply", "--no-index", str(HERE / "runtime-0.5.7.patch")],
            cwd=folder,
            check=True,
        )
        verify(folder)
        folder.rename(dest)


if __name__ == "__main__":
    prepare(
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else HERE.parent / "artifacts/retrieval-definition-context/source"
    )
    # The serving process runs with -B. Prepare validated bytecode once, locally.
    if not compileall.compile_dir(
        HERE / ".runtime" / "nexa_code",
        quiet=1,
        workers=1,
        invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH,
    ):
        raise SystemExit("Could not prepare the local Python runtime")
