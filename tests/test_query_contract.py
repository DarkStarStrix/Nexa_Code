"""Query intent and coverage across independent source domains."""

import unittest
from unittest.mock import patch
import test_source_search
from nexa_code.query_intent import intent
from nexa_code.source_search import request


class QueryContractTests(unittest.TestCase):
    setUp = test_source_search.SourceSearchTests.setUp
    git = test_source_search.SourceSearchTests.git
    snapshot = test_source_search.SourceSearchTests.snapshot
    query = test_source_search.SourceSearchTests.query

    def test_identifier_tokens_are_not_requested_operations(self):
        operations, _, _, names = request(
            "Show Gate.check_timeout handling recovery_timeout and save_interval."
        )
        self.assertEqual(operations, set())
        self.assertIn("recovery_timeout", names)

    def test_library_camelcase_names_are_not_mandatory_definitions(self):
        self.snapshot(
            {
                "engine.py": """import numpy as matrix
import torch as tensor
import random as entropy
def restore_generator(book):
    matrix.random.set_state(book["array"])
    tensor.set_rng_state(book["tensor"])
    entropy.setstate(book["python"])
"""
            }
        )
        r = self.query("Show restoration of NumPy, PyTorch and Python generator state.")
        self.assertEqual(r["status"], "source_evidence")
        self.assertIn("restore_generator", [h["symbol"] for h in r["excerpts"]])

    def test_save_inverse_still_rejected_when_named_explicitly(self):
        self.snapshot(
            {
                "engine.py": "def save_archive(target, document):\n    target.write_document(document)\n"
            }
        )
        self.assertEqual(
            self.query("Show save_archive restoration rather than saving.")["excerpts"],
            [],
        )

    def test_test_discovery_returns_source_without_proof(self):
        self.snapshot(
            {
                "engine.py": "def restore_archive(x):\n    return x\n",
                "tests/test_engine.py": """from engine import restore_archive as apply_record
def test_record_roundtrip():
    assert apply_record(4) == 4
""",
            }
        )
        r = self.query("Find test source for restore_archive and show its assertion.")
        self.assertEqual(r["status"], "source_evidence")
        self.assertEqual(r["search_intent"], "test_source")
        self.assertEqual(r["excerpts"][0]["symbol"], "test_record_roundtrip")
        self.assertEqual(r["excerpts"][0]["role"], "test")
        self.assertFalse(r["test_relationship_verified"])
        self.assertFalse(r["runtime_verified"])

    def test_proof_and_ambiguous_relationships_keep_strict_route(self):
        for q in [
            "Which test proves restoration succeeds?",
            "Which test verifies restoration?",
            "Where is invalid state rejected and tested?",
            "Find tests and prove they guarantee recovery.",
        ]:
            self.assertEqual(intent(q), "proof")
        self.snapshot({"engine.py": "def restore_archive(x):\n    return x\n"})
        with patch(
            "nexa_code.service.source_search",
            side_effect=AssertionError("proof fallback"),
        ):
            r = self.query("Which test proves all archive restoration always succeeds?")
        self.assertEqual(r["status"], "insufficient_evidence")
        self.assertEqual(r["excerpts"], [])

    def test_multiple_methods_cover_validation_and_computation(self):
        self.snapshot(
            {
                "engine.py": """class WorkPlan:
    def validate(self, total):
        if total < 1:
            raise ValueError("invalid total")
    def cycles(self, total, width):
        return total // width
"""
            }
        )
        r = self.query(
            "Show WorkPlan.validate and WorkPlan.cycles: validation and calculation."
        )
        self.assertEqual(
            {h["symbol"] for h in r["excerpts"]},
            {"WorkPlan.validate", "WorkPlan.cycles"},
        )

    def test_finally_restoring_saved_settings_is_executable_context(self):
        self.snapshot(
            {
                "engine.py": """from contextlib import contextmanager
@contextmanager
def settings_scope(backend):
    previous = backend.read_setting()
    try:
        backend.set_setting(True)
        yield
    finally:
        backend.set_setting(previous)
"""
            }
        )
        r = self.query("Show settings_scope restoring the previous settings.")
        self.assertEqual(r["status"], "source_evidence")
        self.assertIn("backend.set_setting(previous)", r["excerpts"][0]["text"])

    def test_private_symbols_and_negated_actions_are_generic(self):
        operations, excluded, _, names = request("Find _build_manifest without saving.")
        self.assertIn("_build_manifest", names)
        self.assertEqual(operations, set())
        self.assertEqual(excluded, {"save"})
        self.snapshot(
            {
                "engine.py": "def expire_tokens(cache):\n    cache.expire()\ndef release_tokens(cache):\n    cache.release()\n"
            }
        )
        r = self.query("Find code that expires tokens without explicit release.")
        self.assertEqual([h["symbol"] for h in r["excerpts"]], ["expire_tokens"])

    def test_question_about_test_behavior_is_not_source_discovery(self):
        self.assertEqual(intent("Which test rejects a malformed record?"), "proof")
        self.assertEqual(intent("Does this test catch a malformed record?"), "proof")
        self.assertEqual(
            intent("Locate test source for malformed records."), "test_source"
        )

    def test_constant_setting_in_finally_is_not_saved_state_restoration(self):
        self.snapshot(
            {
                "engine.py": "def settings_scope(backend):\n    replacement = 42\n    try:\n        yield\n    finally:\n        backend.set_setting(replacement)\n"
            }
        )
        self.assertEqual(
            self.query("Show settings_scope restoring the previous setting.")[
                "excerpts"
            ],
            [],
        )

    def test_each_named_subject_has_its_own_operation_constraint(self):
        self.snapshot(
            {
                "engine.py": 'class Panel:\n    def validate(self, size):\n        if size < 1:\n            raise ValueError("invalid size")\n    def pages(self, size, width):\n        return size // width\n'
            }
        )
        r = self.query(
            "Find Panel.pages arithmetic alongside validation in Panel.validate."
        )
        self.assertEqual(
            {h["symbol"] for h in r["excerpts"]}, {"Panel.validate", "Panel.pages"}
        )

    def test_generic_inflections_preserve_exact_words_and_stems(self):
        from nexa_code.source_search import words

        for text, stem in [
            ("partitioning", "partition"),
            ("clipping", "clip"),
            ("randomness", "random"),
        ]:
            self.assertIn(stem, words(text))
            self.assertIn(text, words(text))

    def test_mixed_source_and_test_roles_have_independent_rank_floors(self):
        self.snapshot(
            {
                "engine.py": "def restore_archive(target, payload):\n    target.load_state_dict(payload)\n",
                "tests/test_engine.py": "from engine import restore_archive as apply_record\ndef test_invalid_record():\n    import pytest\n    with pytest.raises(ValueError):\n        apply_record(None, {})\n",
            }
        )
        r = self.query(
            "Find restore_archive implementation and test source for invalid records."
        )
        self.assertEqual({h["role"] for h in r["excerpts"]}, {"implementation", "test"})
        self.assertFalse(r["test_relationship_verified"])

    def test_literal_field_references_seed_test_discovery(self):
        self.snapshot(
            {
                "tests/test_engine.py": "def test_release_cleanup():\n    event = get_event()\n    assert event.cleanup_complete\n"
            }
        )
        r = self.query("Find test source containing cleanup_complete.")
        self.assertEqual(r["status"], "source_evidence")
        self.assertEqual(r["excerpts"][0]["symbol"], "test_release_cleanup")

    def test_class_query_expands_module_relative_methods(self):
        self.snapshot(
            {
                "package/ledger.py": "class WorkLedger:\n    def allocate(self, request):\n        return request\n    def release(self, request):\n        return request\n"
            }
        )
        r = self.query("Where does WorkLedger allocate resources?")
        self.assertEqual([h["symbol"] for h in r["excerpts"]], ["WorkLedger.allocate"])

    def test_behavior_clause_outranks_owner_only_registration(self):
        self.snapshot(
            {
                "alerts.py": """class AlertManager:
    def register_backend(self, backend):
        self._backends.append(backend)

    def alert(self, alert_obj):
        for backend in self._backends:
            try:
                backend.send(alert_obj)
            except Exception:
                continue
"""
            }
        )
        result = self.query(
            "Where does AlertManager alert dispatch errors?"
        )
        self.assertEqual(result["excerpts"][0]["symbol"], "AlertManager.alert")
        self.assertGreaterEqual(result["excerpts"][0]["covered_clauses"], 1)
