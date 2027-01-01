"""The same opened line can be cited by two incompatible claims."""

import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from nexa_code.config import CodeConfig
from nexa_code.index import identity
from experimental.navigator.checked_mcp import check, remember


class ManagedDecision(unittest.TestCase):
    def open_packet(self, *required):
        revision = SimpleNamespace(
            config=CodeConfig(), repo="demo", root="/unused", sha="a" * 40
        )
        self.session = SimpleNamespace(
            rev=revision,
            key=identity(revision),
            scope="",
            catalog=Mock(),
            check_time=Mock(),
            required_outcomes=required,
        )
        self.sessions = {"session1": self.session}
        remember(
            self.session,
            "discover",
            {"question": "What does launch return?"},
            {"read": "seed", "items": [["app.py", 2, 2, "    return value"]]},
        )
        plan = check(self.sessions, {"session": "session1"})
        self.pin = dict(session="session1", packet=plan["packet"])
        return plan

    def submit(self, outcomes, **extra):
        args = dict(self.pin, draft=json.dumps({"outcomes": outcomes}), **extra)
        return check(self.sessions, args)

    def test_valid_label_does_not_certify_either_claim(self):
        self.open_packet("return")
        for claim in ("It returns the input.", "It returns the negated input."):
            with self.subTest(claim=claim):
                result = self.submit({"return": [[], ["A2"], claim]})
                self.assertEqual(result["decision"]["citations"], [["app.py", 2, 2]])
                audit = result["audit"]
                self.assertEqual(audit["citation_status"], "valid")
                self.assertEqual(audit["support_status"], "not_assessed")
                self.assertEqual(audit["gaps"], [])
                self.assertNotIn("repair", result)

    def test_omitted_outcome_survives_other_claim_and_can_be_repaired(self):
        plan = self.open_packet("return", "input transformation")
        self.assertEqual(plan["required_outcomes"], ["return", "input transformation"])
        partial = {"return": [[], ["A2"], "It returns the input."]}
        result = self.submit(partial)
        audit = result["audit"]
        self.assertEqual(audit["gaps"], ["input transformation"])
        self.assertIn(
            "Missing evidence for input transformation", result["decision"]["answer"]
        )
        self.assertIn("input transformation", result["repair"])
        (missing,) = audit["missing_facts"]
        self.assertEqual(missing["outcome"], "input transformation")
        self.assertEqual(missing["reason"], "omitted_outcome")
        self.assertTrue(missing["next_step"])
        self.assertIn("omitted_outcome", audit["uncertainty_reasons"])
        repaired = self.submit(
            partial, correction=json.dumps([[[], ["A2"], "The input is unchanged."]])
        )
        self.assertEqual(repaired["audit"]["missing_facts"], [])
        self.assertEqual(repaired["audit"]["support_status"], "not_assessed")

    def test_null_and_omitted_outcomes_require_named_repair(self):
        self.open_packet("return", "failure")
        result = self.submit({"return": None})
        audit = result["audit"]
        self.assertEqual(audit["citation_status"], "none")
        self.assertEqual(audit["gaps"], ["return", "failure"])
        self.assertEqual(
            [m["reason"] for m in audit["missing_facts"]],
            ["missing_evidence", "omitted_outcome"],
        )
        with self.assertRaises(ValueError):
            self.submit({"return": None}, correction='{"outcomes":{"return":null}}')
        repaired = self.submit(
            {"return": None},
            correction='{"outcomes":{"failure":null,"return":[[],["A2"],"It returns the input."]}}',
        )
        self.assertEqual(repaired["audit"]["gaps"], ["failure"])
        self.assertEqual(repaired["audit"]["uncertainty_reasons"], ["missing_evidence"])

    def test_empty_map_cannot_drop_requirements_or_replace_them_with_duplicates(self):
        self.open_packet("return")
        self.assertEqual(self.submit({})["audit"]["gaps"], ["return"])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            check(
                self.sessions,
                dict(self.pin, draft='{"outcomes":{"return":null,"return":null}}'),
            )

    def test_limit_still_rejects_unconditional_claim(self):
        self.open_packet("return")
        result = self.submit({"return": [["A2"], ["A2"], "It always returns zero."]})
        audit = result["audit"]
        self.assertEqual(audit["gaps"], ["return"])
        self.assertIn("unconditional", audit["checks"][0]["issue"])
        self.assertIn("claim_rejected", audit["uncertainty_reasons"])
        self.assertNotIn("always", result["decision"]["answer"])

    def test_unseen_labels_and_stale_packet_fail_closed(self):
        self.open_packet("return")
        with self.assertRaisesRegex(ValueError, "opened source"):
            self.submit({"unrequested": [[], ["A1"], "The function is launch."]})
        remember(
            self.session,
            "inspect",
            {},
            {
                "items": [
                    dict(
                        path="app.py",
                        start_line=1,
                        end_line=1,
                        text="def launch(value):",
                    )
                ]
            },
        )
        with self.assertRaisesRegex(ValueError, "current labels"):
            self.submit({"return": [[], ["A2"], "It returns the input."]})

    def test_no_independent_outcome_plan_is_explicit(self):
        self.open_packet()
        audit = self.submit({"result": [[], ["A2"], "It returns the input."]})["audit"]
        self.assertEqual(audit["required_outcomes"], [])
        self.assertIn("no_required_outcomes", audit["uncertainty_reasons"])
