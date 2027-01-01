import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.evidence import result_size
from nexa_code.index import build_index
from nexa_code.repository import Revision
from experimental.navigator.change_review import review_change
from experimental.navigator.projection import path_for
from experimental.prepare import prepare


class ChangeReview(unittest.TestCase):
    @classmethod
    def git(cls, *args):
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=/dev/null", *args],
            cwd=cls.root,
            stderr=subprocess.PIPE,
            text=True,
        ).strip()

    @classmethod
    def commit(cls, message):
        cls.git("add", "-A")
        cls.git("commit", "-m", message)
        return cls.git("rev-parse", "HEAD")

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        private = Path(tmp.name).resolve()
        cls.root = private / "fixture"
        cls.root.mkdir()
        env = patch.dict(
            os.environ,
            NEXA_CODE_INDEX_PATH=str(private / "fixture.sqlite"),
            NEXA_CODE_NAVIGATION_ROOT=str(private),
            NEXA_CODE_PREPARED_RANK_DB="",
        )
        env.start()
        cls.addClassCleanup(env.stop)
        cls.git("init", "-b", "main")
        cls.git("config", "user.email", "fixture@example.invalid")
        cls.git("config", "user.name", "Fixture")
        cls.git("config", "commit.gpgsign", "false")
        cls.cfg = CodeConfig(sources=[RegistrySource("fixture", cls.root)])
        pkg = cls.root / "pkg"
        pkg.mkdir()
        (pkg / "__init__.py").touch()
        (pkg / "api.py").write_text("def pick():\n    return 1\n")
        (pkg / "client.py").write_text(
            "from pkg.api import pick as choose\n\ndef run():\n    return choose()\n"
        )
        (pkg / "test_api.py").write_text(
            "from pkg.api import pick\n\ndef test_pick():\n    assert pick()\n"
        )
        cls.start = cls.commit("base")
        (cls.root / "outside.py").write_text("main_only = 1\n")
        cls.tip = cls.commit("new main")
        cls.git("switch", "-c", "feature", cls.start)
        (pkg / "api.py").write_text("def pick():\n    return 2\n")
        cls.feature = cls.commit("feature")
        (pkg / "api.py").unlink()
        (pkg / "test_api.py").unlink()
        (pkg / "new.py").write_text("def other():\n    pass\n")
        cls.removed = cls.commit("delete target and test")
        (pkg / ".env.secret").write_text("private-token")
        (pkg / "bad.data").write_bytes(b"private-binary\x00")
        (pkg / "link").symlink_to(".env.secret")
        (pkg / "new.py").write_text("def other():\n    pass")
        (pkg / "empty.py").touch()
        cls.extra = cls.commit("edges")
        (pkg / "new.py").write_text("def other():\n    return " + "5" * 2048)
        cls.large = cls.commit("budget")
        (pkg / "api.py").write_text("never_include_dirty")
        for sha in (cls.start, cls.feature, cls.removed):
            build_index(cls.cfg, "fixture", sha)
            prepare(cls.cfg, repo="fixture", sha=sha)
        build_index(cls.cfg, "fixture", cls.extra)

    def review(self, **kwargs):
        params = dict(
            repo="fixture", base=self.start, head=self.feature, comparison="direct"
        )
        return review_change(self.cfg, **(params | kwargs))

    def test_isolated_pins_callers_and_exact_citations(self):
        report = self.review(workspace=str(self.root))
        self.assertEqual(report["gaps"], [])
        self.assertFalse(report["tests_executed"])
        self.assertEqual(report["before"], self.start)
        (item,) = report["changes"]
        self.assertEqual(item["path"], "pkg/api.py")
        self.assertEqual(item["status"], "M")
        self.assertNotIn("never_include_dirty", json.dumps(report))
        for side, sha, expected in (
            ("before", self.start, 1),
            ("head", self.feature, 2),
        ):
            self.assertEqual(
                item["hunks"][0][side],
                dict(start_line=2, end_line=2, text=f"    return {expected}\n"),
            )
            self.assertEqual(
                item[side + "_blob"], self.git("rev-parse", sha + ":pkg/api.py")
            )
            self.assertEqual(
                {
                    (c["sha"], c["role"], c["path"], c["start_line"])
                    for c in report["callers"]
                    if c["side"] == side
                },
                {
                    (sha, "consumer", "pkg/client.py", 4),
                    (sha, "test", "pkg/test_api.py", 4),
                },
            )
        self.assertTrue(
            all(c["target"] == ["pkg/api.py", 1, 2, "pick"] for c in report["callers"])
        )
        self.assertEqual(report, self.review())

    def test_merge_base_and_direct_scoped_comparisons(self):
        pr = self.review(base=self.tip, comparison="pr")
        self.assertEqual(pr["base"], self.tip)
        self.assertEqual(pr["before"], self.start)
        self.assertEqual([r["path"] for r in pr["changes"]], ["pkg/api.py"])
        direct = self.review(base=self.tip)
        self.assertEqual(direct["before"], self.tip)
        self.assertIn("outside.py", [r["path"] for r in direct["changes"]])
        self.assertIn("before:missing_index", direct["gaps"])
        scoped = self.review(base=self.tip, scope="pkg")
        self.assertNotIn("outside.py", json.dumps(scoped))
        self.assertEqual(self.review(base=self.feature)["changes"], [])

    def test_removed_and_added_have_no_fabricated_other_side(self):
        result = self.review(base=self.feature, head=self.removed)
        removed, added, test = result["changes"]
        self.assertEqual([i["status"] for i in (removed, added, test)], ["D", "A", "D"])
        self.assertNotIn("head", removed["hunks"][0])
        self.assertNotIn("before", added["hunks"][0])
        self.assertIn("head:check_deleted_target", result["gaps"])
        self.assertEqual(
            [c["path"] for c in result["callers"] if c.get("unchanged_in_head")],
            ["pkg/client.py"],
        )
        self.assertEqual(
            {(c["path"], c["side"]) for c in result["callers"]},
            {("pkg/client.py", "before"), ("pkg/test_api.py", "before")},
        )

    def test_policy_binary_and_unprepared_catalog(self):
        nav = path_for(Revision(self.cfg, "fixture", self.extra))
        with patch("experimental.navigator.corpus.build", side_effect=AssertionError):
            result = self.review(base=self.removed, head=self.extra)
        self.assertFalse(nav.exists())
        self.assertIn("head:missing_navigation", result["gaps"])
        self.assertIn("excluded_or_unsupported", result["gaps"])
        self.assertIn("unsupported_or_invalid_blob", result["gaps"])
        self.assertNotIn(".env.secret", json.dumps(result))
        self.assertNotIn("private-", json.dumps(result))
        empty, newline = result["changes"]
        self.assertEqual(empty["hunks"], [])
        self.assertEqual(newline["hunks"][0]["head"]["text"], "    pass")

    def test_missing_index_is_read_only_and_budget_is_total(self):
        empty = self.root.parent / "absent.sqlite"
        with patch.dict(os.environ, NEXA_CODE_INDEX_PATH=str(empty)):
            result = self.review()
            self.assertIn("before:missing_index", result["gaps"])
            self.assertIn("head:missing_index", result["gaps"])
            self.assertTrue(result["changes"])
            self.assertFalse(empty.exists())
        small = self.review(base=self.extra, head=self.large, max_bytes=1024)
        self.assertLessEqual(result_size(small), 1024)
        self.assertTrue(small["truncated"])
        self.assertIn("byte_limit", small["gaps"])
        self.assertEqual(small["changes"][0]["hunks"], [])

    def test_explicit_pins_and_workspace(self):
        for kwargs in (
            dict(base="main"),
            dict(head="HEAD"),
            dict(comparison="merge"),
            dict(head=None),
            dict(repo="other"),
            dict(scope="../pkg"),
            dict(max_bytes=True),
            dict(workspace=str(self.root.parent)),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.review(**kwargs)
        missing = self.review(head="f" * 40)
        self.assertEqual(missing["gaps"], ["head:commit_unavailable"])
        self.assertEqual(missing["changes"], [])

    def test_ambiguous_and_unrelated_histories(self):
        tree = self.git("rev-parse", "HEAD^{tree}")
        unrelated = self.git("commit-tree", tree, "-m", "unrelated")
        disconnected = self.review(comparison="pr", head=unrelated)
        self.assertEqual(disconnected["gaps"], ["no_merge_base"])
        m1 = self.git(
            "commit-tree", tree, "-p", self.tip, "-p", self.feature, "-m", "left"
        )
        m2 = self.git(
            "commit-tree", tree, "-p", self.feature, "-p", self.tip, "-m", "right"
        )
        ambiguous = self.review(base=m1, head=m2, comparison="pr")
        self.assertEqual(ambiguous["gaps"], ["ambiguous_merge_base"])
        self.assertEqual(ambiguous["changes"], [])

    def test_missing_blob_and_malformed_second_pin(self):
        with self.assertRaises(ValueError):
            self.review(base="f" * 40, head="HEAD")
        tree = subprocess.check_output(
            ["git", "mktree", "--missing"],
            input="100644 blob " + "e" * 40 + "\tapi.py\n",
            cwd=self.root,
            text=True,
        ).strip()
        broken = self.git("commit-tree", tree, "-p", self.start, "-m", "missing")
        result = self.review(head=broken)
        self.assertIn("source_unavailable", result["gaps"])
        self.assertNotIn("never_include_dirty", json.dumps(result))

    def test_rename_is_delete_add_and_work_limit_is_explicit(self):
        oid = self.git("rev-parse", self.feature + ":pkg/api.py")
        tree = subprocess.check_output(
            ["git", "mktree"],
            cwd=self.root,
            input=f"100644 blob {oid}\trenamed.py\n",
            text=True,
        ).strip()
        renamed = self.git("commit-tree", tree, "-p", self.feature, "-m", "move")
        result = self.review(base=self.feature, head=renamed)
        rows = {change["path"]: change for change in result["changes"]}
        self.assertEqual(rows["pkg/api.py"]["status"], "D")
        self.assertEqual(rows["renamed.py"]["status"], "A")
        self.assertEqual(
            rows["renamed.py"]["head_blob"], rows["pkg/api.py"]["before_blob"]
        )
        with patch("experimental.navigator.change_review.MAX_SOURCE_BYTES", 8):
            limited = self.review()
        self.assertEqual(limited["gaps"], ["source_limit"])
        self.assertTrue(limited["truncated"])
        self.assertEqual(limited["changes"], [])

    def test_redirected_or_wrong_projection_is_not_admitted(self):
        first = Revision(self.cfg, "fixture", self.start)
        second = Revision(self.cfg, "fixture", self.feature)
        old = path_for(first)
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, NEXA_CODE_NAVIGATION_ROOT=str(Path(tmp).resolve())),
            patch("experimental.navigator.corpus.build", side_effect=AssertionError),
        ):
            path_for(first).symlink_to(old)
            path_for(second).write_bytes(old.read_bytes())
            result = self.review()
        self.assertTrue(result["changes"])
        self.assertIn("before:navigation_unavailable", result["gaps"])
        self.assertIn("head:navigation_unavailable", result["gaps"])
        self.assertFalse(result["callers"])
