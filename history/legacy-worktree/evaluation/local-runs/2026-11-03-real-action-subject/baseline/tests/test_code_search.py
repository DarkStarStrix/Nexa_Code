import subprocess
import tempfile
import unittest
from pathlib import Path

from lab_memory_mcp.config import LabMemoryConfig, RegistrySource
from lab_memory_mcp.mcp_server import McpServer


class CodeSearchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.repo = root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Fixture")
        self.git("config", "commit.gpgSign", "false")
        self.git("config", "core.hooksPath", str(root / "no-hooks"))
        self.old = "old:name.py"
        self.new = "new\nname.py"
        self.term = "-find.*"
        (self.repo / self.old).write_text("header\n-find.*\nother\n-find.* again\n")
        (self.repo / ".env").write_text(self.term)
        (self.repo / "binary").write_bytes(b"\0-find.*")
        (self.repo / "link.py").symlink_to(self.term)
        self.git("add", "-f", ".")
        self.first = self.commit()
        self.git("mv", self.old, self.new)
        self.renamed = self.commit()
        self.git("rm", self.new)
        self.deleted = self.commit()
        (self.repo / self.new).write_text("dirty untracked -find.*\n")
        subdir = self.repo / "docs"
        subdir.mkdir()
        self.server = McpServer(LabMemoryConfig(
            sources=[RegistrySource("repo", self.repo, kind="repository", index=False),
                     RegistrySource("docs", subdir, kind="repository_docs"),
                     RegistrySource("subdir", subdir, kind="repository")],
            db_path=root / "index.sqlite",
        ))
        self.addCleanup(self.server.store.close)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo).decode().strip()

    def commit(self):
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def call(self, **params):
        args = {"repo": "repo", "sha": self.first, "query": self.term, **params}
        return self.server.handle({"id": 1, "method": "tools/call", "params": {
            "name": "search_code", "arguments": args,
        }})

    def test_historical_location_and_read_only_search(self):
        before = self.git("status", "--porcelain=v1")
        changes = self.server.store.conn.total_changes
        definition = next(t for t in self.server.handle({"id": 1, "method": "tools/list"})
                          ["result"]["tools"] if t["name"] == "search_code")
        self.assertTrue(definition["annotations"]["readOnlyHint"])
        for sha, path in [(self.deleted, None), (self.first, self.old), (self.renamed, self.new)]:
            with self.subTest(sha=sha):
                payload = self.call(sha=sha)["result"]["structuredContent"]
                self.assertEqual(payload["sha"], sha)
                self.assertFalse(payload["truncated"])
                expected = [] if path is None else [(path, 2), (path, 4)]
                self.assertEqual([(m["path"], m["line"]) for m in payload["matches"]], expected)
        limited = self.call(limit=1)["result"]["structuredContent"]
        self.assertEqual(len(limited["matches"]), 1)
        self.assertTrue(limited["truncated"])
        self.assertFalse(self.call(limit=2)["result"]["structuredContent"]["truncated"])
        self.assertEqual(self.server.store.conn.total_changes, changes)
        self.assertEqual(self.git("status", "--porcelain=v1"), before)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.deleted)

    def test_invalid_requests_are_errors(self):
        for overrides in [
            {"sha": "HEAD"}, {"sha": self.first[:8]}, {"sha": "0"*40},
            {"sha": self.git("rev-parse", self.first + "^{tree}")},
            {"repo": str(self.repo)}, {"repo": "docs"}, {"repo": "subdir"}, {"limit": 0},
            {"limit": True}, {"query": ""}, {"query": "two\nlines"},
        ]:
            with self.subTest(overrides=overrides):
                response = self.call(**overrides)
                self.assertTrue(response["result"]["isError"])
