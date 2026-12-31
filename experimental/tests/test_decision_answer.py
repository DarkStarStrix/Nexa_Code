import json
import unittest

from experimental.decision_answer import normalize
from experimental.source_refs import SourceRefs


class DecisionAnswerTests(unittest.TestCase):
    def setUp(self):
        self.refs = SourceRefs()
        rows = [
            ["events.py", 17, 19, "if enabled:\n    add(clean)\n    notify()"],
            ["events.py", 21, 21, "return count"],
            ["text.py", 5, 5, "clean = lambda s: s.strip().lower()"],
        ]
        for row in self.refs.mark(rows):
            self.refs.accept(row)

    def test_all_facts_precede_compaction_and_keep_their_proof(self):
        facts = [
            "The handler only registers clean when enabled.",
            "Clean trims whitespace and lowercases.",
            "Notification follows registration.",
        ]
        proof = [["A17-A18"], ["A18", "B5"], ["A18-A19"]]
        raw = json.dumps(dict(facts=facts, proof=proof, gaps=[]))
        submission, audit = normalize(self.refs, raw)
        self.assertEqual(submission["answer"], " ".join(facts))
        self.assertEqual(
            submission["citations"], [["events.py", 17, 19], ["text.py", 5, 5]]
        )
        self.assertEqual(
            audit["links"],
            [
                (facts[0], [(0, "A17-A18")]),
                (facts[1], [(0, "A18"), (1, "B5")]),
                (facts[2], [(0, "A18-A19")]),
            ],
        )
        self.assertEqual(
            audit["subranges"], [[0, 0, 17, 18], [1, 0, 18, 18], [2, 0, 18, 19]]
        )

    def test_unpaired_or_unseen_step_cannot_disappear(self):
        facts = ["It registers clean.", "It notifies.", "It returns count."]
        for proof in (
            [["A18"], ["A21"]],
            [["A18"], [], ["A21"]],
            [["A18"], ["A19-A21"], ["A21"]],
            [["A18"], ["A19"], ["A21"], ["B5"]],
            [["A18"], "A19", ["A21"]],
        ):
            with self.subTest(proof=proof), self.assertRaises(ValueError):
                normalize(
                    self.refs, json.dumps(dict(facts=facts, proof=proof, gaps=[]))
                )

    def test_explicit_gap_and_legacy_format_do_not_mix(self):
        chain = dict(facts=["It notifies."], proof=[["A19"]], gaps=["delivery."])
        submission, _ = normalize(self.refs, json.dumps(chain))
        self.assertEqual(
            submission["answer"], "It notifies. Missing evidence for delivery."
        )
        chain["claims"] = [{"fact": "Other.", "proof": ["A21"]}]
        with self.assertRaises(ValueError):
            normalize(self.refs, json.dumps(chain))

    def test_public_facts_and_lossless_shared_proof(self):
        facts = [
            "When enabled, the handler registers clean.",
            "It then sends a notification.",
            "The registered function trims whitespace before lowercasing.",
        ]
        claims = [
            {"fact": facts[0], "proof": ["A17-A18"]},
            {"fact": facts[1], "proof": ["A18-A19"]},
            {"fact": facts[2], "proof": ["A18", "B5"]},
        ]
        raw = json.dumps({"claims": claims, "gaps": []})
        submission, audit = normalize(self.refs, raw)
        self.assertEqual(
            submission,
            {
                "answer": " ".join(facts),
                "citations": [["events.py", 17, 19], ["text.py", 5, 5]],
            },
        )
        self.assertEqual(
            audit["links"],
            [
                (facts[0], [(0, "A17-A18")]),
                (facts[1], [(0, "A18-A19")]),
                (facts[2], [(0, "A18"), (1, "B5")]),
            ],
        )
        self.assertEqual(
            audit["subranges"], [[0, 0, 17, 18], [1, 0, 18, 19], [2, 0, 18, 18]]
        )

    def test_missing_proof_is_public_even_without_any_claims(self):
        gaps = ["delivery of the notification."]
        claim = {"fact": "The function returns count.", "proof": ["A21"]}
        for claims in ([], [claim]):
            raw = json.dumps({"claims": claims, "gaps": gaps})
            submission, audit = normalize(self.refs, f"```json\n{raw}\n```")
            prefix = claim["fact"] + " " if claims else ""
            self.assertEqual(
                submission["answer"], prefix + "Missing evidence for " + gaps[0]
            )
            self.assertEqual(
                submission["citations"], [["events.py", 21, 21]] if claims else []
            )
            self.assertEqual(audit["gaps"], gaps)

    def test_invalid_or_hidden_evidence_fails_closed(self):
        for proof in ([], "A17", ["A17-A21"], ["A17-B5"], [["A17", "if enabled"]]):
            with self.subTest(proof=proof), self.assertRaises(ValueError):
                claim = {"fact": "It registers clean.", "proof": proof}
                normalize(self.refs, json.dumps({"claims": [claim], "gaps": []}))

        for raw in (
            '{"claims":[],"gaps":[]}',
            '{"claims":[{"fact":"X","proof":["A17"],"why":"Y"}],"gaps":[]}',
            '{"claims":[{"fact":"X","fact":"Y","proof":["A17"]}],"gaps":[]}',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                normalize(self.refs, raw)
