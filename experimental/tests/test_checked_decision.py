import json
from unittest import TestCase

from experimental.decision_context import prepare


class CheckedDecisionTests(TestCase):
    def setUp(self):
        self.view = prepare(
            "Can a replacement become active?",
            [
                [
                    "swap.py",
                    10,
                    16,
                    "    if busy:\n        raise Busy()\n    if stale:\n        return False\n    publish()\n\n    return True",
                ],
                ["swap.py", 21, 21, "def other(): return False"],
                ["notes.md", 1, 1, "The new value requires approval."],
            ],
            repo="r",
            sha="a" * 40,
            root="/unused",
        ).checked_decision()

    def submit(self, row):
        return self.view.submit(
            json.dumps(
                dict(
                    needs=["eligibility", "effect"],
                    answers=[[[], ["A10-A11"], "A busy worker stops the swap."], row],
                )
            )
        )

    def test_prior_exit_can_challenge_even_without_model_warning(self):
        result, audit = self.submit(
            [[], ["A14"], "The replacement always becomes active."]
        )
        self.assertIn("A12", audit["checks"][1]["issue"])
        self.assertEqual(audit["gaps"], ["effect"])
        self.assertNotIn("always", result["answer"])

    def test_clipped_tail_does_not_hide_prior_guard(self):
        view = prepare(
            "Does the second check always run?",
            [
                [
                    "lib.py",
                    8,
                    13,
                    "def run():\n    if locked:\n        raise Busy()\n    if bad:\n        raise Invalid()\n    body = (",
                ],
            ],
            repo="r",
            sha="1" * 40,
            root="/unused",
        ).checked_decision()
        result, audit = view.submit(
            json.dumps(
                dict(
                    needs=["check"],
                    answers=[[[], ["A11-A12"], "Invalid input always raises Invalid."]],
                )
            )
        )
        self.assertIn("A9", audit["checks"][0]["issue"])
        self.assertEqual(result["citations"], [])

    def test_counterexample_is_private_unless_proving_the_condition(self):
        result, audit = self.submit(
            [["A12-A13"], ["A14"], "On reaching publication it calls publish."]
        )
        self.assertEqual(
            result["citations"], [["swap.py", 10, 11], ["swap.py", 14, 14]]
        )
        self.assertEqual(audit["checks"][1]["limits"], ["A12-A13"])
        _, audit = self.submit(
            [["A12-A13"], ["A12-A14"], "Stale requests return before publication."]
        )
        self.assertFalse(audit["gaps"])

    def test_bad_claim_cannot_delete_sibling_or_keep_orphan_proof(self):
        for row in [
            [
                ["B1"],
                ["A10-A11", "A14"],
                "Publication succeeds regardless of approval.",
            ],
            [
                [],
                ["A10-A11", "A14"],
                "A busy worker stops. Clearing the flag guarantees success.",
            ],
        ]:
            result, audit = self.submit(row)
            self.assertEqual(result["citations"], [["swap.py", 10, 11]])
            self.assertEqual(
                audit["requirements"], [("eligibility", 0), ("effect", None)]
            )
            self.assertIn("Missing evidence for effect", result["answer"])

    def test_no_cross_scope_inference_or_split_on_code(self):
        for claim in [
            "No. The helper always returns false.",
            "It returns `v1. User` as data.",
        ]:
            result, audit = self.submit([[], ["A21"], claim])
            self.assertFalse(audit["gaps"])
            self.assertIn(claim, result["answer"])

    def test_counterexamples_do_not_grant_visibility_or_substitute_for_proof(self):
        for row in [
            [["A15"], ["A14"], "X."],
            [["A15-A17"], ["A14"], "X."],
            [["A10"], [], "X."],
            [[], ["A22"], "X. Unproven."],
            ["A12", ["A14"], "X."],
        ]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.submit(row)
        _, audit = self.submit(None)
        self.assertEqual(audit["gaps"], ["effect"])

    def test_code_leading_extra_sentence_is_still_a_second_claim(self):
        result, audit = self.submit([[], ["A14"], "It publishes. `retry()` succeeds."])
        self.assertEqual(audit["gaps"], ["effect"])
        self.assertNotIn("retry", result["answer"])

    def test_qualified_and_absolute_claims_are_distinct(self):
        for text in [
            "It does not always publish.",
            "Publication isn’t guaranteed.",
            "Success is not necessarily guaranteed.",
            "It cannot guarantee publication.",
        ]:
            with self.subTest(text=text):
                _, audit = self.submit([["A12"], ["A12-A13"], text])
                self.assertFalse(audit["gaps"])
        for text in [
            "Publication is guaranteed.",
            "It does not always exit but always publishes.",
        ]:
            with self.subTest(text=text):
                _, audit = self.submit([["A12"], ["A14"], text])
                self.assertEqual(audit["gaps"], ["effect"])

    def test_incomplete_prefix_cannot_prove_absolute_behavior(self):
        view = prepare(
            "When is the output written?",
            [
                [
                    "lib.py",
                    7,
                    10,
                    "    unfinished_arg)\nif busy:\n    return False\npublish()",
                ],
            ],
            repo="r",
            sha="1" * 40,
            root="/unused",
        ).checked_decision()
        _, audit = view.submit(
            json.dumps(
                dict(
                    needs=["write"],
                    answers=[[[], ["A10"], "The writer always publishes."]],
                )
            )
        )
        self.assertIn("unresolved control flow", audit["checks"][0]["issue"])
        self.assertEqual(audit["gaps"], ["write"])

    def test_gap_review_preserves_other_facts_and_checks_the_new_evidence(self):
        draft = json.dumps(
            dict(
                needs=["eligibility", "publication", "receipt"],
                answers=[
                    [[], ["A10-A11"], "Busy workers block the swap."],
                    [["A12"], ["A14"], "Publication always succeeds."],
                    None,
                ],
            )
        )
        review = self.view.unresolved(draft)
        self.assertNotIn("Publication always succeeds.", review.prompt)
        self.assertNotIn("Busy workers block the swap.", review.prompt)
        self.assertIn('Already answered topics ["eligibility"]', review.prompt)
        self.assertNotIn('A10-A11', review.prompt)
        self.assertEqual(review.payload, self.view.payload)
        with self.assertRaises(ValueError):
            review.submit("[null]")
        with self.assertRaises(ValueError):
            review.submit('[[[],["A20"],"Bad proof."],null]')
        result, audit = review.submit(
            json.dumps(
                [[["A12"], ["A12-A14"], "Stale inputs stop before publication."], None]
            )
        )
        self.assertTrue(result["answer"].startswith("Busy workers block the swap."))
        self.assertEqual(
            result["citations"], [["swap.py", 10, 11], ["swap.py", 12, 14]]
        )
        self.assertEqual(audit["gaps"], ["receipt"])
        self.assertEqual(audit["rechecked"], [1, 2])
        _, audit = review.submit(
            json.dumps([[["A12"], ["A14"], "It always succeeds."], None])
        )
        self.assertEqual(audit["gaps"], ["publication", "receipt"])

    def test_follow_up_cannot_erase_a_counterexample(self):
        # There is no earlier exit within the cited function. The separate
        # contract is the only warning available to the checker.
        claim = "The operation always returns false."
        draft = json.dumps(dict(needs=["outcome"], answers=[[["B1"], ["A21"], claim]]))
        review = self.view.unresolved(draft)
        result, audit = review.submit(json.dumps([[[], ["A21"], claim]]))
        self.assertEqual(audit["gaps"], ["outcome"])
        self.assertEqual(audit["checks"][0]["limits"], ["B1"])
        self.assertEqual(result["citations"], [])
        result, audit = review.submit(
            json.dumps([[["B1", "A10"], ["A21"], "The other function returns false."]])
        )
        self.assertEqual(audit["checks"][0]["limits"], ["B1", "A10"])
        self.assertEqual(result["citations"], [["swap.py", 21, 21]])
        with self.assertRaises(ValueError):
            review.submit(json.dumps([["B1", ["A21"], claim]]))

    def test_complete_decision_has_no_gap_review(self):
        draft = json.dumps(
            dict(
                needs=["eligibility"],
                answers=[[[], ["A10-A11"], "Busy workers block the swap."]],
            )
        )
        self.assertIsNone(self.view.unresolved(draft))

    def test_missing_downstream_result_does_not_orphan_the_binding(self):
        view = prepare(
            "What does fresh mode skip, what labels are checked, and does every "
            "nonempty label succeed later?",
            [
                [
                    "run.py",
                    1,
                    5,
                    "from storage import restore\ndef run(label, fresh):\n    if fresh:\n        return None\n    return restore(label)",
                ],
                [
                    "storage.py",
                    1,
                    4,
                    "def restore(label):\n    if not label:\n        raise ValueError()\n    return load(label)",
                ],
            ],
            repo="demo",
            sha="1" * 40,
            root="/unused",
        ).checked_decision()
        needs = ["fresh mode", "label check", "downstream acceptance"]
        facts = [
            [[], ["A1", "A3-A5"], "Fresh mode returns before calling storage.restore."],
            [[], ["A1", "A5", "B1-B3"], "The selected restore rejects an empty label."],
        ]
        for missing in [None, [["B2-B3"], ["B4"], "Other labels always load."]]:
            raw = json.dumps(dict(needs=needs, answers=[*facts, missing]))
            decision, audit = view.submit(raw)
            self.assertEqual(audit["gaps"], [needs[2]])
            self.assertNotIn("always load", decision["answer"])
            self.assertEqual(
                decision["citations"],
                [
                    ["run.py", 1, 1],
                    ["run.py", 3, 5],
                    ["storage.py", 1, 3],
                ],
            )
            self.assertEqual(audit["subranges"], [[1, 1, 5, 5]])
            review = view.unresolved(raw)
            self.assertNotIn("Other labels always load", review.prompt)
            self.assertNotIn(facts[0][-1], review.prompt)
            self.assertEqual(review.submit("[null]")[0], decision)
            with self.assertRaises(ValueError):
                review.submit('[[[],["B5"],"All labels load."]]')
            if missing:
                self.assertIn('"limits":["B2-B3"],"proof":["B4"]', review.prompt)
                self.assertNotIn('"proof":["A1"', review.prompt)

    def test_first_pass_and_gap_review_require_the_same_claim_shape(self):
        raw = json.dumps(
            dict(
                needs=["publication"],
                answers=[[[], ["A14"], "The worker publishes. Cleanup follows."]],
            )
        )
        review = self.view.unresolved(raw)
        self.assertIsNotNone(review)
        sample = review.prompt.split("Single-result example\n", 1)[1].splitlines()[0]
        [row] = json.loads(sample)
        self.assertEqual(len(row), 3)
        with self.assertRaises(ValueError):
            review.submit(json.dumps(row))
        for view in (self.view, review):
            self.assertIn("exactly one concise sentence", view.prompt)
        result, audit = review.submit(
            json.dumps([[[], ["A14"], "If reached, the worker publishes."]])
        )
        self.assertEqual(audit["gaps"], [])
        self.assertEqual(result["citations"], [["swap.py", 14, 14]])

    def test_named_results_pair_each_claim_with_its_own_proof(self):
        rows = {
            "busy": [[], ["A10-A11"], "A busy worker stops the swap."],
            "stale": [[], ["A12-A13"], "Stale input stops the swap."],
            "effect": None,
        }
        raw = json.dumps({"outcomes": rows})
        original, audit = self.view.submit(raw)
        self.assertEqual(audit["gaps"], ["effect"])
        self.assertEqual(
            (original, audit),
            self.view.submit(
                json.dumps(dict(needs=list(rows), answers=list(rows.values())))
            ),
        )
        review = self.view.unresolved(raw)
        result, audit = review.submit('[[[],["A14"],"If reached, it publishes."]]')
        self.assertEqual(result["citations"][:2], original["citations"])
        self.assertEqual(audit["rechecked"], [2])
        self.assertEqual(audit["gaps"], [])
        self.assertIsNotNone(
            self.view.context.filter(
                raw, follow_up='[[[],["A14","B1"],"Publication requires approval."]]'
            )
        )

    def test_named_results_cannot_overwrite_or_misassign_a_claim(self):
        for raw in (
            '{"outcomes":{"a":null,"a":null}}',
            '{"outcomes":{"a":null," A ":null}}',
            '{"outcomes":{}}',
            '{"outcomes":[]}',
            '{"outcomes":{"result":[[],["X1"],"Not visible."]}}',
            '{"outcomes":{"result":null},"answers":[]}',
            '{"needs":["a","b"],"answers":[null,null,null]}',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.view.submit(raw)

    def test_reordered_gap_answers_keep_their_own_condition_and_limits(self):
        raw = json.dumps(
            {"outcomes": {
                "guard": None,
                "stale": [[], ["A12-A13"], "Stale input stops the swap."],
                "effect": [["A12"], ["A14"], "Publication always succeeds."],
            }}
        )
        review = self.view.unresolved(raw)
        replies = {
            "effect": [[], ["A14"], "If reached, the worker publishes."],
            "guard": [[], ["A10-A11"], "A busy worker stops the swap."],
        }
        decision, audit = review.submit(json.dumps({"outcomes": replies}))
        self.assertEqual(audit["rechecked"], [0, 2])
        self.assertTrue(decision["answer"].startswith("A busy worker"))
        self.assertEqual([row["limits"] for row in audit["checks"]], [[], [], ["A12"]])
        for reply in (
            json.dumps(list(replies.values())),
            '{"outcomes":{"effect":null}}',
            '{"outcomes":{"effect":null,"guard":null,"stale":null}}',
            '{"outcomes":{"effect":null,"guard":null,"guard":null}}',
            '{"outcomes":{"effect":null,"other":null}}',
        ):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                review.submit(reply)

    def test_unwrapped_names_require_complete_checked_rows_without_metadata(self):
        rows = {
            "busy": [[], ["A10-A11"], "A busy worker stops the swap."],
            "effect": [["A12"], ["A14"], "Publication always succeeds."],
        }
        wrapped = json.dumps({"outcomes": rows})
        bare = json.dumps(rows)
        self.assertEqual(self.view.submit(wrapped), self.view.submit(bare))
        self.assertEqual(
            self.view.unresolved(wrapped).prompt, self.view.unresolved(bare).prompt
        )
        for bad in (
            {"effect": None},
            {**rows, "extra": True},
            {**rows, "answers": rows["effect"]},
            {**rows, "context": rows["effect"]},
            {**rows, "effect": [[], ["A200"], "Hidden."]},
            {**rows, "effect": [[], [], "No proof."]},
            {**rows, "effect": [[], ["A20"]]},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.view.submit(json.dumps(bad))
