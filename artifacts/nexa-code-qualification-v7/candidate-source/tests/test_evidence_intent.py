import unittest

from nexa_code.query_intent import intent


class EvidenceIntentTests(unittest.TestCase):
    def test_evidence_argument_requests_keep_strict_proof_obligations(self):
        for question in (
            "Give unit evidence that the decoder rejects malformed input.",
            "Give complete local evidence for ParserError preserving its token.",
            "Find a source/test argument that an encoder preserves input order.",
        ):
            with self.subTest(question=question):
                self.assertEqual(intent(question), "proof")

    def test_plain_source_and_test_discovery_keep_their_navigation_modes(self):
        for question, expected in (
            ("Where does the decoder reject malformed input?", "source"),
            ("Find decoder tests.", "test_source"),
            (
                "Show the production implementation and decoder tests.",
                "source_and_tests",
            ),
            ("Where is the evidence record defined?", "source"),
        ):
            with self.subTest(question=question):
                self.assertEqual(intent(question), expected)
