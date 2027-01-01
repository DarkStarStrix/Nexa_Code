"""Two policies on one managed stdio connection, using disposable Git checkouts."""

import subprocess
import unittest

from nexa_code.config import load_config
from experimental.navigator.managed import VERSION
from experimental.navigator.registry_router import RegistryRouter
from experimental.replay import rpc
from experimental.tests import test_managed_rollout


class RegistryRouting(unittest.TestCase):
    def setUp(self):
        f = self.fixture = test_managed_rollout.Rollout()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.lab = f.home / "lab"
        f.git("clone", "--quiet", f.root, self.lab)
        self.linked = f.home / "linked"
        f.git("-C", self.lab, "worktree", "add", "--detach", self.linked, f.b)
        self.extra = f.home / "lab.toml"
        # Same commits and filenames in each repo, opposite exclusion policies.
        f.registry.write_text('ignore_names=["cli.py"]\n' + f.registry.read_text())
        self.extra.write_text(
            f'ignore_names=["app.py"]\n[repositories.lab]\npath="{self.lab}"\n'
        )

    def test_two_registries_over_stdio(self):
        f = self.fixture
        f.registry.write_text('default_repo="demo"\n' + f.registry.read_text())
        with subprocess.Popen(
            [*f.candidate, "serve", "--additional-registry", self.extra],
            cwd=f.home,
            env=f.env,
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as child:
            self.assertEqual(rpc(child, "initialize")["serverInfo"]["version"], VERSION)
            tools = rpc(child, "tools/list")["tools"]
            self.assertCountEqual(
                [t["name"] for t in tools],
                test_managed_rollout.STABLE | {"investigate", "review_change"},
            )

            def call(name="investigate", **args):
                if name == "investigate" and "resume" not in args:
                    args.update(question="How does launch work?", context=[])
                return rpc(child, "tools/call", name=name, arguments=args)[
                    "structuredContent"
                ]

            alias = f.home / "alias"
            alias.symlink_to(self.linked)
            (self.linked / "subdir").mkdir()
            start = call(workspace=str(alias / "subdir"), path="cli.py", end=1)
            self.assertEqual((start["repo"], start["sha"]), ("lab", f.b))
            self.assertIn("from app import", start["items"][0][-1])
            f.git("-C", self.linked, "switch", "--detach", f.a)
            lab = call(resume=start["resume"], collect="wait")
            self.assertEqual((lab["repo"], lab["sha"]), ("lab", f.b))

            first = call(workspace=str(f.root), path="app.py")
            self.assertIn("value + 1", first["items"][0][-1])
            main = call(resume=first["resume"], collect="wait")
            self.assertEqual((main["repo"], main["sha"]), ("demo", f.a))
            default = call("discover", question="launch", context=[])
            self.assertEqual((default["repo"], default["sha"]), ("demo", f.a))
            with self.assertRaises(ValueError):
                call("discover", question="launch", workspace=str(f.home))
            with self.assertRaises(ValueError):
                call()
            unknown = dict(repo="unknown", workspace=str(f.root), question="launch")
            site = dict(session="a" * 21, ref="b" * 10, line=1)
            for args, code in (
                (unknown, "E_WORKSPACE"),
                (site, "E_STALE"),
                (unknown | dict(question=""), "E_INPUT"),
                (site | dict(line=False), "E_INPUT"),
                (site | dict(repo="demo"), "E_INPUT"),
            ):
                with self.subTest(args=args), self.assertRaisesRegex(ValueError, code):
                    call("connect", **args)
            for args in (
                dict(repo="demo", sha=f.a, path="cli.py"),
                dict(repo="lab", sha=f.b, path="app.py"),
                dict(session=lab["session"], path="app.py"),
                dict(session=lab["session"], repo="demo"),
                dict(resume=start["resume"]),
                dict(session="0" * 21),
                dict(resume="0" * 21),
                dict(workspace=str(f.home)),
                dict(workspace=str(self.lab), repo="demo"),
                dict(repo="unknown", sha=f.a),
            ):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    call(**args)

            more = call(session=lab["session"], path="cli.py")
            self.assertEqual(more["sha"], f.b)
            self.assertIn("def dispatch", str(more["items"]))
            page = call(
                "discover", repo="lab", sha=f.b, question="dispatch", context=[]
            )
            read = call(
                "inspect", session=page["session"], refs=[page["items"][0]["ref"]]
            )
            self.assertEqual(read["sha"], f.b)
            self.assertEqual(read["items"][0]["path"], "cli.py")
            self.extra.write_text(self.extra.read_text().replace("app.py", "cli.py"))
            with self.assertRaisesRegex(ValueError, "Registry changed"):
                call(session=lab["session"], path="app.py")
            with self.assertRaisesRegex(ValueError, "Registry changed"):
                call(repo="demo", sha=f.a, path="app.py")
            child.stdin.close()
            self.assertEqual(child.wait(timeout=10), 0)

    def test_ambiguous_session_and_retargeted_registration_fail_closed(self):
        f = self.fixture
        alias = f.home / "lab-alias"
        alias.symlink_to(self.lab)
        self.extra.write_text(f'[repositories.lab]\npath="{alias}"\n')
        router = RegistryRouter(
            f.profile, f.registry, load_config(f.registry), self.extra
        )
        self.addCleanup(router.close)

        def rejected(**args):
            reply = router.handle(
                dict(
                    jsonrpc="2.0",
                    id=1,
                    method="tools/call",
                    params=dict(
                        name="investigate", arguments=dict(question="launch", **args)
                    ),
                )
            )["result"]
            self.assertTrue(reply["isError"])
            self.assertNotIn("structuredContent", reply)
            return reply["content"][0]["text"]

        token = "a" * 21
        for server in router.servers:
            server.sessions[token] = object()
        self.assertIn("ambiguous", rejected(session=token))
        alias.unlink()
        alias.symlink_to(f.root)
        self.assertIn("Registry changed", rejected(repo="lab", sha=f.a, path="cli.py"))

    def test_duplicate_names_roots_and_linked_stores(self):
        f = self.fixture
        for name, root in (
            ("demo", self.lab),
            ("alias", f.root),
            ("alias", self.linked),
        ):
            with self.subTest(name=name, root=root):
                self.extra.write_text(f'[repositories.{name}]\npath="{root}"\n')
                if root == self.linked:
                    self.extra.write_text(
                        self.extra.read_text()
                        + f'[repositories.lab]\npath="{self.lab}"\n'
                    )
                with self.assertRaisesRegex(ValueError, "Ambiguous"):
                    RegistryRouter(
                        f.profile, f.registry, load_config(f.registry), self.extra
                    )
