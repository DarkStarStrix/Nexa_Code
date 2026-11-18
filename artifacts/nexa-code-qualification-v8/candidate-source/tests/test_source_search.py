"""Generic retrieval contracts across independent domains, not known question templates."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.service import retrieve
from nexa_code.repository import Revision


class SourceSearchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "core.hooksPath", str(self.root / "no-hooks"))
        self.config = CodeConfig(
            sources=[RegistrySource("demo", self.repo)],
            code_index_path=self.root / "cache.sqlite",
        )

    def git(self, *args):
        return subprocess.check_output(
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
            text=True,
        ).strip()

    def snapshot(self, files):
        for name, body in files.items():
            p = self.repo / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body)
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def query(self, q, **kwargs):
        return retrieve(self.config, q, **kwargs)

    def test_inverse_operations_and_paraphrases_across_domains(self):
        self.snapshot(
            {
                "engine.py": """def save_snapshot(state):
    save_bytes(state)
def restore_snapshot(destination, document):
    destination.load_state_dict(document)
def persist_archive(record):
    write_bytes(record)
def recover_archive(target, record):
    target.load_state_dict(record)
"""
            }
        )
        for subject, operation, expected, forbidden in [
            ("snapshot", "restoration", "restore_snapshot", "save_snapshot"),
            ("snapshot", "resuming", "restore_snapshot", "save_snapshot"),
            ("archive", "recovery", "recover_archive", "persist_archive"),
        ]:
            with self.subTest(subject=subject, operation=operation):
                result = self.query(f"How does {subject} {operation} work?")
                symbols = [h["symbol"] for h in result["excerpts"]]
                self.assertIn(expected, symbols)
                self.assertNotIn(forbidden, symbols)
                self.assertEqual(result["status"], "source_evidence")
                self.assertFalse(result["coverage_complete"])
        result = self.query("Show snapshot loading rather than saving.")
        self.assertNotIn("save_snapshot", [h["symbol"] for h in result["excerpts"]])

    def test_same_class_field_context_uses_no_payload_or_method_template(self):
        self.snapshot(
            {
                "bundle.py": """class BundleAgent:
    def resume_bundle(self, document):
        self.transferred_blob = document
    def activate(self, destination):
        destination.load_state_dict(self.transferred_blob)
"""
            }
        )
        result = self.query("How does bundle restoration work?")
        consumer = next(
            h for h in result["excerpts"] if h["symbol"] == "BundleAgent.activate"
        )
        self.assertIn("same_class_field_use", consumer["relationship_hint"])
        self.assertFalse(result["test_relationship_verified"])

    def test_comments_and_docstrings_do_not_establish_restore_operation(self):
        self.snapshot(
            {
                "engine.py": '''def save_snapshot(state):
    """Restoration recovery resume load snapshot."""
    save_bytes(state)
def snapshot(state):
    # restore resume recovery load snapshot
    save_bytes(state)
'''
            }
        )
        self.assertEqual(
            self.query("How does snapshot restoration work?")["excerpts"], []
        )

    def test_camelcase_class_method_and_non_symbol_key(self):
        self.snapshot(
            {
                "cache.py": """class CapsuleCache:
    def validate_payload(self, payload):
        if not isinstance(payload.get("model_state"), dict):
            raise ValueError("invalid model state")
        return payload
