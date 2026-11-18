"""Exercise the public single endpoint with real committed source identities."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.mcp_server import McpServer


class IntegratedWitnessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "core.hooksPath", str(self.root / "no-hooks"))
        for name, body in {
            "p/__init__.py": "",
            "p/rules.py": "def validate(record):\n    if not record:\n        raise ValueError('missing parcel checksum')\n",
            "p/worker.py": "from p.rules import validate\ndef submit(record):\n    return validate(record)\n",
            "tests/test_worker.py": "import pytest\nfrom p.worker import submit\ndef test_checksum():\n    with pytest.raises(ValueError, match='checksum'):\n        submit('')\n",
        }.items():
            path = self.repo / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(body)
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        self.sha = self.git("rev-parse", "HEAD")
        self.config = CodeConfig(
            sources=[RegistrySource("fixture", self.repo)],
            default_repo="fixture",
            code_index_path=self.root / "cache.sqlite",
        )

    def git(self, *args):
        return (
            subprocess.check_output(
                [
                    "git",
                    "-c",
                    "user.name=Fixture",
                    "-c",
                    "user.email=fixture@invalid",
                    "-c",
                    "commit.gpgSign=false",
                    *args,
                ],
                cwd=self.repo,
            )
            .decode()
            .strip()
        )

    def request(self, **arguments):
        return McpServer(self.config).handle(
            dict(
                jsonrpc="2.0",
                id=1,
                method="tools/call",
                params=dict(
                    name="read_evidence",
                    arguments=dict(
                        question="Where is missing parcel checksum rejected and tested?",
                        sha=self.sha,
                        **arguments,
                    ),
                ),
            )
        )["result"]

    def test_real_single_endpoint_proof_has_causal_blobs_and_pinned_text(self):
        server = McpServer(self.config)
        tools = server.handle(dict(jsonrpc="2.0", id=0, method="tools/list"))["result"][
            "tools"
        ]
        self.assertEqual([tool["name"] for tool in tools], ["read_evidence"])
        response = self.request()
        self.assertFalse(response.get("isError", False), response)
        result = response["structuredContent"]
        self.assertEqual(result["status"], "supported_relationship")
        self.assertFalse(result["behavior_proof"]["runtime_verified"])
        self.assertEqual(
            {d["path"] for d in result["behavior_proof"]["dependencies"]},
            {"p/__init__.py", "p/worker.py", "p/rules.py", "tests/test_worker.py"},
        )
        self.assertEqual(result["sha"], self.sha)
        self.assertNotIn("unverified", result["reason"])
        for passage in result["excerpts"]:
            data = subprocess.check_output(
                ["git", "show", f"{self.sha}:{passage['path']}"], cwd=self.repo
            )
            selected = b"".join(
                data.splitlines(keepends=True)[
                    passage["start_line"] - 1 : passage["end_line"]
                ]
            )
            self.assertEqual(passage["text"].encode(passage["encoding"]), selected)

    def test_changed_worktree_is_not_used_to_rewrite_a_frozen_proof(self):
        first = self.request()["structuredContent"]
        (self.repo / "p/rules.py").write_text(
            "def validate(record):\n    return record\n"
        )
        self.git("add", ".")
        self.git("commit", "-qm", "changed")
        self.assertEqual(self.request()["structuredContent"], first)

    def test_scoped_proof_cannot_reach_an_outside_implementation(self):
        response = self.request(scope="tests")
        self.assertFalse(response.get("isError", False), response)
        result = response["structuredContent"]
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["excerpts"], [])
        self.assertNotIn("behavior_proof", result)
