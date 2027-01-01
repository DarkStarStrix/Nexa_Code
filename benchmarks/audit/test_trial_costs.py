"""Synthetic cost accounting. No private study, model or Git access."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.audit.test_trial_receipts import panel
from benchmarks.audit.trial_costs import main, summarize


class TrialCostsTest(unittest.TestCase):
    def test_exact_partition_includes_failed_calls_but_excludes_idle_time(self):
        profile, plan, events, grades = panel()
        # Start the first (failed) request 17 ns later, at the same end time.
        events[-1]["requests"][0]["start_ns"] += 17
        report = summarize(profile, plan, events[::-1], grades)
        managed = report["arms"]["managed"]
        self.assertEqual(managed["attempts"], 60)
        self.assertEqual(managed["requests"], 240)
        self.assertEqual(managed["failed_requests"], 60)
        self.assertEqual(
            managed["phases_ns"],
            dict(
                before_first=17,
                inside_requests=9_600_000_000 - 17,
                between_requests=1_800_000_000,
                after_last=33_600_000_000,
                no_request=0,
            ),
        )
        total = report["total"]
        self.assertEqual(total["attempts"], 180)
        self.assertEqual(total["elapsed_ns"], 165_000_000_000)
        self.assertEqual(total["failed_requests"], 180)
        for key, duration in total["phases_ns"].items():
            self.assertEqual(
                duration, sum(arm["phases_ns"][key] for arm in report["arms"].values())
            )
        self.assertEqual(sum(total["phases_ns"].values()), total["elapsed_ns"])
        self.assertEqual(
            report["projected_answer_seconds"], dict(managed_12=9, full_180=165)
        )
        self.assertFalse(report["verified_blind_study"])

    def test_no_successful_decisions_or_calls_still_cost_time(self):
        profile, plan, events, grades = panel()
        for event, review in zip(events, grades["reviews"], strict=True):
            if event["arm"] == "managed":
                event["requests"] = []
                review.update(
                    status="timeout",
                    direct=0,
                    cited=0,
                    first_relevant_call=None,
                    calls_to_evidence=None,
                )
        # Include one long timeout with only a failed tool call.
        last = events[-1]
        start = last["started_ns"]
        last["ended_ns"] = start + 120_000_000_000
        last["requests"].append(
            dict(
                start_ns=start, end_ns=start + 1, returned_bytes=0, warm=True, ok=False
            )
        )
        report = summarize(profile, plan, events, grades)
        managed = report["arms"]["managed"]
        self.assertFalse(report["reported_thresholds_met"])
        self.assertEqual(managed["attempts_without_requests"], 59)
        self.assertEqual(managed["failed_requests"], 1)
        self.assertEqual(
            managed["phases_ns"],
            dict(
                before_first=0,
                inside_requests=1,
                between_requests=0,
                after_last=119_999_999_999,
                no_request=44_250_000_000,
            ),
        )
        self.assertEqual(
            report["projected_answer_seconds"], dict(managed_12=32.85, full_180=284.25)
        )

    def test_validate_before_projection(self):
        for damage in (
            lambda e: e.pop(),
            lambda e: e[0].update(build="different"),
            lambda e: e[0].update(ended_ns=e[1]["started_ns"] + 1),
            lambda e: e[0]["requests"][1].update(start_ns=1),
        ):
            profile, plan, events, grades = panel()
            damage(events)
            with self.assertRaises(ValueError):
                summarize(profile, plan, events, grades)

    def test_cli_gate_status_and_aggregate_output_only(self):
        docs = panel()
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / f"{i}.json" for i in range(len(docs))]
            for i, doc in enumerate(docs):
                paths[i].write_text(json.dumps(doc))
            argv = list(map(str, paths))
            for failures in (0, 1):
                docs[3]["controls"]["incorrect_source"]["failures"] = failures
                paths[3].write_text(json.dumps(docs[3]))
                with (
                    patch("benchmarks.audit.trial_costs.load", return_value=docs[0]),
                    redirect_stdout(StringIO()) as out,
                ):
                    self.assertEqual(main(argv), failures)
                result = json.loads(out.getvalue())
                self.assertEqual(result["reported_thresholds_met"], not failures)
                for field in ("id", "question_sha256", "answer_sha256", "sha", "build"):
                    self.assertNotIn(docs[2][0][field], out.getvalue())
            paths[1].write_text('{"model":"a","model":"b"}')
            with redirect_stderr(StringIO()) as err, redirect_stdout(StringIO()) as out:
                self.assertEqual(main(argv), 2)
                self.assertIn("Duplicate JSON field", err.getvalue())
                self.assertEqual(out.getvalue(), "")
