import unittest

import test_source_search

from nexa_code.mcp_server import McpServer
from nexa_code.service import retrieve


class SymbolAnchoredTests(unittest.TestCase):
    setUp = test_source_search.SourceSearchTests.setUp
    git = test_source_search.SourceSearchTests.git
    snapshot = test_source_search.SourceSearchTests.snapshot

    def test_one_call_combines_prose_and_two_exact_symbols(self):
        sha = self.snapshot({
            "display/axes.py": "def axis_mode(values):\n    return 'log' if min(values) > 0 else 'linear'\n",
            "display/limits.py": "def bounds(values):\n    return min(values), max(values)\n",
            "other/axes.py": "def axis_mode(values):\n    return 'linear'\n",
        })
        server = McpServer(self.config)
        listing = server.handle(dict(jsonrpc="2.0", id=1, method="tools/list"))["result"]
        self.assertEqual([tool["name"] for tool in listing["tools"]], ["read_evidence"])
        response = server.handle(dict(jsonrpc="2.0", id=2, method="tools/call", params={
            "name": "read_evidence",
            "arguments": {"sha": sha, "question": "Show the definitions of the supplied symbols.",
                          "symbols": ["display.axes.axis_mode", "display.limits.bounds"]},
        }))["result"]
        result = response["structuredContent"]
        self.assertEqual(result["retrieval_route"], "symbol_anchored_source")
        self.assertEqual([hit["symbol"] for hit in result["excerpts"]], ["axis_mode", "bounds"])
        self.assertFalse(result["test_relationship_verified"])

    def test_symbol_overrides_neither_scope_nor_proof(self):
        sha = self.snapshot({"one.py": "def answer():\n    return 42\n",
                             "two.py": "def answer():\n    return 7\n"})
        for symbols, question in (
            (["answer"], "Show the definition of answer."),
            (["one.answer"], "Show the definition of answer in two.py."),
            (["one.answer"], "Show proof that a test verifies answer returns 99."),
        ):
            with self.subTest(question=question):
                result = retrieve(self.config, question, sha=sha, symbols=symbols)
                self.assertEqual((result["status"], result["excerpts"]), ("insufficient_evidence", []))

    def test_behavior_hints_enter_normal_relevance_path(self):
        sha = self.snapshot({
            "axes/scale.py": "def axis_threshold():\n    return 8\n",
            "axes/plot.py": "from axes.scale import axis_threshold\ndef plot_axis():\n    return axis_threshold()\n",
            "unrelated.py": "def render():\n    return 'not a threshold'\n",
        })
        for hint in (None, "axes.scale.axis_threshold", "axes.plot.plot_axis", "unrelated.render"):
            with self.subTest(hint=hint):
                kwargs = {"symbols": [hint]} if hint else {}
                result = retrieve(self.config, "Where is the axis threshold returned?", sha=sha, **kwargs)
                self.assertNotEqual(result["retrieval_route"], "symbol_anchored_source")
                paths = {hit["path"] for hit in result["excerpts"]}
                self.assertIn("axes/scale.py", paths)
                self.assertNotIn("unrelated.py", paths)
                self.assertFalse(result["test_relationship_verified"])

    def test_rejects_malformed_symbols(self):
        for symbols in ("answer", [], ["answer", "answer"], ["one/answer"]):
            with self.subTest(symbols=symbols), self.assertRaises(ValueError):
                retrieve(self.config, "Show the result.", symbols=symbols)
