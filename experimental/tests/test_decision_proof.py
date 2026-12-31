import json
import unittest

from experimental.decision_context import prepare


class DecisionProofTest(unittest.TestCase):
    def setUp(self):
        ctx = prepare(
            "What happens when the write fails?",
            [
                ["pkg/run.py", 1, 3, "from .store import put\n\nif put():"],
                ["pkg/run.py", 5, 5, "    publish()"],
                ["pkg/store.py", 20, 21, "def put():\n    return False"],
            ],
            repo="r",
            sha="1" * 40,
            root="/unused",
        )
        self.view = ctx.decision_proof()
        self.answer = dict(
            needs=["write result", "publication", "durability"],
            proof=[["A1", "A3", "B20-B21"], ["A3", "A5", "B21"], None],
            answers=[
                "The write returns false.",
                "The guarded publication is skipped.",
                None,
            ],
        )

    def test_preserves_every_link_and_a_gap(self):
        result, audit = self.view.submit(json.dumps(self.answer))
        self.assertEqual(
            audit["requirements"],
            [("write result", 0), ("publication", 1), ("durability", None)],
        )
        self.assertEqual(
            result["citations"],
            [
                ["pkg/run.py", 1, 1],
                ["pkg/run.py", 3, 3],
                ["pkg/store.py", 20, 21],
                ["pkg/run.py", 5, 5],
            ],
        )
        self.assertIn("Missing evidence for durability", result["answer"])
        self.assertEqual(audit["links"][1][1][-1], (2, "B21"))
        self.assertEqual(len(audit["subranges"]), 1)

    def test_refuses_dropped_facts_and_detached_proof(self):
        for k, v in [
            ("proof", [["A1"]]),
            ("answers", ["ok", None, None]),
            ("needs", ["result", "publication"]),
            ("proof", [["A3"], ["A5"], ["B20"]]),
            ("proof", [["A3-A5"], ["B20"], None]),
            ("proof", [[], ["B20"], None]),
            ("needs", ["test", "Test", "proof"]),
            ("proof", [["A2"], ["A3"], None]),
        ]:
            with self.subTest(k=k, v=v), self.assertRaises(ValueError):
                self.view.submit(json.dumps({**self.answer, k: v}))
        raw = json.dumps(self.answer)
        for wrong in [
            '{"proof":[],' + raw[1:],
            json.dumps(dict(reversed(self.answer.items()))),
        ]:
            with self.assertRaises(ValueError):
                self.view.submit(wrong)
