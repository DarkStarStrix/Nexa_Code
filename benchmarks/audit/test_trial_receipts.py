"""Pure synthetic trial logs. No model, private profile or network."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.audit.trial_receipts import main, validate
from benchmarks.qualification import ARMS, CONTROLS


def panel():
    repos = {
        name: dict(sha=str(i) * 40)
        for i, name in enumerate(("code", "inference", "nexa"), 1)
    }
    limits = dict(budget_bytes=16384, max_calls=4)
    plan = dict(
        builds={a: f"frozen-{a}" for a in ARMS},
        model="test",
        limits=limits,
        questions=[],
    )
    events, reviews = [], []
    for i in range(60):
        repo = list(repos)[i // 20]
        q = dict(
            id=f"q{i}",
            repo=repo,
            sha=repos[repo]["sha"],
            question_sha256=sha256(f"question-{i}".encode()).hexdigest(),
        )
        plan["questions"].append(dict(q, multihop=i % 5 < 3))
        for arm in ARMS:
            start = len(events) * 1_000_000_000
            cost = 750 if arm == "managed" else 1000
            # The same answer across arms is valid.
            answer = sha256(f"answer-{i}".encode()).hexdigest()
            requests = [
                dict(
                    start_ns=start + n * 50_000_000,
                    end_ns=start + n * 50_000_000 + 40_000_000,
                    returned_bytes=size,
                    ok=n != 0,
                    warm=True,
                )
                for n, size in enumerate((100, cost - 250, 100, 50))
            ]
            events.append(
                dict(
                    **q,
                    arm=arm,
                    model=plan["model"],
                    build=plan["builds"][arm],
                    limits=limits.copy(),
                    started_ns=start,
                    ended_ns=start + cost * 1_000_000,
                    answer_sha256=answer,
                    requests=requests,
                )
            )
            reviews.append(
                dict(
                    id=q["id"],
                    arm=arm,
                    answer_sha256=answer,
                    status="supported",
                    direct=1,
                    cited=1,
                    first_relevant_call=2,
                    calls_to_evidence=3,
                )
            )
    controls = {name: dict(trials=1, failures=0) for name in CONTROLS}
    return dict(repos=repos), plan, events, dict(reviews=reviews, controls=controls)


class TrialTest(unittest.TestCase):
    def test_paired_citations_include_errors_and_preserve_the_full_score(self):
        args = panel()
        rows = args[-1]["reviews"]
        rows[0].update(
            status="abstained",
            direct=0,
            cited=0,
            first_relevant_call=None,
            calls_to_evidence=None,
        )
        rows[5].update(status="incomplete", direct=2, cited=5, calls_to_evidence=None)
        rows[6].update(status="wrong", direct=4, cited=6, calls_to_evidence=None)
        rows[8].update(
            status="timeout",
            direct=0,
            cited=0,
            first_relevant_call=None,
            calls_to_evidence=None,
        )
        rows[11].update(direct=1, cited=20)
        result = validate(*args)
        pairs = result["paired_outcomes"]["git"]
        self.assertEqual(pairs["both"]["tasks"], 57)
        self.assertEqual(pairs["both"]["managed"]["direct"], 57)
        self.assertEqual(pairs["managed_only"]["git"]["cited"], 0)
        self.assertEqual(pairs["control_only"]["managed"]["direct"], 2)
        self.assertEqual(pairs["neither"]["git"]["cited"], 6)
        self.assertEqual(pairs["neither"]["managed"]["elapsed_ms"], 750)
        self.assertFalse(result["gates"]["direct_precision"])
        for control, groups in result["paired_outcomes"].items():
            self.assertEqual(sum(g["tasks"] for g in groups.values()), 60)
            for arm in (control, "managed"):
                for metric in ("direct", "cited", "elapsed_ms", "returned_bytes"):
                    self.assertEqual(
                        sum(g[arm][metric] for g in groups.values()),
                        result["arms"][arm][metric],
                    )
        rows.reverse()
        self.assertEqual(validate(*args), result)

    def test_reconstruct_costs_and_keep_blindness_unverified(self):
        profile, plan, events, grades = panel()
        grades["reviews"].reverse()
        report = validate(profile, plan, events, grades)
        self.assertTrue(report["reported_thresholds_met"])
        self.assertFalse(report["verified_blind_study"])
        self.assertEqual(report["requests"]["managed"], dict(attempts=240, failures=60))
        self.assertEqual(
            report["evidence_points"]["managed"]["q0"],
            dict(first_relevant_ms=90, sufficient_ms=140),
        )
        managed = report["arms"]["managed"]
        self.assertEqual(managed["bytes_per_supported"], 750)
        self.assertEqual(managed["ms_per_supported"], 750)
        self.assertEqual(managed["median_calls"], 3)
        self.assertEqual(managed["warm_p95_ms"], 40)

    def test_offset_loss_remains_visible_and_timeout_is_charged(self):
        profile, plan, events, grades = panel()
        for i in (0, 1, 5):
            grades["reviews"][i].update(
                status="timeout",
                direct=0,
                cited=0,
                first_relevant_call=None,
                calls_to_evidence=None,
            )
        report = validate(profile, plan, events, grades)
        self.assertTrue(report["reported_thresholds_met"])
        self.assertEqual(report["lost_decisions"], dict(git=["q1"], stable=["q1"]))
        self.assertEqual(report["arms"]["managed"]["elapsed_ms"], 45000)

    def test_unmatched_or_incomplete(self):
        for field, value in dict(
            id="q2",
            repo="nexa",
            sha="e" * 40,
            model="new",
            build="other",
            question_sha256="0" * 64,
            answer_sha256="f" * 64,
            limits=dict(budget_bytes=16384, max_calls=8),
        ).items():
            with self.subTest(field=field), self.assertRaises(ValueError):
                profile, plan, events, grades = panel()
                events[1][field] = value
                validate(profile, plan, events, grades)
        for damage in (
            lambda p, q, e, g: p["repos"]["code"].update(sha="e" * 40),
            lambda p, q, e, g: q["questions"][1].update(
                question_sha256=q["questions"][0]["question_sha256"]
            ),
            lambda p, q, e, g: q["builds"].update(stable=q["builds"]["git"]),
            lambda p, q, e, g: e.pop(),
            lambda p, q, e, g: g["reviews"].pop(),
            lambda p, q, e, g: g["reviews"].append(g["reviews"][0]),
        ):
            docs = panel()
            damage(*docs)
            with self.assertRaises(ValueError):
                validate(*docs)

    def test_invalid_limits_or_serial_order(self):
        for damage in (
            lambda q, e: q.update(budget_bytes=8192),
            lambda q, e: q.pop("max_calls"),
            lambda q, e: q.update(max_calls=0),
            lambda q, e: q.update(max_calls=4.0),
            lambda q, e: q.update(max_calls=3),
            lambda q, e: e.update(started_ns=0),
            lambda q, e: e.update(ended_ns=e["started_ns"] + 100),
            lambda q, e: e["requests"][1].update(start_ns=e["started_ns"]),
            lambda q, e: e["requests"][0].update(returned_bytes=-1),
            lambda q, e: e["requests"][0].update(returned_bytes=16384),
            lambda q, e: e["requests"][1].update(warm=False),
        ):
            profile, plan, events, grades = panel()
            damage(plan["limits"], events[1])
            for e in events:
                e["limits"] = plan["limits"]
            with self.assertRaises(ValueError):
                validate(profile, plan, events, grades)

    def test_optional_deadline_requires_positive_finite_seconds(self):
        profile, plan, events, grades = panel()
        for event in events:
            event["limits"] = plan["limits"]
        for value in (None, True, 0, -1, "120", float("inf"), float("nan")):
            plan["limits"]["seconds"] = value
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ValueError, "seconds"),
            ):
                validate(profile, plan, events, grades)

    def test_deadline_includes_entire_attempt_and_charges_late_timeout(self):
        profile, plan, events, grades = panel()
        plan["limits"]["seconds"] = 120
        for event in events:
            event["limits"] = plan["limits"]
        last = events[-1]
        last["ended_ns"] = last["started_ns"] + 120_000_000_000
        validate(profile, plan, events, grades)
        last["ended_ns"] += 1
        with self.assertRaisesRegex(ValueError, "timeout"):
            validate(profile, plan, events, grades)
        grades["reviews"][-1].update(status="timeout", cited=0, direct=0)
        report = validate(profile, plan, events, grades)
        managed = report["arms"]["managed"]
        self.assertEqual(managed["supported"], 59)
        self.assertEqual(managed["elapsed_ms"], 59 * 750 + 120000.000001)

    def test_invalid_grade_points(self):
        for change in (
            dict(first_relevant_call=1),
            dict(first_relevant_call=4),
            dict(calls_to_evidence=5),
            dict(calls_to_evidence=None),
            dict(direct=0),
            dict(first_relevant_call=None),
            dict(first_relevant_call=True),
        ):
            profile, plan, events, grades = panel()
            grades["reviews"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(profile, plan, events, grades)

    def test_duplicate_json_keys_rejected_before_loading_any_profile(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(StringIO()) as err:
            path = Path(tmp) / "plan.json"
            path.write_text('{"model":"a","model":"b"}')
            self.assertEqual(main([str(path)] * 4), 2)
            self.assertIn("Duplicate JSON field", err.getvalue())

    def test_cli_reports_rejected_control_and_no_independent_claim(self):
        docs = panel()
        docs[3]["controls"]["false_premise_acceptance"]["failures"] = 1
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as out:
            paths = []
            for i, doc in enumerate(docs):
                path = Path(tmp) / f"input-{i}.json"
                path.write_text(json.dumps(doc))
                paths.append(str(path))
            with patch("benchmarks.audit.trial_receipts.load", return_value=docs[0]):
                self.assertEqual(main(paths), 1)
            report = json.loads(out.getvalue())
            self.assertFalse(report["control_gates"]["false_premise_acceptance"])
            self.assertFalse(report["verified_blind_study"])
