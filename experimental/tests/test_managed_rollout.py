"""Rehearse switching launchers and shared hooks in a disposable Git repository."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from shlex import join, quote
import subprocess
import tempfile
import time
import unittest

from experimental.replay import rpc


HERE = Path(__file__).resolve().parents[1]
STABLE = {
    "discover",
    "inspect",
    "follow",
    "connect",
    "recall",
    "evidence",
    "check_decision",
}


def body(n):
    return f"def launch(value):\n    return value + {n}"


class Rollout(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "primary repo"
        self.root.mkdir()
        self.registry = self.home / "registry.toml"
        self.registry.write_text(
            f"[repositories.demo]\npath={json.dumps(str(self.root))}\n"
        )
        self.stable = self.home / "stable"
        for folder in ("context", "nav"):
            (self.stable / folder).mkdir(parents=True, mode=0o700)
        self.profile = self.home / "candidate cache"
        self.candidate = [
            str(HERE / "run"),
            "-m",
            "experimental.managed",
            "--home",
            str(self.profile),
        ]
        # Deliberately inherit the stable cache paths in the candidate, but no
        # real Git identity, worktree settings or user configuration.
        self.env = dict(
            HOME=str(self.home),
            PATH=os.environ["PATH"],
            GIT_CONFIG_NOSYSTEM="1",
            NEXA_CODE_CONFIG=str(self.registry),
            NEXA_CODE_INDEX_PATH=str(self.stable / "index.sqlite"),
            NEXA_CODE_NAVIGATION_ROOT=str(self.stable / "nav"),
        )
        self.git("init", "--template=", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        (self.root / "cli.py").write_text(
            "from app import launch as run\n\ndef dispatch(): return run(4)\n"
        )
        self.a = self.commit(self.root, 1)
        self.git("switch", "-c", "next")
        self.b = self.commit(self.root, 2)
        self.git("switch", "main")
        for sha in (self.a, self.b):
            self.command(HERE / "run", "-m", "nexa_code.cli", "index", "demo", sha)

    def command(self, *args):
        run = subprocess.run(
            args,
            cwd=self.root,
            env=self.env,
            capture_output=True,
            timeout=20,
            text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout.strip()

    def git(self, *args):
        return self.command("git", *args)

    def commit(self, root, number):
        (root / "app.py").write_text(body(number) + "\n")
        self.git("-C", root, "add", ".")
        self.git("-C", root, "commit", "-m", f"fixture {number}")
        return self.git("-C", root, "rev-parse", "HEAD")

    def hooks(self):
        # Only this repository's private config points at these scripts. Run
        # refresh synchronously so each event has a deterministic receipt.
        hooks = self.home / "hooks"
        hooks.mkdir()
        for event in ("post-checkout", "post-merge", "post-commit"):
            script = hooks / event
            script.write_text(
                "#!/bin/sh\nset -eu\nworkspace=$(git rev-parse --show-toplevel)\n"
                + f'exec {join(self.candidate)} refresh --workspace "$workspace" '
                + f">>{quote(str(self.home / event))}\n"
            )
            script.chmod(0o700)
        self.git("config", "--local", "core.hooksPath", hooks)

    def receipts(self, event):
        rows = [
            json.loads(line) for line in (self.home / event).read_text().splitlines()
        ]
        for row in rows:
            self.assertEqual(
                (row["repo"], row["source"], row["navigation"]),
                ("demo", "ready", "ready"),
            )
        return [row["sha"] for row in rows]

    def test_shared_hook_uses_active_launcher_and_ignores_file_checkout(self):
        base = self.home / ".local/share/nexa-code/managed"
        launch = base / "build"
        launch.mkdir(parents=True)
        (base / "active").symlink_to(launch)
        log = self.home / "published"
        start = launch / "start"
        start.write_text(
            "#!/bin/sh\nexec "
            + join(self.candidate)
            + ' "$@" >>'
            + quote(str(log))
            + "\n"
        )
        start.chmod(0o700)
        (self.root / ".git/hooks").mkdir(exist_ok=True)
        for name in ("post-commit", "post-merge", "post-checkout"):
            path = self.root / ".git/hooks" / name
            path.write_bytes((HERE / "refresh-hook").read_bytes())
            path.chmod(0o700)

        def event(number, sha):
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if (base / "last-hook-error.log").is_file():
                    self.fail((base / "last-hook-error.log").read_text())
                rows = log.read_text().splitlines() if log.exists() else []
                if len(rows) >= number:
                    result = json.loads(rows[number - 1])
                    self.assertEqual(result["sha"], sha)
                    return result
                time.sleep(0.1)
            self.fail("No output from managed hook")

        linked = self.home / "hook checkout"
        self.git("worktree", "add", "--detach", linked, self.b)
        self.assertEqual(event(1, self.b)["navigation"], "ready")
        self.git("-C", linked, "checkout", "--", "app.py")
        self.git("-C", linked, "switch", "--detach", self.a)
        self.assertEqual(event(2, self.a)["navigation"], "ready")
        self.git("merge", "--ff-only", "next")
        self.assertTrue(event(3, self.b)["reused"])
        new = self.commit(linked, 3)
        self.assertTrue(event(4, new)["navigation_deferred"])
        self.assertEqual(len(log.read_text().splitlines()), 4)

    def frozen(self):
        return {
            p: sha256(p.read_bytes()).digest()
            for p in [self.registry, *self.stable.rglob("*")]
            if p.is_file()
        }

    @contextmanager
    def server(self, managed, command=None):
        cmd = command or (
            [*self.candidate, "serve"]
            if managed
            else [HERE / "serve", "--root", self.stable / "context"]
        )
        with subprocess.Popen(
            cmd,
            cwd=self.root,
            env=self.env,
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as child:
            try:
                info = rpc(
                    child,
                    "initialize",
                    protocolVersion="2025-06-18",
                    capabilities={},
                    clientInfo=dict(name="rollout", version="1"),
                )
                self.assertEqual(
                    info["serverInfo"]["version"], "0.6.4.dev1" if managed else "0.6.1"
                )
                if managed:
                    self.assertIn("initial_files=1", info["instructions"])
                    self.assertIn("only if returned", info["instructions"])
                child.stdin.write(
                    '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
                )
                tools = rpc(child, "tools/list")["tools"]
                expected = (
                    STABLE | {"investigate", "review_change"} if managed else STABLE
                )
                self.assertCountEqual([t["name"] for t in tools], expected)
                check = next(t for t in tools if t["name"] == "check_decision")
                self.assertEqual(
                    "citations" in check["inputSchema"]["properties"], managed
                )

                def call(name, **arguments):
                    res = rpc(child, "tools/call", name=name, arguments=arguments)
                    self.assertEqual(
                        json.loads(res["content"][0]["text"]), res["structuredContent"]
                    )
                    return res["structuredContent"]

                yield call
            finally:
                child.stdin.close()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    raise
        self.assertEqual(child.returncode, 0)

    def check_stable(self, call, workspace, sha, number):
        page = call(
            "discover",
            workspace=str(workspace),
            question="What does launch return?",
            symbols=["app.launch"],
            context=[],
            limit=1,
        )
        read = call("inspect", session=page["session"], refs=[page["items"][0]["ref"]])
        self.assertEqual(read["sha"], sha)
        self.assertEqual(read["items"][0]["text"], body(number))

    def test_public_launcher_isolates_the_managed_profile(self):
        frozen = self.frozen()
        launcher = HERE.parent / "nexa-code"
        blocked = self.home / ".local-benchmark-runs" / "unused"
        self.env.update(
            NEXA_CODE_INDEX_PATH=str(blocked),
            NEXA_CODE_NAVIGATION_ROOT=str(blocked),
            NEXA_CODE_PREPARED_RANK_DB=str(blocked),
        )
        # The low-level launcher must keep refusing historical benchmark paths.
        old = subprocess.run(
            [HERE / "run", "-m", "experimental.managed", "--help"],
            env=self.env, cwd=self.root, capture_output=True, text=True, timeout=15,
        )
        self.assertNotEqual(old.returncode, 0)
        self.assertIn("Historical benchmark path blocked", old.stderr)
        args = ("--workspace", self.root)
        self.assertEqual(json.loads(self.command(launcher, "refresh", *args))["sha"], self.a)
        self.assertEqual(json.loads(self.command(launcher, "health", *args))["navigation"], "ready")
        with self.server(True, [launcher]) as call:
            page = call(
                "investigate", workspace=str(self.root), path="app.py", start=1,
                end=2, question="What does launch return?", context=[],
            )
            self.assertEqual(page["sha"], self.a)
            self.assertEqual(page["items"], [["app.py", 1, 2, body(1)]])
        self.assertEqual(self.frozen(), frozen)
        self.assertFalse(blocked.parent.exists())

    def test_private_candidate_and_rollback(self):
        with self.server(False) as call:
            self.check_stable(call, self.root, self.a, 1)
        frozen = self.frozen()
        self.hooks()
        linked = self.home / "linked checkout"
        self.git("worktree", "add", "--detach", linked, self.b)
        self.assertEqual(self.receipts("post-checkout"), [self.b])
        with self.server(True) as call:

            def investigate(workspace, sha, number):
                data = call(
                    "investigate",
                    workspace=str(workspace),
                    symbols=["app.launch"],
                    question="What does launch return?",
                    context=[],
                    max_bytes=8192,
                )
                self.assertEqual((data["sha"], data["state"]), (sha, "ready"))
                self.assertEqual(data["items"], [["app.py", 1, 2, body(number)]])
                return data["session"]

            sid = investigate(linked, self.b, 2)
            self.check_stable(call, linked, self.b, 2)
            self.git("-C", linked, "switch", "--detach", self.a)
            self.assertEqual(self.receipts("post-checkout"), [self.b, self.a])
            investigate(linked, self.a, 1)
            with self.assertRaisesRegex(ValueError, "Invalid at"):
                call(
                    "investigate",
                    session=sid,
                    at=False,
                    relation="callers",
                    question="Who invokes launch?",
                )
            follow = call(
                "investigate",
                session=sid,
                at=0,
                relation="callers",
                question="Who invokes launch?",
                context=[],
            )
            self.assertEqual(follow["sha"], self.b)
            self.assertEqual(follow["links"][0]["site"][:2], ["cli.py", 3])
            self.git("merge", "--ff-only", "next")
            self.assertEqual(self.receipts("post-merge"), [self.b])
            c = self.commit(linked, 3)
            self.assertEqual(self.receipts("post-commit"), [c])
            (self.root / "app.py").write_text(body(999))
            investigate(self.root, self.b, 2)
            investigate(linked, c, 3)
            review = call(
                "review_change",
                repo="demo",
                base=self.a,
                head=self.b,
                comparison="direct",
            )
            self.assertEqual((review["before"], review["head"]), (self.a, self.b))
            self.assertEqual([r["path"] for r in review["changes"]], ["app.py"])
            self.assertFalse(review["tests_executed"])
            self.assertNotIn("value + 999", str(review))

        health = json.loads(
            self.command(*self.candidate, "health", "--workspace", linked)
        )
        self.assertEqual((health["sha"], health["navigation"]), (c, "ready"))
        second = self.home / "second profile"
        cold = json.loads(
            self.command(*self.candidate[:-1], second, "health", "--workspace", linked)
        )
        self.assertEqual((cold["sha"], cold["source"]), (c, "missing"))
        self.assertFalse(second.exists())
        for path in (self.profile, self.profile / "source.sqlite"):
            self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertEqual(self.frozen(), frozen)

        self.git("config", "--local", "--unset", "core.hooksPath")
        self.git("-C", linked, "switch", "--detach", self.a)
        self.assertEqual(self.receipts("post-checkout"), [self.b, self.a])
        with self.server(False) as call:
            self.check_stable(call, self.root, self.b, 2)
            self.check_stable(call, linked, self.a, 1)
            with self.assertRaisesRegex(ValueError, "Unknown operation"):
                call(
                    "investigate",
                    workspace=str(linked),
                    question="What does launch return?",
                )
        for path, digest in frozen.items():
            if path.suffix in (".toml", ".sqlite"):
                self.assertEqual(sha256(path.read_bytes()).digest(), digest)
        self.assertEqual((self.root / "app.py").read_text(), body(999))

    def test_live_unindexed_recovery_uses_original_commit_and_honors_policy(self):
        from experimental.managed_client import investigate
        from nexa_code.evidence import result_size

        with self.server(True) as call:
            stream = investigate(
                call,
                workspace=str(self.root),
                path="app.py",
                context=[],
                question="Which callers use launch?",
                relation="callers",
                max_calls=2,
            )
            first = next(stream)
            self.assertEqual((first["origin"], first["sha"]), ("git", self.a))
            self.assertEqual(first["items"][0][-1], body(1))
            self.git("switch", "next")
            (final,) = stream
            self.assertEqual(final["sha"], self.a)
            self.assertEqual(final["links"][0]["site"][:2], ["cli.py", 3])
            self.assertEqual(final["calls_left"], 0)
            self.assertEqual(
                final["bytes_left"], 16384 - result_size(first) - result_size(final)
            )
            pending = call(
                "investigate",
                workspace=str(self.root),
                question="What does launch do?",
                context=[],
            )
            self.assertEqual(pending["sha"], self.b)
            self.assertEqual(pending["state"], "pending")
            recovered = call("investigate", resume=pending["resume"], collect="wait")
            self.assertIn("value + 2", str(recovered["items"]))
            self.assertNotIn("value + 1", str(recovered["items"]))
            self.registry.write_text(
                'ignore_names=["app.py"]\n' + self.registry.read_text()
            )
            with self.assertRaisesRegex(ValueError, "Registry changed"):
                call(
                    "investigate",
                    session=recovered["session"],
                    question="Please inspect",
                    path="app.py",
                )
