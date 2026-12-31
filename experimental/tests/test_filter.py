import json
from unittest import TestCase

from experimental.decision_context import prepare


class FilterTests(TestCase):
    def setUp(self):
        self.context = prepare(
            "When can a worker run?",
            [
                [
                    "x.py",
                    1,
                    7,
                    "# heading\nready = True\nif ready:\n    run()\nlog()\nother()\nsecret()",
                ]
            ],
            repo="r",
            sha="a" * 40,
            root=".",
        )
        self.answers = [
            [["A2"], ["A1", "A2", "A3-A4"], "Ready workers run."],
            [[], ["A4", "A5"], "The worker runs before logging."],
            [[], ["A6"], "Another function is called."],
        ]
        self.raw = json.dumps(
            dict(needs=["ready", "logging", "other"], answers=self.answers)
        )
        self.view = self.context.filter(self.raw)
        self.packet = json.loads(self.view.packet)

    def vote(self, pairs):
        return json.dumps(dict(packet=self.packet["packet"], drop=pairs))

    def test_exact_projection_preserves_shared_subranges_and_limits(self):
        self.assertEqual(self.packet["removable"], [1, 2, 4])
        self.assertNotIn("secret()", self.view.prompt)
        original, audit = self.context.checked_decision().submit(self.raw)
        answer, after = self.view.submit(self.vote([[1, 2]]))
        self.assertEqual(answer["answer"], original["answer"])
        self.assertEqual(answer["citations"], original["citations"][1:])
        self.assertEqual(after["filter"]["original"], original["citations"])
        self.assertEqual(after["filter"]["retained"], [1, 2, 3, 4])
        self.assertEqual(after["links"][1][1][0], [1, "A4"])
        self.assertEqual(after["subranges"], [[1, 0, 4, 4]])
        self.assertEqual(after["checks"], audit["checks"])
        self.assertEqual(self.view.submit(self.vote([]))[0], original)

    def test_rejects_untrusted_and_unsupported_edits(self):
        for pairs in (
            [[True, 2]],
            [[1, False]],
            [[1, 1]],
            [[1, 2], [2, 3]],
            [[1, 2], [1, 3]],
            [[3, 1]],
            [[1, 4]],
            [[5, 4]],
            [[9, 2]],
            [[1, 99]],
            [[1]],
            ["12"],
            None,
        ):
            with self.subTest(pairs=pairs), self.assertRaises(ValueError):
                self.view.submit(self.vote(pairs))
        for invalid in ('{"packet":"other","drop":[]}', '{"drop":[],"drop":[]}', "[]"):
            with self.assertRaises(ValueError):
                self.view.submit(invalid)

    def test_no_extra_request_if_unresolved_or_every_citation_required(self):
        self.assertIsNone(
            self.context.filter(
                json.dumps(dict(needs=["a"], answers=[self.answers[2]]))
            )
        )
        raw = json.dumps(dict(needs=["a", "b"], answers=[self.answers[0], None]))
        self.assertIsNone(self.context.filter(raw))
        self.assertIsNone(self.context.filter(raw, follow_up="[null]"))
        fixed = self.context.filter(raw, follow_up=json.dumps([self.answers[2]]))
        self.assertIsNotNone(fixed)
        with self.assertRaises(ValueError):
            fixed.submit(self.vote([[1, 2]]))
        with self.assertRaises(ValueError):
            self.context.filter(self.raw, follow_up="[]")

    def test_no_filter_can_launder_invalid_proof(self):
        self.answers[0][1].append("A8")
        with self.assertRaises(ValueError):
            self.context.filter(json.dumps(dict(needs=["a"], answers=self.answers[:1])))

    def test_call_does_not_replace_a_binding(self):
        for binding in [
            "from steps import Step",
            "import steps as runtime",
            "    from .steps import (",
            "def fn(): import steps",
        ]:
            with self.subTest(binding=binding):
                context = prepare(
                    "Which step runs?",
                    [["entry.py", 1, 3, binding + "\nstart()\n# extra"]],
                    repo="r",
                    sha="e" * 40,
                    root=".",
                )
                raw = json.dumps(
                    dict(
                        needs=["step"],
                        answers=[
                            [[], ["A1", "A2", "A3"], "It starts the selected step."]
                        ],
                    )
                )
                review = context.filter(raw)
                packet = json.loads(review.packet)
                result, audit = review.submit(
                    json.dumps(dict(packet=packet["packet"], drop=[[1, 2], [3, 2]]))
                )
                # A rejected proposal cannot partially shorten the proof.
                self.assertEqual(result, context.checked_decision().submit(raw)[0])
                self.assertEqual(audit["filter"]["protected_bindings"], [1])
                self.assertEqual(audit["filter"]["retained"], [0, 1, 2])
                self.assertEqual(audit["filter"]["drop"], [])


class InlineFilterTests(TestCase):
    def setUp(self):
        self.ctx = prepare(
            "When does the worker start?",
            [
                [
                    "app.py",
                    4,
                    9,
                    "from workers import run\nlog()\nif busy:\n    return\nrun()\n",
                ]
            ],
            repo="demo",
            root=".",
            sha="c" * 40,
        )
        self.view = self.ctx.inline_filter()
        self.body = dict(
            needs=["binding", "start"],
            context=["A5"],
            answers=[
                [[], ["A4"], "The caller imports run from workers."],
                [["A6-A7"], ["A6-A8"], "It runs after the busy check passes."],
            ],
        )

    def test_single_pass_keeps_evidence_and_limits_private_until_needed(self):
        result, audit = self.view.submit(json.dumps(self.body))
        self.assertEqual(self.view.payload, self.ctx.payload)
        self.assertEqual(result["citations"], [["app.py", 4, 4], ["app.py", 6, 8]])
        self.assertEqual(audit["context"], ["A5"])
        self.assertEqual(audit["checks"][1]["limits"], ["A6-A7"])
        self.assertIsNone(self.view.unresolved(json.dumps(self.body)))
        self.body["context"] = ["A4-A5"]
        self.assertEqual(self.view.submit(json.dumps(self.body))[0], result)

    def test_private_references_cannot_bypass_opened_evidence(self):
        for invalid in ("A4", ["A9"], ["B5"], ["A2-A5"]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.view.submit(json.dumps(dict(self.body, context=invalid)))
        self.body["answers"][0][1] = []
        with self.assertRaises(ValueError):
            self.view.submit(json.dumps(self.body))

    def test_gap_recheck_cannot_erase_prior_counterexample(self):
        self.body["answers"][1][2] = "The worker always runs."
        review = self.view.unresolved(json.dumps(self.body))
        result, audit = review.submit('[[[], ["A8"], "The worker always runs."]]')
        self.assertEqual(audit["gaps"], ["start"])
        self.assertEqual(audit["context"], ["A5"])
        self.assertEqual(result["citations"], [["app.py", 4, 4]])
