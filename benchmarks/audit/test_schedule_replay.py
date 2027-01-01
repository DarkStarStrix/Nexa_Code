"""Synthetic service timelines. Nanoseconds everywhere except ms receipts."""

from pathlib import Path
import tempfile
import unittest

from benchmarks.audit.schedule_replay import _schedule, _segments, estimate
from benchmarks.audit.test_trial_receipts import panel
from benchmarks.inputs import digest, dump
from benchmarks.store import save


class SchedulingTest(unittest.TestCase):
    def test_shared_broker_queues_only_overlapping_calls(self):
        a = [1, 5, 5]
        b = [3, 4, 1]
        self.assertEqual(_schedule([a, b], 1), (19, 0))
        self.assertEqual(_schedule([a, b], 2), (11, 3))
        self.assertEqual(_schedule([a, b, [9]], 2), (20, 3))
        self.assertEqual(_schedule([[50], [1], [30], [20]], 2), (51, 0))
        # B waits from 6 to 9, then A's second request waits from 9 to 10.
        self.assertEqual(_schedule([[5, 4, 0, 5, 1], [6, 1, 6]], 2), (16, 4))

    def test_failed_calls_and_attempts_have_full_cost(self):
        event = dict(started_ns=10, ended_ns=30, requests=[])
        self.assertEqual(_segments(event, 6, 2), [28])
        event["requests"].append(dict(start_ns=14, end_ns=18, ok=False))
        self.assertEqual(_segments(event, 6, 2), [10, 4, 14])

    def test_charge_invalid_judge_attempts_and_reject_corruption(self):
        profile, plan, events, grades = panel()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "attempts").mkdir()
            (root / "grades").mkdir()
            for i, e in enumerate(events):
                key = e["id"][1:]
                save(
                    root / f"attempts/{i:03d}.gz",
                    dict(event=e, raw_answer=f"answer-{key}", setup_ms=25),
                )
            for i in range(60):
                save(root / f"grades/{i:02d}.gz", dict(ms=1000))
            save(root / "grades/invalid-00-0.gz", dict(ms=2000))
            docs = {
                "plan": plan,
                "events": events,
                "unblinded": grades,
                "schedule": [[e["id"], e["arm"]] for e in events],
                "grades.sha": {f.name: digest(f) for f in (root / "grades").iterdir()},
            }
            for name, obj in docs.items():
                (root / f"{name}.json").write_text(dump(obj))
            manifest = {
                str(f.relative_to(root)): digest(f)
                for f in root.rglob("*")
                if f.is_file()
            }
            seal = root / "decision-seal.json"
            seal.write_text(dump(dict(sha256=manifest)))
            result = estimate(profile, root, digest(seal))
            self.assertEqual(result["review_attempts"], 61)
            self.assertEqual(result["observed_grading_s"], 62)
            self.assertEqual(result["by_workers"][1]["total_s"], 165 + 4.5 + 62 + 24)
            self.assertEqual(result["by_workers"][1]["summed_tool_queue_s"], 0)
            (root / "grades/01.gz").write_bytes(b"unexpected")
            with self.assertRaisesRegex(ValueError, "Digest mismatch"):
                estimate(profile, root, digest(seal))
