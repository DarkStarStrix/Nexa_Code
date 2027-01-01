"""Build only the published source snapshot, with a private, temporary Git environment."""

from functools import partial
import json
import os
from pathlib import Path
import subprocess
import sys

from benchmarks.metrics import require

ROOT = Path(__file__).resolve().parents[2]
MODULES = (
    "budget",
    "citation_ranges",
    "collection",
    "corpus",
    "discovery",
    "intent",
    "maintenance",
    "markdown",
    "mentions",
    "registry_router",
    "retention",
    "review_callers",
)
FILES = tuple(f"experimental/navigator/{name}.py" for name in MODULES)
SHA = "6f1868fb2340620c8cbdf538f13e2ef83414f682"


def environment(directory):
    # Allowlist avoids inheriting Git overrides, hooks, credentials or any live MCP settings.
    env = dict(
        PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
        HOME=str(directory),
        TMPDIR=str(directory),
        LANG="C",
        LC_ALL="C",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_NO_LAZY_FETCH="1",
        PYTHONNOUSERSITE="1",
        PYTHONHASHSEED="0",
        NEXA_CODE_CONFIG=str(directory / "registry.toml"),
    )
    for role in ("AUTHOR", "COMMITTER"):
        env.update(
            {
                f"GIT_{role}_DATE": "2000-01-01T00:00:00Z",
                f"GIT_{role}_NAME": "Benchmark",
                f"GIT_{role}_EMAIL": "benchmark@example.invalid",
            }
        )
    return env


def _git(repo, env, *args):
    return subprocess.check_output(["git", *args], cwd=repo, env=env, timeout=30)


def build(
    directory,
    env,
    *,
    root=ROOT,
    files=FILES,
    sha=SHA,
    message="Public source retrieval fixture",
):
    repo = directory / "source"
    repo.mkdir()

    git = partial(_git, repo, env)

    git("init", "-q", "--template=", "--object-format=sha1", "-b", "main")
    (repo / "experimental/navigator").mkdir(parents=True)
    for name in files:
        target = repo / name
        target.write_bytes((root / name).read_bytes().replace(b"\r\n", b"\n"))
        target.chmod(0o600)
    git("add", "--", *files)
    git("commit", "-qm", message)
    actual = git("rev-parse", "HEAD").decode().strip()
    require(actual == sha, f"Fixture differs from published source ({actual})")
    require(
        git("ls-files").decode().splitlines() == list(files), "Unexpected file list"
    )
    source = {}
    for name in files:
        raw = git("show", f"{sha}:{name}")
        require((repo / name).read_bytes() == raw, "Dirty fixture")
        source[name] = raw.decode().splitlines()
    Path(env["NEXA_CODE_CONFIG"]).write_text(
        f"[repositories.demo]\npath = {json.dumps(str(repo), ensure_ascii=False)}\n"
    )
    return repo, source


def verify(repo, env, *, sha=SHA):
    require(
        _git(repo, env, "rev-parse", "HEAD").decode().strip() == sha, "Fixture moved"
    )
    require(
        not _git(repo, env, "status", "--porcelain"),
        "Fixture changed during comparison",
    )
