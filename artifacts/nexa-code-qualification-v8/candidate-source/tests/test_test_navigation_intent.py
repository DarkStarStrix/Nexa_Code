import unittest

from nexa_code.query_intent import intent
import test_source_search


class TestNavigationIntentTests(unittest.TestCase):
    setUp = test_source_search.SourceSearchTests.setUp
    git = test_source_search.SourceSearchTests.git
    snapshot = test_source_search.SourceSearchTests.snapshot
    query = test_source_search.SourceSearchTests.query

    def test_source_locations_do_not_request_behavior_certification(self):
        for question in (
            "Which test rejects an invalid envelope?",
            "Find the test checking that a cask is closed.",
            "Show the test that verifies an invalid envelope raises ValueError.",
            "Where are envelope errors asserted?",
            "Where is an empty file tested?",
        ):
            with self.subTest(question=question):
                self.assertEqual(intent(question), "test_source")

    def test_proof_and_mixed_judgment_obligations_override_location(self):
        for question in (
            "Which test proves envelopes cannot reach launch?",
            "Find evidence that rejection happens before launch.",
            "Does this test actually exercise the redirected envelope?",
            "Does this test catch malformed envelopes? Show its source.",
            "Does `test_reject_envelope` actually reject a malformed envelope?",
            "Find the test and determine whether its mock targets the called launcher.",
            "Find tests and verify that all envelopes are rejected.",
            "Give a formal argument that order is preserved, including its default argument.",
        ):
            with self.subTest(question=question):
                self.assertEqual(intent(question), "proof")

    def test_identifier_spelling_and_ordinary_callers_are_not_proof_obligations(self):
        self.assertEqual(
            intent("Find tests named `test_guarantees_order`."), "test_source"
        )
        self.assertEqual(intent("Where is `GuaranteeRecord` declared?"), "source")
        self.assertEqual(intent("Where is the envelope helper exercised?"), "source")

    def test_navigation_publishes_source_with_no_proof_claim(self):
        self.snapshot(
            {
                "engine.py": "def validate_envelope(value):\n    if not value:\n        raise ValueError('invalid envelope')\n",
                "tests/test_engine.py": "import pytest\nfrom engine import validate_envelope\ndef test_invalid_envelope():\n    with pytest.raises(ValueError, match='invalid envelope'):\n        validate_envelope('')\n",
            }
        )
        result = self.query("Which test rejects an invalid envelope?")
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual(
            [p["path"] for p in result["excerpts"]], ["tests/test_engine.py"]
        )
        self.assertFalse(result["test_relationship_verified"])
        self.assertFalse(result["runtime_verified"])
        self.assertIsNone(result["link"])
        self.assertNotIn("behavior_proof", result)
        proof = self.query("Which test proves all envelopes are rejected?")
        self.assertEqual(proof["status"], "insufficient_evidence")
        self.assertEqual(proof["excerpts"], [])
