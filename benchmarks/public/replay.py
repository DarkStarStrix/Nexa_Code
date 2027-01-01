"""Reproduce one published comparison using a disposable copy of 0.6.3."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from .compare import SHAS, compare
from .fixture import ROOT

BASE = "0deffd12ad8836a74a3fa2f345c452ca9ced2090"
PUBLIC = ROOT / "benchmarks/public"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", choices=SHAS, required=True)
    parser.add_argument("--kib", type=int, choices=(8, 16), default=8)
    opts = parser.parse_args()
    suite = opts.compare
    panel, patterns = PUBLIC / "cases.json", None
    if suite != "original":
        panel = PUBLIC / "panels" / f"{suite}.json"
        patterns = PUBLIC / "panels" / f"{suite}-patterns.json"

    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="nexa-control-") as temp:
        root = Path(temp).resolve()
        archive = root / "control.tar"
        try:
            subprocess.run(
                [
                    "git",
                    "archive",
                    "--format=tar",
                    "-o",
                    archive,
                    BASE,
                    "--",
                    "experimental",
                    "artifacts/retrieval-definition-context/source/nexa_code",
                ],
                cwd=ROOT,
                check=True,
                env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1"),
            )
        except subprocess.CalledProcessError:
            parser.error(
                "Use a Git checkout containing 0.6.3. For a shallow clone run "
                "git fetch --depth=1 origin tag interactive-v0.6.3"
            )
        subprocess.run(["tar", "-xf", archive, "-C", root], check=True)
        report = compare(root, suite, panel, patterns, cap=opts.kib * 1024)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
