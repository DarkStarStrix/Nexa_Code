"""Independent mixed-obligation regressions for the artifact/proof boundary."""

import unittest

from nexa_code.query_intent import intent
import test_source_search


class NavigationContractIndependentReview(unittest.TestCase):
    def test_later_truth_question_cannot_become_artifact_navigation(self):
        for question in (
            "Show the test, and does it actually catch malformed records?",
            "Which test rejects malformed records, and is its assertion reachable?",
        ):
            with self.subTest(question=question):
                self.assertEqual(intent(question), "proof")

    def test_embedded_judgment_cannot_become_artifact_navigation(self):
        for question in (
            "Find the test and tell me if it actually catches malformed records.",
            "Find the test and confirm it catches malformed records.",
        ):
            with self.subTest(question=question):
                self.assertEqual(intent(question), "proof")

    def test_artifact_and_identifier_controls_keep_navigation(self):
        for question in (
            "Which test rejects malformed records?",
            "Show the test asserting malformed-record rejection.",
            "Find tests named `test_guarantees_order`.",
        ):
            with self.subTest(question=question):
                self.assertEqual(intent(question), "test_source")


class MixedNavigationEndpointReview(unittest.TestCase):
    setUp = test_source_search.SourceSearchTests.setUp
    git = test_source_search.SourceSearchTests.git
    snapshot = test_source_search.SourceSearchTests.snapshot
    query = test_source_search.SourceSearchTests.query

    def test_mixed_truth_request_cannot_publish_navigation_as_its_answer(self):
        self.snapshot(
            {
                "engine.py": "def validate_record(record):\n    if not record:\n        raise ValueError('malformed record')\n",
                "tests/test_engine.py": "import pytest\nfrom engine import validate_record\ndef test_reject_record():\n    with pytest.raises(ValueError, match='malformed record'):\n        validate_record('')\n",
            }
        )
        result = self.query(
            "Show the test, and does it actually catch malformed records?"
        )
        self.assertEqual(result["retrieval_route"], "strict_relationship")
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["excerpts"], [])
        self.assertNotIn("behavior_proof", result)


if __name__ == "__main__":
    unittest.main()
