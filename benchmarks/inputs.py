"""Private profile and receipt validation. Never copy indexes or scan historical storage."""

from pathlib import Path
import hashlib
import json
import subprocess
import platform
import sys
from experimental.local_storage import check_path, check_index

from .metrics import require, COHORTS


def dump(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(path):
    with check_path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(check_path(path).read_bytes())


def verified(root, names):
    root = check_path(root)
    manifest = {}
    for line in check_path(root / "SHA256SUMS").read_text().splitlines():
        h, p = line.split("  ", 1)
        key = p.removeprefix("./")
        require(key not in manifest, "Duplicate manifest entry")
        manifest[key] = h
    for name in names:
        p = check_path(root / name)
        require(
            p.is_relative_to(root) and name in manifest and digest(p) == manifest[name],
            f"Receipt mismatch: {name}",
        )
    return {n: manifest[n] for n in names}


def load(path):
    profile = read(path)
    require(
        set(profile["repos"]) == {"nexa", "code", "inference"},
        "Expected all three pinned projects",
    )
    ref = Path(profile["reference"])
    verified(ref, ["repos.json"])
    expected = read(ref / "repos.json")
    for repo, opts in profile["repos"].items():
        require(
            expected[repo] == {k: opts[k] for k in ("root", "sha")},
            "Different checkout or revision",
        )
        require(
            len(opts["sha"]) == 40
            and all(c in "0123456789abcdef" for c in opts["sha"]),
            "Expected full commit SHA",
        )
        check_index(Path(opts["index"]))
        subprocess.run(
            [
                profile["git"],
                "-C",
                opts["root"],
                "cat-file",
                "-e",
                opts["sha"] + "^{commit}",
            ],
            check=True,
        )
    return profile


def fingerprint(profile):
    root = check_path(Path(profile["candidate"]))
    files = [
        *root.joinpath("experimental/navigator").rglob("*.py"),
        *root.joinpath("experimental/.runtime-pin").rglob("*.py"),
        *root.joinpath("experimental").glob("*.py"),
    ]
    require(
        root.joinpath("experimental/.runtime-pin/nexa_code/_version.py").is_file(),
        "Missing candidate runtime",
    )
    source = {str(p.relative_to(root)): digest(p) for p in files}
    # Older archive manifests compare Python files only. Bind both launchers
    # to live replay identity separately, including absence in older builds.
    launchers = {}
    for name in ("experimental/run", "experimental/serve"):
        path = check_path(root / name)
        launchers[name] = digest(path) if path.exists() else None
    suite = {
        p.name: digest(p)
        for p in Path(__file__).parent.glob("*.py")
        if not p.name.startswith("test_") and p.name != "decisions.py"
    }
    pins = {}
    for repo, opts in profile["repos"].items():
        index = check_index(Path(opts["index"]))
        catalog = check_index(Path(opts["catalog"]))
        require(
            list(catalog.parent.glob(index.name + ".navigator-*.sqlite")) == [catalog],
            "Expected a single prepared catalog",
        )
        paths = [index, Path(opts["config"]), catalog]
        if opts.get("ranking"):
            paths.append(check_index(Path(opts["ranking"])))
        wal = check_path(Path(str(index) + "-wal"))
        if wal.exists() and wal.stat().st_size:
            paths.append(wal)
        for secondary in paths[2:]:
            for suffix in ("-wal", "-journal"):
                side = check_path(Path(str(secondary) + suffix))
                require(
                    not side.exists() or not side.stat().st_size,
                    "Unfrozen auxiliary database",
                )
        for p in paths:
            if str(p) not in pins:
                pins[str(p)] = digest(p)
    refs = verified(
        Path(profile["reference"]),
        [
            g + "/" + f
            for g in COHORTS
            for f in ("questions.json", "keys.json", "runs.jsonl", "raw.json.gz")
        ],
    )
    choices = verified(
        Path(profile["choices"]),
        [g + "/" + f for g in COHORTS for f in ("reviewed.jsonl", "questions.json")],
    )
    require(
        all(
            choices[g + "/questions.json"] == refs[g + "/questions.json"]
            for g in COHORTS
        ),
        "Decision questions differ from reference",
    )
    identity = dict(
        suite=suite,
        source=source,
        launchers=launchers,
        profile=profile,
        pins=pins,
        refs=refs,
        choices=choices,
        runtime=[
            sys.version,
            sys.executable,
            platform.machine(),
            platform.release(),
            digest(Path(profile["git"])),
        ],
    )
    return hashlib.sha256(dump(identity).encode()).hexdigest(), identity
