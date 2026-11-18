import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from lab_memory_mcp.config import LabMemoryConfig, RegistrySource
from lab_memory_mcp.mcp_server import McpServer
from nexa_code import explain_change, follow_symbol, trace_value


class NavigationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "core.hooksPath", str(self.root / "hooks"))
        self.cfg = LabMemoryConfig(db_path=self.root / "unused",
            sources=[RegistrySource("repo", self.repo, kind="repository")])
        self.write("p/api.py", "import sys\nfrom importlib import import_module\n"
                   "sys.modules[__name__] = import_module('p.core')\n")
        self.write("p/core.py", "class Worker:\n    def run(self):\n        return 42\n"
                   "    def setup(self):\n        self.ready = True\n")
        self.test_body = ("from .api import Worker as Engine\ndef test_worker():\n    w = Engine()\n"
                          "    value = w.run()\n    assert value == 42\n    w.setup()\n    assert w.ready\n")
        self.write("p/use.py", self.test_body)
        self.write("pp/decoy.py", "def run(): return 45\nrun()\n")
        self.write("p/.env.private", "disallowed\n")
        self.sha = self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.name=T", "-c", "user.email=t@invalid",
                                        "-c", "commit.gpgsign=false", *args], cwd=self.repo).decode().strip()

    def write(self, path, text):
        file = self.repo / path
        file.parent.mkdir(exist_ok=True)
        file.write_text(text)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def run_tool(self, fn, path, line=None, **kwargs):
        return fn(self.cfg, "repo", self.sha, path, line, **kwargs)

    def test_follow_redirect_and_verify_each_citation_at_old_sha(self):
        self.write("p/core.py", "raise RuntimeError('must not import or read')\n")
        self.commit()
        result = self.run_tool(follow_symbol, "p/use.py", 4, scope="p", relation="implementation")
        self.assertEqual(result["status"], "static_target")
        self.assertEqual([h["role"] for h in result["excerpts"]],
                         ["origin", "receiver_assignment", "import", "module_redirect", "definition"])
        for h in result["excerpts"]:
            self.assertEqual(self.git("rev-parse", self.sha + ":" + h["path"]), h["blob"])
            lines = self.git("show", self.sha + ":" + h["path"]).splitlines()
            self.assertEqual(h["text"], "\n".join(lines[h["start_line"]-1:h["end_line"]]))
        self.assertIn("return 42", result["excerpts"][-1]["text"])
        self.assertFalse(self.cfg.db_path.exists())

    def test_scoped_static_references_from_definition(self):
        result = self.run_tool(follow_symbol, "p/core.py", 2, scope="p", relation="references")
        self.assertEqual(result["status"], "references")
        refs = [(h["path"], h["start_line"]) for h in result["excerpts"] if h["role"] == "static_call_reference"]
        self.assertEqual(refs, [("p/use.py", 4)])

    def test_closure_dynamic_patch_and_conditional_redirect_abstain(self):
        self.write("p/probe.py", "from .api import Worker\ndef outer(Worker):\n    def inner():\n"
                   "        return Worker()\ndef caller():\n    w = Worker()\n"
                   "    w.run = lambda: 0\n    return w.run()\n")
        self.sha = self.commit()
        for line in (4, 8):
            self.assertEqual(self.run_tool(follow_symbol, "p/probe.py", line)["status"], "unresolved")
        self.write("p/api.py", "import sys\nfrom importlib import import_module\nclass Worker: pass\n"
                   "if enabled:\n    sys.modules[__name__] = import_module('p.core')\n")
        self.sha = self.commit()
        self.assertEqual(self.run_tool(follow_symbol, "p/use.py", 4)["status"], "unresolved")

    def test_no_citations_outside_scope_or_excluded_source(self):
        self.write("p/use.py", "from pp.decoy import run\nrun()\n")
        self.sha = self.commit()
        res = self.run_tool(follow_symbol, "p/use.py", 2, scope="p")
        self.assertEqual(res["status"], "unresolved")
        self.assertTrue(all(h["path"].startswith("p/") for h in res["excerpts"]))
        for fn in (follow_symbol, trace_value, explain_change):
            for path in ("p/.env.private", "pp/decoy.py", "../p/use.py"):
                with self.assertRaises(ValueError):
                    self.run_tool(fn, path, 1, scope="p")

    def test_observed_return_field_and_mock_expectation(self):
        result = self.run_tool(trace_value, "p/use.py", 5)
        self.assertEqual(result["status"], "static_value")
        self.assertEqual(result["excerpts"][-1]["text"].strip(), "return 42")
        field = self.run_tool(trace_value, "p/use.py", 7)
        self.assertEqual(field["status"], "static_value")
        self.assertEqual(field["excerpts"][-1]["text"].strip(), "self.ready = True")
        self.write("p/use.py", self.test_body + "    mock.hook.assert_called_once_with(42)\n")
        self.sha = self.commit()
        mock = self.run_tool(trace_value, "p/use.py", 8)
        self.assertEqual(mock["status"], "mock_expectation")
        self.assertEqual(len(mock["excerpts"]), 1)

    def test_rebinding_multiple_returns_and_intervening_field_operations_stop(self):
        self.write("p/use.py", self.test_body.replace("    assert value", "    value = 42\n    assert value")
                   .replace("    assert w.ready", "    unrelated(w)\n    assert w.ready"))
        self.sha = self.commit()
        for line in (6, 9):
            self.assertEqual(self.run_tool(trace_value, "p/use.py", line)["status"], "unresolved")
        self.write("p/use.py", self.test_body)
        self.write("p/core.py", "class Worker:\n    def run(self):\n        if cond: return 2\n        return 42\n")
        self.sha = self.commit()
        self.assertEqual(self.run_tool(trace_value, "p/use.py", 5)["status"], "unresolved")

    def test_history_maps_shifted_lines_and_pins_old_and_new_blobs(self):
        self.write("p/log.txt", "prefix\nold\nend\n")
        first = self.commit()
        self.write("p/log.txt", "prefix\nnew\nend\n")
        change = self.commit()
        self.write("p/log.txt", "extra\nlines\nprefix\nnew\nend\n")
        self.sha = self.commit()
        result = self.run_tool(explain_change, "p/log.txt", 4)
        self.assertEqual((result["status"], result["commit"], result["parent"]), ("line_change", change, first))
        self.assertEqual([(h["text"], h.get("commit")) for h in result["excerpts"][1:]],
                         [("new", change), ("old", first)])
        self.write("p/log.txt", "new\nend\n")
        self.sha = self.commit()
        self.assertEqual(self.run_tool(explain_change, "p/log.txt", 1)["commit"], change)

    def test_history_symbol_rename_budget_and_shallow_boundary(self):
        result = self.run_tool(explain_change, "p/core.py", symbol="Worker.run")
        self.assertEqual(result["status"], "path_introduction")
        self.git("mv", "p/core.py", "p/renamed.py")
        self.sha = self.commit()
        result = self.run_tool(explain_change, "p/renamed.py", 2)
        self.assertEqual((result["status"], result["commit"]), ("path_introduction", self.sha))
        self.write("p/renamed.py", "#" * 1500 + "\n")
        self.sha = self.commit()
        r = self.run_tool(explain_change, "p/renamed.py", 1, max_bytes=1024)
        self.assertEqual(r["status"], "budget_exceeded")
        self.assertLessEqual(len(json.dumps(r).encode()), 1024)
        clone = self.root / "shallow"
        self.git("clone", "-q", "--no-local", "--depth=1", self.repo.as_uri(), str(clone))
        self.cfg = LabMemoryConfig(db_path=self.root / "unused", sources=[RegistrySource("repo", clone, kind="repository")])
        self.assertEqual(self.run_tool(explain_change, "p/renamed.py", 1)["status"], "history_gap")

    def test_dynamic_origin_and_import_used_before_binding(self):
        self.write("p/before.py", "def caller():\n    result = run()\n    from pp.decoy import run\n")
        self.sha = self.commit()
        self.assertEqual(self.run_tool(follow_symbol, "p/before.py", 2)["status"], "unresolved")

    def test_partial_references_and_ambiguous_history(self):
        self.write("p/long.py", "from pp.decoy import run\n" + "run()\n" * 12)
        self.write("p/owners.py", "class A:\n    def run(self): pass\nclass B:\n    def run(self): pass\n")
        self.sha = self.commit()
        res = self.run_tool(follow_symbol, "pp/decoy.py", 1, relation="references")
        self.assertEqual(res["status"], "partial_references")
        self.assertEqual(len([h for h in res["excerpts"] if h["role"] == "static_call_reference"]), 8)
        self.assertEqual(self.run_tool(explain_change, "p/owners.py", symbol="run")["status"], "history_gap")

    def test_implementation_follows_one_named_guard_but_skips_a_replaced_helper(self):
        body = ("class Worker:\n    def run(self):\n        if not self.allowed(): return 0\n"
                "        return 1\n    def allowed(self):\n        return self.rank == 0\n")
        self.write("p/core.py", body)
        self.sha = self.commit()
        result = self.run_tool(follow_symbol, "p/use.py", 4, relation="implementation")
        self.assertEqual(result["excerpts"][-1]["role"], "candidate_guard_helper")
        self.assertIn("self.rank == 0", result["excerpts"][-1]["text"])
        self.write("p/core.py", body + "    def configure(self):\n        self.allowed = lambda: True\n")
        self.sha = self.commit()
        self.assertNotIn("candidate_guard_helper", [h["role"] for h in self.run_tool(
            follow_symbol, "p/use.py", 4, relation="implementation")["excerpts"]])

    def test_mcp_discovery_and_calls_return_actionable_text(self):
        server = McpServer(self.cfg)
        tools = server.handle({"method":"tools/list"})["result"]["tools"]
        for name, line in [("follow_symbol", 4), ("trace_value", 5), ("explain_change", 4)]:
            definition = next(t for t in tools if t["name"] == name)
            self.assertTrue(definition["annotations"]["readOnlyHint"])
            res = server.handle({"method":"tools/call", "params":{"name":name,"arguments":dict(
                repo="repo", sha=self.sha, path="p/use.py", line=line)}})["result"]
            self.assertIn("structuredContent", res)
            self.assertIn(self.sha, res["content"][0]["text"])
