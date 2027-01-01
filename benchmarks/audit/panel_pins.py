"""Bind a new study to fresh commits without repinning historical evidence."""

from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess

from benchmarks.metrics import require
from benchmarks.qualification import _unique
from experimental.local_storage import check_index, check_path


def _git(profile, repo, *args):
    return subprocess.check_output(
        [
            profile["git"],
            "--no-replace-objects",
            "-C",
            profile["repos"][repo]["root"],
            *args,
        ],
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
    )


def panel_profile(history, manifest, expected):
    """Overlay only revision-specific inputs on a validated historical profile.

    Use the same sealed manifest for both readers. The normal fingerprint binds
    the actual index, projection and runtime. Warm-start validation checks the
    projection against the revision. Never feed this overlay to history replay.
    """
    raw = check_path(manifest).read_bytes()
    require(sha256(raw).hexdigest() == expected, "Panel pins changed")
    changes = json.loads(raw, object_pairs_hook=_unique)
    require(isinstance(changes, dict) and changes, "Expected panel pins")
    result = deepcopy(history)
    for repo, row in changes.items():
        require(repo in result["repos"] and isinstance(row, dict), "Unknown repository")
        prior = result["repos"][repo]
        fields = {"previous", "sha", "index", "catalog"}
        if "ranking" in prior:
            fields.add("ranking")
        require(
            row.keys() == fields and row["previous"] == prior["sha"], "Wrong anchor"
        )
        sha = row["sha"]
        require(
            isinstance(sha, str)
            and re.fullmatch("[0-9a-f]{40}", sha)
            and sha != prior["sha"],
            "Expected a new full commit",
        )
        require(
            _git(history, repo, "cat-file", "-t", sha).strip() == b"commit",
            "Expected a commit",
        )
        for name in sorted(fields - {"previous", "sha"}):
            path = Path(row[name])
            require(
                path.is_absolute()
                and check_index(path) == path
                and path.is_file()
                and not path.samefile(prior[name]),
                "Expected a separate prepared input",
            )
            prior[name] = str(path)
        prior["sha"] = sha
    return result


def _text(profile, repo, path):
    require(
        path.endswith(".py")
        and all(p and not p.startswith(".") for p in path.split("/"))
        and ":" not in path,
        "Expected a visible Python source path",
    )
    rev = profile["repos"][repo]["sha"]
    raw = _git(profile, repo, "cat-file", "blob", f"{rev}:{path}")
    return raw.split(b"\n")


def projection(history, panel, repo, paths):
    """Map historical lines across edits for the independent overlap reviewer.

    In a modified file count every identical stripped line as possibly exposed.
    Deleted files and renames require explicit review. New files must be
    screened for copies separately. Text changes alone cannot establish novelty.
    """
    old, new = (p["repos"][repo] for p in (history, panel))
    require(old["root"] == new["root"], "Repository mismatch")
    if old["sha"] == new["sha"]:
        return {}
    changed = _git(
        history,
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--name-only",
        "-z",
        old["sha"],
        new["sha"],
        "--",
        "*.py",
    )
    changed = {os.fsdecode(p) for p in changed.split(b"\0") if p}
    result = {}
    for path in sorted(set(paths) & changed):
        before = _text(history, repo, path)
        after = _text(panel, repo, path)
        positions = defaultdict(list)
        for n, line in enumerate(after, 1):
            if line.strip():
                positions[line.strip()].append(n)
        result[path] = {
            i: tuple(positions.get(line.strip(), ()))
            for i, line in enumerate(before, 1)
        }
    return result


def remap(mapping, positions):
    """Retain the historical question for review even if all its spans vanished."""
    mapped = set()
    for path, n in positions:
        if path not in mapping:
            mapped.add((path, n))
        else:
            require(n in mapping[path], "Invalid historical line")
            mapped.update((path, i) for i in mapping[path][n])
    return mapped
