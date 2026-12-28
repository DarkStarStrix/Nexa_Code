"""Run via the candidate's experimental/run. All fixture state is temporary."""

import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from nexa_code.evidence import result_size
from experimental.replay import rpc
from experimental.tests import test_connect


class Worktree(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo

    def test_directed_session_across_switch(self):
        self.enterContext(
            patch.dict(
                os.environ, NEXA_CODE_NAVIGATION_ROOT=str(self.base / "navigation")
            )
        )
        os.environ.pop("NEXA_CODE_PREPARED_RANK_DB", None)
        self.setup_repo(
            **{
                "east/core.py": "def settle_fee(amount):\n    return amount - 2\n",
                "west/core.py": "def settle_fee(amount):\n    return amount - 99\n",
                "east/more.py": "def invoice():\n    return 11\n",
                "west/more.py": "def invoice():\n    return 99\n",
            }
        )
        old = self.sha
        linked = self.base / "linked"
        self.git("worktree", "add", "-b", "prior", str(linked), old)
        self.setup_repo(
            **{
                "east/core.py": "def settle_fee(amount):\n    return amount - 3\n",
                "east/more.py": "def invoice():\n    return 12\n",
            }
        )
        (self.root / "east/more.py").write_text("def invoice():\n    return 999\n")
        cmd = [
            sys.executable,
            "-s",
            "-P",
            "-B",
            "-m",
            "experimental.navigator.context",
            "--route-intent",
            "--root",
            str(self.base / "context"),
        ]
        child = self.enterContext(
            subprocess.Popen(
                cmd, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE
            )
        )
        self.addCleanup(child.stdin.close)
        self.assertEqual(
            rpc(child, "initialize")["serverInfo"]["version"], "0.6.1.dev18"
        )

        def discover(**args):
            return rpc(child, "tools/call", name="discover", arguments=args)[
                "structuredContent"
            ]

        def check(page, sha, expected):
            self.assertEqual(
                (page["repo"], page["scope"], page["sha"]), ("demo", "east", sha)
            )
            self.assertTrue(all(row[0].startswith("east/") for row in page["items"]))
            text = "\n".join(row[3] for row in page["items"])
            self.assertIn(expected, text)
            self.assertNotIn("99", text)

        for cap in (8192, 16384):
            with self.subTest(cap=cap):

                def seed(path, **kwargs):
                    return discover(
                        repo="demo",
                        workspace=str(path),
                        scope="east",
                        question="invoice",
                        context=[],
                        read="seed",
                        max_bytes=cap,
                        **kwargs,
                    )

                self.git("-C", str(linked), "switch", "prior")
                start = seed(linked)
                check(start, old, "return 11")
                self.git("-C", str(linked), "switch", "--detach", self.sha)
                check(seed(linked), self.sha, "return 12")
                check(seed(self.root), self.sha, "return 12")
                check(seed(linked, sha=old), old, "return 11")
                sid = start["session"]
                self.assertEqual(len(sid), 21)
                gap = dict(
                    session=sid,
                    question="How is the fee settled?",
                    read="code",
                    symbols=["settle_fee"],
                )
                remaining = cap - result_size(start)
                for override in (
                    dict(scope="west"),
                    dict(sha=self.sha),
                    dict(workspace=str(self.root)),
                    dict(budget=remaining + 1),
                ):
                    with self.assertRaises(ValueError):
                        discover(**gap, **override)
                end = discover(**gap, budget=remaining)
                self.assertEqual(end["session"], sid)
                self.assertLessEqual(result_size(end), remaining)
                check(end, old, "amount - 2")


if __name__ == "__main__":
    unittest.main()
