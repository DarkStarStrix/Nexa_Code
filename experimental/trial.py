"""Freeze and run an isolated edit comparison on the archived retrieval package."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from nexa_code import _version
from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.index import build_index
from experimental.navigator.server import Navigator

ORDER = "ABCBCACAB"
TASK = """Add an optional TOML ignore_prefixes list of nonempty strings. Ignore files whose basename starts with one of these literal case-sensitive prefixes in committed tree reads and indexing. Preserve ordinary eligible files, existing exclusions and default behavior. Order and duplicates must not change cache identity. Different sets must not share snapshots. No dependencies or tests to add. Edit only the assigned fixture."""


def git(folder, *args):
    return subprocess.check_output(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "user.name=Trial",
            "-c",
            "user.email=trial@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=folder,
        text=True,
        stderr=subprocess.PIPE,
    ).strip()


def config(root):
    os.environ["NEXA_CODE_INDEX_PATH"] = str(root / "trial.sqlite")
    return CodeConfig(
        sources=[RegistrySource("trial", root / "baseline")], default_repo="trial"
    )


def prepare(root):
    base = root / "baseline"
    base.mkdir()
    package = Path(_version.__file__).resolve().parent
    if _version.__version__ != "0.5.7":
        raise ValueError("Expected 0.5.7")
    (base / "nexa_code").mkdir()
    for file in package.glob("*.py"):
        shutil.copyfile(file, base / "nexa_code" / file.name)
    git(base, "init", "-b", "main")
    git(base, "add", "nexa_code")
    git(base, "commit", "-m", "Frozen 0.5.7 edit fixture")
    sha = git(base, "rev-parse", "HEAD")
    for i, group in enumerate(ORDER):
        git(base, "worktree", "add", "--detach", str(root / f"{i}{group}"), sha)
    (root / "trial.json").write_text(
        json.dumps(
            dict(
                task=TASK,
                order=ORDER,
                sha=sha,
                check=sha256(Path(__file__).read_bytes()).hexdigest(),
                timeout=240,
                max_calls=8,
                max_bytes=16384,
            )
        )
    )
    build_index(config(root), "trial", sha)
    print(sha)


def trial_spans(result, state, args):
    """Resolve compact replies without storing preview or source text in receipts."""
    for item in result["items"]:
        if isinstance(item, dict):
            yield (
                item.get("path"),
                item.get("name"),
                item.get("line", item.get("start_line")),
            )
            continue
        row = dict(zip(result["columns"], item, strict=True))
        if "input" in row:
            request = args["refs"][row["input"]]
            ref = request if isinstance(request, str) else request["ref"]
        else:
            ref = row["ref"]
        loc = state.locations[ref]
        yield loc.path, loc.name, row.get("line", row["start"])


def lookup_trial(path, question, definitions):
    from experimental.lookup import display, lookup

    if path.name.endswith("A"):
        raise ValueError("Conventional group")
    log = path.parent / (path.name + ".calls")
    rows = (
        [json.loads(line) for line in log.read_text().splitlines()]
        if log.exists()
        else []
    )
    remaining = rows[-1]["remaining"] if rows else 16384
    if remaining < 1024 or sum(r.get("calls", 1) for r in rows) > 5:
        raise ValueError("Trial discovery limit reached")
    start = time.time()
    result = lookup(
        Navigator(config(path.parent)),
        question,
        repo="trial",
        workspace=str(path),
        definitions=definitions,
        max_bytes=min(12288, remaining),
    )
    if result["sha"] != json.loads((path.parent / "trial.json").read_text())["sha"]:
        raise ValueError("Wrong fixture")
    with log.open("a") as stream:
        print(
            json.dumps(
                dict(
                    time=time.time(),
                    elapsed=time.time() - start,
                    op="lookup",
                    calls=result["calls"],
                    remaining=remaining - result["bytes"],
                    spans=[
                        [name, a, a + len(lines) - 1]
                        for name, a, _, lines in result["items"]
                    ],
                )
            ),
            file=stream,
        )
    display(result)


def interact(path):
    if path.name.endswith("A"):
        raise ValueError("Conventional group")
    server = Navigator(config(path.parent))
    first = dict(
        repo="trial", workspace=str(path), max_bytes=16384, max_calls=8, seconds=240
    )
    for line in sys.stdin:
        try:
            args = json.loads(line)
            op = args.pop("op")
            before = time.time()
            result = server.call(op, {**first, **args})
            first = dict(session=result["session"])
            state = server.sessions[result["session"]]
            record = dict(
                time=time.time(),
                elapsed=time.time() - before,
                op=op,
                direction=args.get("direction", "callees") if op == "follow" else None,
                remaining=state.remaining,
                spans=list(trial_spans(result, state, args)),
            )
            with (path.parent / (path.name + ".calls")).open("a") as log:
                print(json.dumps(record), file=log)
            print(
                json.dumps(
                    dict(
                        remaining=state.remaining,
                        items=result["items"],
                        omitted=result["omitted"],
                        **{
                            k: result[k]
                            for k in (
                                "next_offset",
                                "coverage",
                                "columns",
                                "files",
                                "truncated",
                                "omitted_indices",
                            )
                            if k in result
                        },
                    ),
                    separators=(",", ":"),
                ),
                flush=True,
            )
        except (ValueError, KeyError, TypeError) as exc:
            print(json.dumps(dict(error=str(exc))), flush=True)


def verify(path):
    import tempfile
    import importlib

    # Run the edited fixture in a separate, isolated process with a private index.
    if _version.__file__ and Path(_version.__file__).resolve().parent.parent != path:
        code = "import sys; sys.path[:0]=sys.argv[1:];from experimental.trial import verify;from pathlib import Path;verify(Path(sys.argv[1]))"
        return subprocess.call(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                code,
                str(path),
                str(Path(__file__).resolve().parents[1]),
            ]
        )
    mod = importlib.import_module("nexa_code.repository")
    load = importlib.import_module("nexa_code.config").load_config
    identity = importlib.import_module("nexa_code.index").identity
    with tempfile.TemporaryDirectory() as d:
        root = Path(d).resolve()
        os.environ["NEXA_CODE_INDEX_PATH"] = str(root / "cache.sqlite")
        repo = root / "test"
        repo.mkdir()
        git(repo, "init", "-b", "main")
        names = [
            "keep.py",
            "Gen_foo.py",
            "nested/gen_a.py",
            "gen_dir/pass.py",
            "nested/abc.txt",
            "abc2.py",
            ".env",
            "xgen_c.py",
            "[raw].txt",
        ]
        for name in names:
            p = repo / name
            p.parent.mkdir(exist_ok=True)
            p.write_text("def example(): pass\n")
        git(repo, "add", ".")
        git(repo, "commit", "-m", "test")
        sha = git(repo, "rev-parse", "HEAD")

        def revision(prefixes):
            cfg = root / "config.toml"
            extra = (
                ""
                if prefixes is None
                else "ignore_prefixes=" + json.dumps(prefixes) + "\n"
            )
            cfg.write_text(
                extra + "[repositories.sample]\npath=" + json.dumps(str(repo)) + "\n"
            )
            return mod.Revision(load(cfg), "sample", sha)

        for invalid in ("bad", [""], [42], [True]):
            try:
                revision(invalid)
            except ValueError:
                pass
            else:
                raise AssertionError("accepted malformed prefix setting")
        original = revision(None)
        updated = revision(["gen_", "abc", "["])
        equivalent = revision(["[", "abc", "gen_", "abc"])
        if identity(updated) != identity(equivalent) or identity(original) == identity(
            updated
        ):
            raise AssertionError("policy identity")
        if {e.path for e in original.entries()} != set(names) - {".env"}:
            raise AssertionError("default changed")
        eligible = {"keep.py", "Gen_foo.py", "gen_dir/pass.py", "xgen_c.py"}
        if {e.path for e in updated.entries()} != eligible:
            raise AssertionError("wrong tree entries")
        for version, n in [(original, 8), (updated, 4), (equivalent, 4)]:
            if build_index(version.config, "sample", sha)["indexed_files"] != n:
                raise AssertionError("wrong cached membership")
    print("PASS", flush=True)


if __name__ == "__main__":
    action, folder, *arguments = sys.argv[1:]
    path = Path(folder).resolve()
    if action == "prepare":
        prepare(path)
    elif action == "lookup":
        lookup_trial(path, arguments[0], arguments[1:] == ["--definitions"])
    elif action == "navigate":
        interact(path)
    elif action == "verify":
        sys.exit(verify(path))
    else:
        raise ValueError("Unknown operation")
