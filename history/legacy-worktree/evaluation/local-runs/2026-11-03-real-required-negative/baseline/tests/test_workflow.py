import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from nexa_code.index import db_path
from nexa_code.workflow import choose_followup, evidence_workflow
from lab_memory_mcp.config import LabMemoryConfig, load_config

class WorkflowTests(unittest.TestCase):
    def test_no_follow_up_for_absent_answer(self):
        first = dict(repo="r", sha="a"*40, scope="", status="insufficient_evidence", reason="No evidence", excerpts=[])
        with patch("nexa_code.workflow.Revision"), patch("nexa_code.workflow.read_revision_evidence", return_value=first), patch("nexa_code.workflow.follow_in_query") as follow:
            result = evidence_workflow(None,"r","a"*40,"missing")
        follow.assert_not_called()
        self.assertEqual(result["status"],"insufficient_evidence")
        self.assertIsNone(result["followup"])

    def test_candidate_call_is_explicit_and_unrelated_result_is_not_promoted(self):
        first = dict(repo="r", sha="a"*40, scope="", status="unlinked_candidates", reason="unlinked", excerpts=[dict(path="tests/test_one.py",start_line=1,text="def test_rank_filter():\n    cb.run() # rank filter work\n    assert rank == 0")])
        candidate = choose_followup("where does the rank filter work", first)
        self.assertEqual((candidate["line"],candidate["symbol"]),(2,"cb.run"))
        follow = dict(status="unresolved",reason="ambiguous",excerpts=[dict(path="other.py",text="unverified")])
        with patch("nexa_code.workflow.Revision"), patch("nexa_code.workflow.read_revision_evidence", return_value=first), patch("nexa_code.workflow.follow_in_query", return_value=follow):
            result = evidence_workflow(None,"r","a"*40,"where does the rank filter work")
        self.assertEqual(result["excerpts"],first["excerpts"])
        self.assertEqual(result["followup"]["status"],"unresolved")
        self.assertEqual(result["status"],"unlinked_candidates")

    def test_index_override_is_absolute_and_cannot_alias_document_store(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = LabMemoryConfig(db_path=Path(d)/"docs.sqlite")
            with patch.dict(os.environ,{"NEXA_CODE_INDEX_PATH": str(Path(d)/"custom.sqlite")}):
                self.assertEqual(db_path(cfg),Path(d)/"custom.sqlite")
            with patch.dict(os.environ,{"NEXA_CODE_INDEX_PATH": "relative.sqlite"}):
                with self.assertRaises(ValueError): db_path(cfg)
            with patch.dict(os.environ,{"NEXA_CODE_INDEX_PATH": str(cfg.db_path)}):
                with self.assertRaises(ValueError): db_path(cfg)

    def test_configured_index_path_and_environment_precedence(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            config = root / "config.yml"
            config.write_text(f"db_path: {root}/docs.sqlite\ncode_index_path: {root}/index.sqlite\n"
                              f"sources_path: {root}/sources.yml\nnodes_path: {root}/nodes.yml\n")
            parsed = load_config(config)
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(db_path(parsed), root / "index.sqlite")
            with patch.dict(os.environ, {"NEXA_CODE_INDEX_PATH": str(root / "override.sqlite")}):
                self.assertEqual(db_path(parsed), root / "override.sqlite")
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(ValueError):
                    db_path(LabMemoryConfig(code_index_path=Path("relative")))
                with self.assertRaises(ValueError):
                    db_path(LabMemoryConfig(db_path=root / "docs.sqlite", code_index_path=root / "docs.sqlite"))
