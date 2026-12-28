"""Offline tests for evidence attribution and privacy in HALO traces."""

from copy import deepcopy
import json
import unittest

from .traces import direct_by_round, outcome, spans


class TraceTests(unittest.TestCase):
    def setUp(self):
        pin = dict(repo="code", sha="a" * 40, scope="")
        seed = dict(pin, items=[["PRIVATE_PATH", 6, 6, "private_code()"]], read="seed")
        effect = dict(
            pin, items=[["PRIVATE_PATH", 7, 7, "private_return"]], read="after"
        )
        self.attempt = dict(
            pages=[seed, effect],
            actions=[
                dict(action="after", offset=40, reason="private_reason"),
                dict(action="stop"),
            ],
            elapsed=[10, 50],
            times=[10, 3],
            thread="private_id",
            answer=json.dumps(
                dict(answer="private_answer", citations=[[1, 7, 7], None])
            ),
        )
        self.row = dict(
            k="private_name",
            c=8192,
            v=18,
            repo="code",
            kind="chain",
            usage={},
            full=True,
            wrong=False,
            pins=1,
            hits=[["PRIVATE_PATH", 6]],
            direct=1,
            accepted=[True, False],
            n=2,
            bytes=455,
            submit_ms=60,
        )
        self.key = dict(
            answer="private_key",
            pins=[["PRIVATE_PATH", 6, "private_code()"]],
            support=[["PRIVATE_PATH", 6, 7]],
        )

    def render(self):
        return list(spans(18, self.attempt, self.row, "a" * 40, self.key))

    def test_metadata_only_and_citations_beyond_pins(self):
        result = self.render()
        self.assertNotIn("private", json.dumps(result).lower())
        root, first, last = result
        self.assertEqual(first["parent_span_id"], root["span_id"])
        self.assertEqual(last["attributes"]["direct"], 1)
        self.assertTrue(last["attributes"]["already_covered"])
        self.assertFalse(last["attributes"]["new_pins"])
        self.assertEqual(root["attributes"]["outcome"], "supported")
        self.assertEqual(self.render(), result)

    def test_citation_must_belong_to_named_read(self):
        self.attempt["answer"] = '{"citations":[[0,7,7],null]}'
        with self.assertRaisesRegex(ValueError, "outside"):
            self.render()

    def test_legacy_ambiguous_range_is_not_a_followup_credit(self):
        item = ["p", 1, 1, "x"]
        a = dict(answer='{"citations":[["p",1,1]]}')
        got = direct_by_round(a, dict(direct=1, accepted=[True]), [[item], [item]])
        self.assertEqual(got, {-1: 1})

    def test_reject_unexpected_action_instead_of_exporting_it(self):
        self.attempt["actions"][0]["action"] = "private_text"
        self.attempt["pages"][1]["read"] = "private_text"
        with self.assertRaisesRegex(ValueError, "Unknown action"):
            self.render()

    def test_alarm_cannot_disappear_into_coverage(self):
        row = deepcopy(self.row)
        row.update(wrong=True, full=False, retrieved=True)
        self.assertEqual(outcome(row), "false_claim")
        row.update(wrong=False)
        self.assertEqual(outcome(row), "incomplete_with_pins")
        row.update(retrieved=False)
        self.assertEqual(outcome(row), "incomplete_missing_pins")
