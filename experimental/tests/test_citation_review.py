import json
import unittest

from experimental.citation_review import CitationReview, INSTRUCTIONS
from experimental.decision_context import prepare


class CitationTests(unittest.TestCase):
    def setUp(self):
        self.ctx = prepare(
            "When does the handler reject a fee?",
            [
                ["a.py", 4, 7, "config = 42\n# uncited\nfee = '€|7'\ncheck(fee)"],
                ["b.py", 10, 12, "if invalid(fee):\n    raise BadFee\n"],
            ],
            repo="shop",
            root=".",
            sha="b" * 40,
        )
        self.raw = json.dumps(
            dict(
                facts=[
                    "The config is 42.",
                    "The caller passes €|7.",
                    "Invalid fees raise.",
                ],
                proof=[["A4"], ["A6-A7"], ["A7", "B10-B11"]],
                gaps=["other modes."],
            )
        )
        self.review = CitationReview.prepare(self.ctx, self.raw)

    def test_prompt_is_blind_and_contains_only_proposed_source(self):
        packet = json.loads(self.review.prompt.removeprefix(INSTRUCTIONS + "\n"))
        self.assertEqual(set(packet), {"question", "answer", "citations"})
        self.assertEqual(packet["answer"], self.ctx.submit(self.raw)[0]["answer"])
        self.assertEqual(
            packet["citations"],
            [
                [1, "a.py", 4, 4, "config = 42"],
                [2, "a.py", 6, 7, "fee = '€|7'\ncheck(fee)"],
                [3, "b.py", 10, 11, "if invalid(fee):\n    raise BadFee"],
            ],
        )

    def test_review_preserves_text_original_provenance_and_order(self):
        original, before = self.ctx.submit(self.raw)
        submission, audit = self.review.submit('{"context":[1],"direct":[3,2]}')
        self.assertEqual(submission["answer"].encode(), original["answer"].encode())
        self.assertEqual(submission["citations"], original["citations"][1:])
        self.assertEqual(audit["indices"], [1, 2])
        self.assertEqual(audit["context_only_facts"], [0])
        self.assertEqual(audit["original"]["citations"], original["citations"])
        for k, v in before.items():
            self.assertEqual(audit["original"][k], json.loads(json.dumps(v)))
        # Mutating output must not change the frozen proposal.
        submission["citations"][0][1] = 100
        self.assertEqual(audit["original"]["citations"], original["citations"])
        same, _ = self.review.submit('{"context":[],"direct":[1,2,3]}')
        self.assertEqual(same, original)

    def test_bad_proof_cannot_be_hidden_by_removal(self):
        for label in ("A1", "B12", "A4-A90", "C1"):
            with self.subTest(label=label), self.assertRaises(ValueError):
                CitationReview.prepare(self.ctx, self.raw.replace("A4", label))
        with self.assertRaises(ValueError):
            CitationReview.prepare(self.ctx, '{"facts":[],"proof":[],"gaps":["a"]}')

    def test_reject_unaccounted_forged_or_duplicate_votes(self):
        for direct, other in (
            ([], [1, 2, 3]),
            ([True], [2, 3]),
            ([1.0], [2, 3]),
            ([1, 2], [2]),
            (2, [1, 3]),
            ([1, 2], "3"),
            ([1, 2], []),
            ([1, 3], [4]),
            ([0], [1, 2]),
        ):
            with (
                self.subTest(direct=direct, other=other),
                self.assertRaises(ValueError),
            ):
                self.review.submit(json.dumps(dict(direct=direct, context=other)))
        for invalid in (
            '{"direct":[1],"context":[2,3],"answer":"rewrite"}',
            '{"direct":[],"direct":[1],"context":[2,3]}',
            "[]",
            "{}",
        ):
            with self.assertRaises(ValueError):
                self.review.submit(invalid)