"""
            }
        )
        r = self.query("Where does capsule cache validate model_state?")
        self.assertEqual(r["excerpts"][0]["symbol"], "CapsuleCache.validate_payload")

    def test_exact_definitions_are_ambiguous_until_scoped(self):
        body = "class UniqueOwner:\n    pass\n"
        self.snapshot({"one/owner.py": body, "two/owner.py": body})
        self.assertEqual(self.query("Where is UniqueOwner defined?")["excerpts"], [])
        self.assertEqual(
            self.query("Where is UniqueOwner defined?", scope="one")["status"],
            "definition",
        )

    def test_committed_identity_and_uncommitted_changes(self):
        sha = self.snapshot(
            {
                "engine.py": "def restore_archive(model, payload):\n    model.load_state_dict(payload)\n"
            }
        )
        first = self.query("How does archive restoration work?")
        (self.repo / "engine.py").write_text(
            "def save_archive(model):\n    save_bytes(model)\n"
        )
        self.assertEqual(self.query("How does archive restoration work?"), first)
        self.git("add", ".")
        self.git("commit", "-qm", "new")
        self.assertEqual(
            self.query("How does archive restoration work?", sha=sha), first
        )
        self.assertEqual(
            self.query("How does archive restoration work?")["excerpts"], []
        )

    def test_missing_scope_and_invented_subjects_abstain(self):
        self.snapshot(
            {
                "engine.py": "def restore_snapshot(target, payload):\n    target.load_state_dict(payload)\n"
            }
        )
        self.assertEqual(
            self.query("How does snapshot restoration work?", scope="other")[
                "excerpts"
            ],
            [],
        )
        self.assertEqual(
            self.query("Where do teleport quasarwalrus snapshots live?")["excerpts"], []
        )

    def test_verified_blob_failure_is_not_hidden_by_abstention(self):
        self.snapshot(
            {
                "engine.py": "def restore_archive(model, payload):\n    model.load_state_dict(payload)\n"
            }
        )
        self.query("How does archive restoration work?")
        original = Revision.git

        def corrupt(revision, *args):
            if args[:2] == ("cat-file", "blob"):
                return b"corrupted source"
            return original(revision, *args)

        with (
            patch.object(Revision, "git", corrupt),
            self.assertRaisesRegex(ValueError, "Invalid Git source blob"),
        ):
            self.query("How does archive restoration work?")

    def test_byte_budget_does_not_publish_partial_lines(self):
        self.snapshot(
            {
                "engine.py": 'def restore_archive(model, payload):\n    marker = "'
                + ("x" * 3000)
                + '"\n    model.load_state_dict(payload)\n'
            }
        )
        result = self.query("How does archive restoration work?", max_bytes=1024)
        self.assertEqual(result["status"], "budget_exceeded")
        self.assertEqual(result["excerpts"], [])
        self.assertLessEqual(
            len(json.dumps(result, separators=(",", ":")).encode()), 1024
        )

    def test_proof_questions_cannot_use_source_relevance_as_proof(self):
        self.snapshot(
            {
                "engine.py": "def restore_archive(model, payload):\n    model.load_state_dict(payload)\n"
            }
        )
        result = self.query(
            "Which test proves restoration always succeeds for every archive?"
        )
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["excerpts"], [])
        self.assertEqual(result["retrieval_route"], "strict_relationship")

    def test_excluded_sensitive_file_cannot_supply_definition(self):
        self.snapshot(
            {
                ".env.local": "class SensitiveOwner:\n    pass\n",
                "engine.py": "class PublicOwner:\n    pass\n",
            }
        )
        self.assertEqual(self.query("Where is SensitiveOwner defined?")["excerpts"], [])

    def test_declaration_questions_find_fields_and_enum_values(self):
        self.snapshot(
            {
                "palette.py": "from enum import Enum\nclass PaletteLevel(Enum):\n    SOFT = 'soft'\n    BOLD = 'bold'\ndef notify_palette(level):\n    return level == PaletteLevel.SOFT\n"
            }
        )
        result = self.query("Which palette level values are permitted?")
        self.assertEqual(result["excerpts"][0]["symbol"], "PaletteLevel")
        self.assertIn("BOLD = 'bold'", result["excerpts"][0]["text"])
        self.assertFalse(result["test_relationship_verified"])

    def test_property_question_does_not_select_a_state_mutator(self):
        self.snapshot(
            {
                "lamp.py": "class Lamp:\n    @property\n    def state(self):\n        return self._state\n    def update_state(self, value):\n        self._state = value\n"
            }
        )
        result = self.query("Show the public state property of the lamp.")
        self.assertEqual([h["symbol"] for h in result["excerpts"]], ["Lamp.state"])
        self.assertIn("@property", result["excerpts"][0]["text"])

    def test_property_navigation_handles_relative_module_imports(self):
        self.snapshot(
            {
                "p/__init__.py": "",
                "p/helper.py": "",
                "p/lamp.py": "from . import helper\nclass Lamp:\n    @property\n    def state(self):\n        return self._state\n",
            }
        )
        result = self.query("Show the public state property of the lamp.")
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual([h["symbol"] for h in result["excerpts"]], ["Lamp.state"])


if __name__ == "__main__":
    unittest.main()
