"""Freeze existing open development inputs separately from the navigation process."""

import hashlib
import json
from pathlib import Path
import sys
import subprocess

from nexa_code import _version

CASES = (
    "state-1",
    "state-4",
    "rng",
    "validation",
    "telemetry",
    "upload",
    "quorum",
    "variation",
)


def freeze(source: Path, output: Path):
    # The open dataset loader imports the development runtime, not the control.
    raw = subprocess.check_output(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            "import json, sys; sys.path[:0]=sys.argv[1:]; from state_trials import SHA, inputs; "
            "print(json.dumps([SHA, list(inputs())]))",
            str(source.resolve()),
            *(
                str(source.resolve().parent / name)
                for name in ("source", "evaluation", "tests")
            ),
        ]
    )
    sha, rows = json.loads(raw)
    if _version.__version__ != "0.5.7":
        raise ValueError("Use the archived 0.5.7 runtime")
    package = Path(_version.__file__).parent
    files = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(package.glob("*.py"))
    }
    tasks = {name: (question, spans) for name, question, _, spans in rows}
    public = dict(
        repo="nexa",
        sha=sha,
        max_bytes=8192,
        max_calls=4,
        questions=[tasks[name][0] for name in CASES],
    )
    key = dict(
        required=[tasks[name][1] for name in CASES],
        controls=[0, 1],
        rubric="All required lines from the pinned tree. Check the decision and citations separately.",
        gate="Additional complete cross-module decisions, no lost complete controls.",
        version=_version.__version__,
        files=files,
    )
    for name, item in (("tasks", public), ("rubric", key)):
        payload = json.dumps(item, sort_keys=True, indent=2) + "\n"
        with (output / (name + ".json")).open("x") as out:
            out.write(payload)
        print(name, hashlib.sha256(payload.encode()).hexdigest())


if __name__ == "__main__":
    freeze(Path(sys.argv[1]), Path(sys.argv[2]))
