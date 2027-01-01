"""Synthetic schedules and receipts only. No model, worker or private inputs."""

from copy import deepcopy
from itertools import permutations
import unittest

from benchmarks.audit import matched, trial_receipts
from benchmarks.audit.test_trial_receipts import panel
from benchmarks.qualification import ARMS


BASE = 2**60 + 7  # Preserve nanosecond differences above float precision.
MS = 1_000_000


def waves():
    profile, plan, events, grades = panel()
    lookup = {(e["id"], e["arm"]): e for e in events}
    ordered, schedule = [], []
    for index, order in enumerate(list(permutations(ARMS)) * 10):
        for arm in order:
            wave, slot = divmod(len(ordered), 6)
            base = BASE + wave * 1100 * MS
            event = lookup[f"q{index}", arm]
            duration = event["ended_ns"] - event["started_ns"]
            event.update(started_ns=base + slot, ended_ns=base + slot + duration)
            for n, call in enumerate(event["requests"]):
                start = base + (1 + slot + n * 6) * 20 * MS
                call.update(start_ns=start, end_ns=start + 20 * MS)
            ordered.append(event)
            schedule.append([event["id"], arm])
    return profile, plan, ordered, grades, schedule


class MatchedTest(unittest.TestCase):
    def test_unshifted_receipts_in_any_order_and_separate_wall_cost(self):
        docs = waves()
        docs[2].reverse()
        original = deepcopy(docs)
        with self.assertRaisesRegex(ValueError, "Overlapping attempts"):
            trial_receipts.validate(*docs[:4])
        report = matched.validate(*docs)
        self.assertEqual(docs, original)
        self.assertEqual(report["methodology"], "matched_concurrent")
        self.assertFalse(report["serial_qualification_eligible"])
        self.assertFalse(report["verified_blind_study"])
        self.assertTrue(report["reported_thresholds_met"])
        self.assertEqual((report["waves"], report["wave_size"]), (30, 6))
        self.assertEqual(report["wall_ns"], (29 * 1100 + 1000) * MS + 5)
        self.assertEqual(report["summed_attempt_ns"], 165_000 * MS)
        self.assertEqual(report["arms"]["managed"]["ms_per_supported"], 750)
        self.assertEqual(
            report["evidence_points"]["managed"]["q0"],
            dict(first_relevant_ms=200 - 2 / MS, sufficient_ms=320 - 2 / MS),
        )
        costs = report["costs"]
        self.assertEqual(costs["total"]["failed_requests"], 180)
        self.assertEqual(costs["total"]["phases_ns"]["inside_requests"], 14_400 * MS)
        for field, duration in costs["total"]["phases_ns"].items():
            self.assertEqual(
                sum(arm["phases_ns"][field] for arm in costs["arms"].values()), duration
            )

    def test_schedule_and_trial_membership(self):
        for damage in (
            lambda e, s: s.pop(),
            lambda e, s: s.reverse(),
            lambda e, s: s.append(s[0]),
            lambda e, s: e.pop(),
            lambda e, s: e.append(e[0]),
            lambda e, s: e[1].update(started_ns=BASE),
            lambda e, s: e[1].update(started_ns=BASE + 6),
        ):
            docs = waves()
            damage(docs[2], docs[4])
            with self.subTest(damage=damage), self.assertRaises(ValueError):
                matched.validate(*docs)

    def test_matching_dispatch_alone_cannot_establish_balance_or_triples(self):
        for other, error in ((1, "Unbalanced"), (3, "Unmatched")):
            docs = waves()
            events, schedule = docs[2], docs[4]
            # Exchange the two dispatch slots in both evidence and schedule.
            events[0]["started_ns"], events[other]["started_ns"] = BASE + other, BASE
            schedule[0], schedule[other] = schedule[other], schedule[0]
            with self.assertRaisesRegex(ValueError, error):
                matched.validate(*docs)

    def test_wave_and_read_boundaries(self):
        for damage, error in (
            (
                lambda e: e[0].update(ended_ns=e[6]["started_ns"] + 1),
                "Overlapping waves",
            ),
            (lambda e: e[0]["requests"][0].update(start_ns=BASE + 4), "Read before"),
            (
                lambda e: e[1]["requests"][0].update(start_ns=BASE + 40 * MS - 1),
                "Overlapping reads",
            ),
            (lambda e: e[0].update(started_ns=True), "attempt clock"),
            (lambda e: e[0]["requests"][0].update(start_ns=True), "serial clock"),
        ):
            docs = waves()
            damage(docs[2])
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                matched.validate(*docs)
        docs = waves()
        docs[2][0]["ended_ns"] = docs[2][6]["started_ns"]
        matched.validate(*docs)

    def test_no_read_timeout_still_requires_full_dispatch_and_costs_time(self):
        docs = waves()
        event = docs[2][0]
        event.update(requests=[], ended_ns=BASE + 5)
        docs[3]["reviews"][0].update(
            status="timeout",
            direct=0,
            cited=0,
            first_relevant_call=None,
            calls_to_evidence=None,
        )
        with self.assertRaisesRegex(ValueError, "Submission before"):
            matched.validate(*docs)
        event["ended_ns"] += 1
        report = matched.validate(*docs)
        self.assertEqual(report["costs"]["arms"]["git"]["phases_ns"]["no_request"], 6)
        self.assertEqual(report["arms"]["git"]["supported"], 59)

    def test_deadline_budget_grades_and_identity_still_enforced(self):
        docs = waves()
        docs[1]["limits"]["seconds"] = 1
        for e in docs[2]:
            e["limits"] = docs[1]["limits"]
        matched.validate(*docs)
        docs[2][0]["ended_ns"] += 1
        with self.assertRaisesRegex(ValueError, "timeout"):
            matched.validate(*docs)
        for damage, error in (
            (lambda e, r: e.update(build="other"), "differs from plan"),
            (lambda e, r: e["requests"][0].update(returned_bytes=16384), "byte budget"),
            (lambda e, r: r.update(first_relevant_call=1), "failed or empty"),
            (lambda e, r: r.update(answer_sha256="0" * 64), "mismatched review"),
        ):
            docs = waves()
            damage(docs[2][0], docs[3]["reviews"][0])
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                matched.validate(*docs)

    def test_thresholds_use_summed_attempts_including_failures(self):
        docs = waves()
        for event in docs[2]:
            if event["arm"] == "managed":
                event["ended_ns"] = event["started_ns"] + 850 * MS
        self.assertTrue(matched.validate(*docs)["reported_thresholds_met"])
        docs[2][2]["ended_ns"] += 1
        docs[2][2]["requests"][0]["returned_bytes"] += 1
        docs[3]["controls"]["wrong_revision"]["failures"] = 1
        report = matched.validate(*docs)
        self.assertFalse(report["gates"]["time_savings"])
        self.assertFalse(report["gates"]["byte_savings"])
        self.assertFalse(report["control_gates"]["wrong_revision"])
        self.assertFalse(report["reported_thresholds_met"])
