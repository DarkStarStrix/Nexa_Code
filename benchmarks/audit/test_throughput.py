"""Synthetic concurrent clocks. No private study, worker pool or model."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from benchmarks.audit import trial_receipts
from benchmarks.audit.test_trial_receipts import panel
from benchmarks.audit.throughput import validate_throughput


BASE = 2**60 + 7  # Single nanoseconds would be lost through a float timestamp.
ANSWER = 1_000_000_002
REVIEW = 20_000_001
GAP = 37


def concurrent():
    profile, plan, events, grades = panel()
    answers, reviews = {}, {}
    for i, event in enumerate(events):
        start = BASE + i // 4 * ANSWER
        answers[event["id"], event["arm"]] = dict(
            lane=i % 4, started_ns=start, ended_ns=start + ANSWER
        )
        shift = start + 1 - event["started_ns"]
        event["started_ns"] += shift
        event["ended_ns"] += shift
        for call in event["requests"]:
            call["start_ns"] += shift
            call["end_ns"] += shift
    for i, q in enumerate(plan["questions"]):
        start = BASE + 45 * ANSWER + GAP + i // 4 * REVIEW
        reviews[q["id"]] = dict(lane=i % 4, started_ns=start, ended_ns=start + REVIEW)
    return profile, plan, events, grades, answers, reviews


class ThroughputTest(unittest.TestCase):
    def test_preserve_serial_checks_costs_and_every_relative_clock(self):
        docs = concurrent()
        original = deepcopy(docs)
        expected = trial_receipts.validate(*panel())
        with self.assertRaisesRegex(ValueError, "Overlapping attempts"):
            trial_receipts.validate(*docs[:4])
        with patch.object(
            trial_receipts, "validate", wraps=trial_receipts.validate
        ) as validate:
            r = validate_throughput(*docs)
        translated = validate.call_args.args[2]
        for before, after in zip(docs[2], translated, strict=True):
            shift = after["started_ns"] - before["started_ns"]
            self.assertEqual(after["ended_ns"] - before["ended_ns"], shift)
            for old, new in zip(before["requests"], after["requests"], strict=True):
                self.assertEqual(new["start_ns"] - old["start_ns"], shift)
                self.assertEqual(new["end_ns"] - old["end_ns"], shift)
        self.assertEqual(docs, original)
        self.assertEqual({key: r[key] for key in expected}, expected)
        self.assertEqual(r["wall_ns"], 45 * ANSWER + GAP + 15 * REVIEW)
        self.assertEqual(r["summed_task_ns"], 180 * ANSWER + 60 * REVIEW)
        self.assertEqual(r["answers"]["tasks"], 180)
        self.assertEqual(r["reviews"]["tasks"], 60)
        self.assertTrue(r["diagnostic_only"])
        self.assertFalse(r["qualification_eligible"])
        self.assertFalse(r["verified_blind_study"])

    def test_incomplete_or_wrong_membership(self):
        for change in (
            lambda e, a, r: e.pop(),
            lambda e, a, r: e.append(e[0]),
            lambda e, a, r: a.pop(("q0", "git")),
            lambda e, a, r: r.pop("q0"),
            lambda e, a, r: a.update({("q0", "other"): a.pop(("q0", "git"))}),
            lambda e, a, r: r.update(other=r["q0"]),
        ):
            docs = concurrent()
            change(docs[2], *docs[4:])
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_throughput(*docs)

    def test_bad_worker_or_clock_prevents_translation(self):
        docs = concurrent()
        for count in (True, 0, -1, 4.0, 3, 5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                validate_throughput(*docs, workers=count)
        for change in (
            lambda e, a, r: a.update(lane=True),
            lambda e, a, r: r.update(lane=-1),
            lambda e, a, r: r.update(lane=4),
            lambda e, a, r: a.update(started_ns=0),
            lambda e, a, r: r.update(ended_ns=r["started_ns"]),
            lambda e, a, r: r.update(started_ns=float(r["started_ns"])),
            lambda e, a, r: a.update(ended_ns=a["ended_ns"] + 1),
            lambda e, a, r: r.update(ended_ns=r["ended_ns"] + 1),
            lambda e, a, r: r.update(started_ns=r["started_ns"] - GAP - 1),
            lambda e, a, r: a.update(started_ns=e["started_ns"] + 1),
            lambda e, a, r: a.update(ended_ns=e["ended_ns"] - 1),
            lambda e, a, r: e["requests"][0].update(start_ns=True),
            lambda e, a, r: e["requests"][1].update(
                start_ns=e["requests"][0]["end_ns"] - 1
            ),
            lambda e, a, r: e["requests"][-1].update(end_ns=e["ended_ns"] + 1),
        ):
            docs = concurrent()
            change(docs[2][0], docs[4]["q0", "git"], docs[5]["q0"])
            with (
                self.subTest(change=change),
                patch("benchmarks.audit.throughput._serial_copy") as copy,
            ):
                with self.assertRaises(ValueError):
                    validate_throughput(*docs)
                copy.assert_not_called()

    def test_stale_identity_invalid_grade_and_control_failure(self):
        docs = concurrent()
        grades = docs[3]
        grades["controls"]["wrong_revision"]["failures"] = 1
        result = validate_throughput(*docs)
        self.assertFalse(result["reported_thresholds_met"])
        self.assertFalse(result["control_gates"]["wrong_revision"])
        grades["reviews"][0]["first_relevant_call"] = 1
        with self.assertRaisesRegex(ValueError, "failed or empty"):
            validate_throughput(*docs)
        docs[2][0]["build"] = "other"
        with self.assertRaisesRegex(ValueError, "differs from plan"):
            validate_throughput(*docs)
