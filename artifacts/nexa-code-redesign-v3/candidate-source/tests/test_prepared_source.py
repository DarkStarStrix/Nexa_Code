"""Batch verification must preserve source identity and policy boundaries."""

from contextlib import contextmanager
from dataclasses import replace
from unittest.mock import patch
import unittest
import test_source_search
from nexa_code.repository import Revision
from nexa_code.prepared_source import PreparedQuery
from nexa_code.source_search import definitions


class PreparedSourceTests(unittest.TestCase):
    setUp = test_source_search.SourceSearchTests.setUp
    git = test_source_search.SourceSearchTests.git
    snapshot = test_source_search.SourceSearchTests.snapshot

    def fixture(self):
        return self.snapshot(
            {
                f"pkg/part_{i}.py": f"def restore_archive_{i}(target, payload):\n    target.load_state_dict(payload)\n"
                for i in range(4)
            }
        )

    def test_batch_reads_once_and_request_local_parse_reused(self):
        sha = self.fixture()
        rev = Revision(self.config, "demo", sha)
        q = PreparedQuery(self.config, "demo", sha, "pkg", 8192, revision=rev)
        calls = []
        original = rev.git

        def trace(*args):
            calls.append(args)
            return original(*args)

        with (
            patch.object(rev, "git", trace),
            patch.object(rev, "reader", wraps=rev.reader) as reader,
        ):
            q.prepare([f"pkg/part_{i}.py" for i in range(4)])
            for i in range(4):
                src = q.load(f"pkg/part_{i}.py")
                self.assertIs(src, q.load(f"pkg/part_{i}.py"))
                self.assertIs(definitions(src.tree), definitions(src.tree))
            self.assertEqual(reader.call_count, 1)
        self.assertEqual(sum("ls-tree" in args for args in calls), 1)
        self.assertFalse(any("cat-file" in args for args in calls))
        another = PreparedQuery(self.config, "demo", sha, "pkg", 8192, revision=rev)
        self.assertIsNot(
            q.load("pkg/part_0.py").tree, another.load("pkg/part_0.py").tree
        )

    def test_corrupt_batch_blob_fails_explicitly(self):
        sha = self.fixture()
        rev = Revision(self.config, "demo", sha)
        q = PreparedQuery(self.config, "demo", sha, "", 8192, revision=rev)

        @contextmanager
        def corrupt():
            yield lambda entry: b"corrupt bytes"

        with (
            patch.object(rev, "reader", corrupt),
            self.assertRaisesRegex(ValueError, "Invalid Git source blob"),
        ):
            q.prepare([f"pkg/part_{i}.py" for i in range(4)])
        self.assertEqual(q.excerpts, [])

    def test_prepare_keeps_scope_and_exclusions(self):
        sha = self.fixture()
        self.snapshot(
            {"other/secret.py": "secret = 1\n", "pkg/private.py": "secret = 2\n"}
        )
        sha = self.git("rev-parse", "HEAD")
        config = replace(
            self.config, ignore_names=self.config.ignore_names | {"private.py"}
        )
        q = PreparedQuery(config, "demo", sha, "pkg", 8192)
        q.prepare(
            [
                "other/secret.py",
                "pkg/private.py",
                *[f"pkg/part_{i}.py" for i in range(4)],
            ]
        )
        self.assertIsNone(q.load("other/secret.py"))
        self.assertIsNone(q.load("pkg/private.py"))
        self.assertNotIn("other/secret.py", q.verified)
        self.assertNotIn("pkg/private.py", q.verified)

    def test_prepare_uses_pinned_git_bytes_despite_worktree_edit(self):
        sha = self.fixture()
        (self.repo / "pkg/part_0.py").write_text('raise RuntimeError("changed")\n')
        q = PreparedQuery(self.config, "demo", sha, "", 8192)
        q.prepare([f"pkg/part_{i}.py" for i in range(4)])
        self.assertIn(
            "target.load_state_dict",
            q.load("pkg/part_0.py").cite(1, "implementation", 2)["text"],
        )
