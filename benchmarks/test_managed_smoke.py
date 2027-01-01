"""Synthetic first-response comparison. Never access the configured benchmark store."""

from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmarks import managed_smoke as smoke


class SmokeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.profile = dict(
            git=str(self.root / "git"),
            reference=str(self.root),
            repos={r: dict(root=str(self.root), sha="1" * 40) for r in ("a", "b", "c")},
        )
        self.jobs, self.keys = {}, {}
        for repo in self.profile["repos"]:
            for i in range(3):
                key = f"{repo}{i}"
                self.keys[key] = dict(
                    pins=[["p.py", 1, "return a"]], support=[["p.py", 1, 2]]
                )
                for cap in smoke.CAPS:
                    self.jobs["group", key, cap] = (
                        "What is returned?",
                        dict(repo=repo, selections=["secret"]),
                    )
        self.calls = []
        self.inputs = self.enterContext(
            patch.object(smoke, "_inputs", return_value={"pin": "unchanged"})
        )
        self.enterContext(patch.object(smoke, "active_root", return_value=self.root))
        self.enterContext(patch.object(smoke, "load", return_value=self.profile))
        self.enterContext(
            patch.object(
                smoke,
                "read",
                side_effect=lambda p: self.keys
                if p.name == "keys.json"
                else self.profile,
            )
        )
        self.enterContext(patch.object(smoke, "cases", return_value=self.jobs))
        self.enterContext(
            patch.object(smoke, "source", return_value=[b"return a", b"return b"])
        )
        self.enterContext(patch.object(smoke, "server", self.server))
        self.enterContext(patch.object(smoke.time, "sleep"))

    @contextmanager
    def server(self, profile, repo, context):
        def call(name, **args):
            self.calls.append(name)
            expected = dict(
                question="What is returned?",
                repo=repo,
                sha="1" * 40,
                max_bytes=args["max_bytes"],
                context=[],
            )
            page = dict(repo=repo, sha="1" * 40, scope="", session="private")
            if name == "discover":
                self.assertEqual(profile["version"], "0.6.1")
                expected["read"] = "seed"
                page.update(read="seed", items=[["p.py", 1, 1, "return a"]])
            else:
                self.assertEqual(name, "investigate")
                self.assertEqual(profile["version"], "0.6.2.dev4")
                page.update(state="partial", items=[["p.py", 2, 2, "return b"]])
            self.assertEqual(args, expected)
            return page, 2.5

        yield call

    def run_panel(self):
        return smoke.run(self.root / "profile", self.root / "stable")

    def test_first_turn_only_and_redacted_private_receipt(self):
        report = self.run_panel()
        self.assertEqual(self.calls.count("discover"), 18)
        self.assertEqual(self.calls.count("investigate"), 18)
        for result in report["results"]:
            self.assertEqual(result["stable"]["complete"], 9)
            self.assertEqual(result["managed"]["hits"], 0)
            self.assertEqual(result["lost"], dict(pins=9, cases=9))
            self.assertEqual(result["stable"]["p95_ms"], 2.5)
        path = Path(report["receipt"])
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        receipt = smoke.restore(path)
        self.assertEqual(len(receipt["rows"]), 18)
        row = receipt["rows"][0]["managed"]
        self.assertNotIn("session", row["page"])
        self.assertEqual(
            row["bytes"], len(smoke.wire(dict(row["page"], session="private")))
        )

    def test_changed_inputs_prevent_publication(self):
        self.inputs.side_effect = [{"pin": "before"}, {"pin": "after"}]
        with self.assertRaisesRegex(ValueError, "Inputs changed"):
            self.run_panel()
        self.assertFalse(list(self.root.rglob("receipt.gz")))

    def test_wrong_source_and_bad_reference_pin_fail_even_on_unmatched_lines(self):
        with patch.object(smoke, "source", return_value=[b"return a", b"return x"]):
            with self.assertRaisesRegex(ValueError, "Returned source"):
                self.run_panel()
        self.keys["a0"]["pins"][0][2] = "wrong"
        with self.assertRaisesRegex(ValueError, "Reference pin"):
            self.run_panel()

    def test_wrong_snapshot_pending_repair_and_over_budget_rejected(self):
        for error in (
            dict(sha="0" * 40),
            dict(scope="other"),
            dict(resume="later"),
            dict(extra="x" * 8192),
        ):
            page = dict(repo="a", sha="1" * 40, scope="", session="id", state="ready")
            page.update(error)
            with self.subTest(fields=error.keys()), self.assertRaises(ValueError):
                smoke._first(
                    lambda *a, **kw: (page, 1), "managed", "What?", "a", "1" * 40, 8192
                )
