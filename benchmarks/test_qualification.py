"""Synthetic records check the scorer only. No retrieval or study data."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from benchmarks.qualification import CONTROLS, main, score


def panel():
    rows = []
    for i in range(60):
        repo = str(i // 20 + 1)
        for arm in ("git", "stable", "managed"):
            rows.append(
                dict(
                    id=f"case{i}",
                    repo=repo,
                    sha=repo * 40,
                    multihop=i < 36,
                    arm=arm,
                    budget_bytes=16384,
                    status="supported",
                    direct=17,
                    cited=20,
                    elapsed_ms=850 if arm == "managed" else 1000,
                    returned_bytes=750 if arm == "managed" else 1000,
                    warm_ms=[25, 30, 75, 110],
                    calls_to_evidence=4,
                )
            )
    controls = {name: dict(trials=1, failures=0) for name in CONTROLS}
    return dict(attempts=rows, controls=controls)


class QualificationTests(unittest.TestCase):
    def test_paired_citations_include_errors_and_preserve_the_full_score(self):
        payload = panel()
        rows = payload["attempts"]
        rows[0].update(status="abstained", direct=0, cited=0)
        rows[5].update(status="incomplete", direct=2, cited=5)
        rows[6].update(status="wrong", direct=4, cited=6)
        rows[8].update(status="timeout", direct=0, cited=0)
        rows[11].update(direct=1, cited=20)
        result = score(payload)
        pairs = result["paired_outcomes"]["git"]
        self.assertEqual(pairs["both"]["tasks"], 57)
        self.assertEqual(pairs["both"]["managed"]["direct"], 56 * 17 + 1)
        self.assertEqual(pairs["managed_only"]["git"]["cited"], 0)
        self.assertEqual(pairs["control_only"]["managed"]["direct"], 2)
        self.assertEqual(pairs["neither"]["git"]["cited"], 6)
        self.assertEqual(pairs["neither"]["managed"]["elapsed_ms"], 850)
        self.assertFalse(result["gates"]["direct_precision"])
        for control, groups in result["paired_outcomes"].items():
            self.assertEqual(sum(g["tasks"] for g in groups.values()), 60)
            for arm in (control, "managed"):
                for metric in ("direct", "cited", "elapsed_ms", "returned_bytes"):
                    self.assertEqual(
                        sum(g[arm][metric] for g in groups.values()),
                        result["arms"][arm][metric],
                    )
        payload["attempts"].reverse()
        self.assertEqual(score(payload), result)

    def test_inclusive_thresholds_are_never_blind_proof(self):
        payload = panel()
        report = score(payload)
        self.assertTrue(report["reported_thresholds_met"])
        self.assertFalse(report["verified_blind_study"])
        self.assertEqual(
            set(report["required_receipt_checks"].values()), {"unverified"}
        )
        payload["attempts"].reverse()
        self.assertEqual(score(payload), report)

    def test_exact_fractional_time_threshold(self):
        payload = panel()
        for row in payload["attempts"]:
            row["elapsed_ms"] = 852.21 if row["arm"] == "managed" else 1002.6
        self.assertTrue(score(payload)["gates"]["time_savings"])
        payload["attempts"][2]["elapsed_ms"] = 852.211
        self.assertFalse(score(payload)["gates"]["time_savings"])

    def test_uniform_stress_budget_cannot_qualify_for_release(self):
        payload = panel()
        for row in payload["attempts"]:
            row["budget_bytes"] = 8192
        with self.assertRaises(ValueError):
            score(payload)

    def test_missing_duplicate_unmatched_or_mixed_budget(self):
        for change in (
            dict(id="extra"),
            dict(id="case1"),
            dict(repo="2"),
            dict(sha="f" * 40),
            dict(sha="a3de61"),
            dict(multihop=False),
            dict(budget_bytes=8192),
            dict(returned_bytes=20000),
            dict(status="unknown"),
            dict(direct=21),
            dict(direct=0),
            dict(cited=True),
            dict(warm_ms=[]),
            dict(elapsed_ms=float("nan")),
            dict(calls_to_evidence=5),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                payload = panel()
                payload["attempts"][0].update(change)
                score(payload)
        payload = panel()
        del payload["attempts"][0]["cited"]
        with self.assertRaises(ValueError):
            score(payload)
        payload["attempts"].pop(0)
        with self.assertRaises(ValueError):
            score(payload)

    def test_exact_panel_mix(self):
        for change in (dict(multihop=False), dict(repo="2", sha="2" * 40)):
            payload = panel()
            for row in payload["attempts"][:3]:
                row.update(change)
            with self.assertRaises(ValueError):
                score(payload)

    def test_per_repository_gate_can_fail_with_strong_aggregate(self):
        payload = panel()
        for row in payload["attempts"][2::3]:
            row["direct"] = 15 if row["repo"] == "1" else 20
        report = score(payload)
        self.assertTrue(report["gates"]["direct_precision"])
        self.assertFalse(report["gates"]["repository_precision"])
        self.assertFalse(report["reported_thresholds_met"])

    def test_timeout_and_abstention_cost_is_charged_to_supported_results(self):
        payload = panel()
        for i, row in enumerate(payload["attempts"][2::3][:6]):
            row.update(
                status="timeout" if i % 2 else "abstained",
                direct=0,
                cited=0,
                calls_to_evidence=None,
            )
        report = score(payload)
        managed = report["arms"]["managed"]
        self.assertEqual(managed["supported"], 54)
        self.assertEqual(managed["incomplete"], 6)
        self.assertEqual(managed["ms_per_supported"], 850 * 60 / 54)
        self.assertEqual(managed["bytes_per_supported"], 750 * 60 / 54)
        self.assertTrue(report["gates"]["supported"])
        for gate in (
            "stable_support",
            "git_quality",
            "time_savings",
            "byte_savings",
            "multihop",
        ):
            self.assertFalse(report["gates"][gate])

    def test_no_supported_results_cannot_yield_an_efficiency_win(self):
        payload = panel()
        for row in payload["attempts"][2::3]:
            row.update(
                status="abstained",
                direct=0,
                cited=0,
                returned_bytes=0,
                calls_to_evidence=None,
                warm_ms=[],
            )
        report = score(payload)
        self.assertIsNone(report["arms"]["managed"]["ms_per_supported"])
        self.assertIsNone(report["arms"]["managed"]["median_calls"])
        for gate in (
            "time_savings",
            "byte_savings",
            "calls",
            "warm_p95",
            "direct_precision",
        ):
            self.assertFalse(report["gates"][gate])

    def test_slow_tail_fails_p99_independently(self):
        payload = panel()
        for row in payload["attempts"][2::3][:3]:
            row["warm_ms"][-1] = 251
        gates = score(payload)["gates"]
        self.assertTrue(gates["warm_p95"])
        self.assertFalse(gates["warm_p99"])

    def test_controls_are_required_individually(self):
        for name in CONTROLS:
            with self.subTest(name=name):
                payload = panel()
                control = payload["controls"][name]
                control["failures"] = 1
                report = score(payload)
                self.assertFalse(report["reported_thresholds_met"])
                self.assertFalse(report["control_gates"][name])
                control.update(failures=0, trials=0)
                with self.assertRaises(ValueError):
                    score(payload)
                del payload["controls"][name]
                with self.assertRaises(ValueError):
                    score(payload)

    def test_independent_baseline_and_risk_gates(self):
        payload = panel()
        rows = payload["attempts"]
        rows[0]["direct"] += 1
        rows[1]["direct"] += 1
        gates = score(payload)["gates"]
        self.assertFalse(gates["stable_precision"])
        self.assertFalse(gates["git_quality"])
        for row in rows[2::3]:
            row.update(warm_ms=[25, 30, 75, 110, 251], calls_to_evidence=5)
        rows[2]["status"] = "wrong"
        gates = score(payload)["gates"]
        for gate in ("zero_confidently_wrong", "calls", "warm_p95", "warm_p99"):
            self.assertFalse(gates[gate])

    def test_cli_reports_threshold_failure_and_malformed_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "panel.json"
            payload = panel()
            payload["attempts"][2]["elapsed_ms"] += 1
            path.write_text(json.dumps(payload))
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(main([str(path)]), 1)
            self.assertFalse(json.loads(output.getvalue())["gates"]["time_savings"])
            path.write_text('{"controls":{},"controls":{}}')
            with redirect_stderr(StringIO()) as errors:
                self.assertEqual(main([str(path)]), 2)
            self.assertIn("Duplicate JSON field", errors.getvalue())
