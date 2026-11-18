import io
import json
import os
import unittest
from unittest.mock import patch

from lab_memory_mcp.config import LabMemoryConfig
from lab_memory_mcp.mcp_server import McpServer
from nexa_code.halo import evidence_span


class HaloLoopTests(unittest.TestCase):
    def setUp(self):
        self.server = McpServer(LabMemoryConfig(), identity="Nexa_Code")
        self.evidence = {
            "repo": "private", "sha": "abc", "scope": "", "status": "unlinked_candidates",
            "reason": "No unique link.", "parser_failure_count": 1, "link": None,
            "excerpts": [dict(path="private.py", blob="123", role="candidate", start_line=1,
                              end_line=2, anchor_line=2, text="# confidential\nsecret = 3\n", encoding="utf-8")],
        }
        self.server.tools["read_evidence"] = lambda args: self.evidence
        self.request = {"id": 1, "method": "tools/call",
                        "params": {"name": "read_evidence", "arguments": {"question": "private prompt"}}}

    def test_compact_preserves_the_full_structured_result_and_evidence_limits(self):
        old = self.server.handle(self.request)["result"]
        self.request["params"]["arguments"]["compact"] = True
        new = self.server.handle(self.request)["result"]
        self.assertEqual(json.loads(old["content"][0]["text"]), new["structuredContent"])
        view = new["content"][0]["text"]
        for value in ("private@abc", "unlinked_candidates", "No unique link.", "Parser failures in scope: 1",
                      '"private.py":1-2', "anchor 2, blob 123", self.evidence["excerpts"][0]["text"]):
            self.assertIn(value, view)
        self.assertLess(len(view.encode()), len(old["content"][0]["text"].encode()))
        self.request["params"]["arguments"]["compact"] = "yes"
        self.assertTrue(self.server.handle(self.request)["result"]["isError"])

    def stream(self, enabled):
        stdin = io.StringIO(json.dumps(self.request) + "\n")
        stdout = io.StringIO()
        with patch.dict(os.environ, {"NEXA_CODE_HALO": enabled}), patch("sys.stdin", stdin), patch("sys.stdout", stdout):
            self.server.serve_stdio()
        return json.loads(stdout.getvalue())["result"]

    def test_export_is_opt_in_metadata_only_and_correlates_one_actual_call(self):
        with patch("nexa_code.halo.export_span") as export:
            self.assertNotIn("_meta", self.stream("0"))
            export.assert_not_called()
            result = self.stream("1")
            export.assert_called_once()
            span = export.call_args.args[0]
            self.assertEqual(span["traceId"], result["_meta"]["nexa_code/trace_id"])
            self.assertEqual(span["status"]["code"], 1)
            payload = json.dumps(span)
            for value in ("private", "secret", "confidential", "No unique link."):
                self.assertNotIn(value, payload)
            self.assertIn("unlinked_candidates", payload)

    def test_failed_collector_does_not_turn_retrieval_into_a_failure(self):
        with patch("nexa_code.halo.export_span", side_effect=OSError("offline")), patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(self.stream("1")["structuredContent"], self.evidence)
            self.assertIn("0/1", err.getvalue())
        span = evidence_span({"isError": True}, 100, 20, 40, "a" * 32)
        self.assertEqual(span["status"]["code"], 2)
        self.assertEqual(span["endTimeUnixNano"], "120")
