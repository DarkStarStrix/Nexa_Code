import unittest
from unittest.mock import patch

from experimental import qualify


class ReleaseChecks(unittest.TestCase):
    def test_partial_and_wrong_file_anchors_do_not_count(self):
        spec = {
            "files": {"a": {"path": "x.py"}, "b": {"path": "y.py"}},
            "multi": [1, 2],
            "cross_module": [1, 2],
        }
        rows = [["a2-3 b3-4"]] * 3
        x = dict(path="x.py", span=[2, 4])
        y = dict(path="y.py", span=[3, 3])
        tail = dict(path="y.py", span=[4, 4])
        counts = qualify.anchor_counts(spec, rows, [[x], [x, y], [x, y, tail]])
        self.assertEqual(counts, dict(all=1, multi=0, cross_module=0))

    def test_navigation_alone_cannot_clear_release(self):
        warm = dict(median_ms=50, p95_ms=100)
        history = dict(
            manifest=qualify.MANIFEST,
            baseline=qualify.BASE,
            source="snapshot",
            ordered_results_sha256=qualify.PRIOR,
            adversarial=100,
            navigation=dict(unreachable_lines=0),
            changed=0,
            cold=dict(first_request=warm),
            runs=[dict(warm=dict(discover=warm))] * 2,
        )
        with (
            patch.object(qualify, "source", return_value="snapshot"),
            patch.object(qualify, "holdout", return_value=dict(discovery=warm)),
        ):
            result = qualify.qualify(None, history)
            self.assertTrue(all(result["machine_checks"].values()))
            self.assertEqual(result["status"], "requires_review")
            history["navigation"]["unreachable_lines"] = 1
            self.assertEqual(qualify.qualify(None, history)["status"], "blocked")
            with self.assertRaisesRegex(ValueError, "Stale history"):
                qualify.qualify(None, dict(history, source="stale"))

    def test_gate_rejects_stale_sources_and_incomplete_trials(self):
        import json
        import tempfile
        from pathlib import Path
        from experimental.production import HERE, assess, compare

        trial = json.loads((HERE / "results/trial-expanded-0.6.json").read_bytes())
        self.assertEqual(compare(trial)["A"]["attempts"], 4)
        with self.assertRaises(ValueError):
            compare(dict(trial, cases=trial["cases"][:-1]))
        trial["cases"][7]["local_bytes_estimate"] = 16384
        with self.assertRaises(ValueError):
            compare(trial)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for key in ("release", "passages", "decisions", "trial-expanded"):
                name = key + "-0.6.json"
                (folder / name).write_bytes((HERE / "results" / name).read_bytes())
            with patch("experimental.production.source", return_value="wrong"):
                with self.assertRaisesRegex(ValueError, "Unmatched source"):
                    assess(folder)
            p = folder / "decisions-0.6.json"
            review = json.loads(p.read_bytes())
            p.write_text(json.dumps(dict(review, multi=14)))
            # The fixture belongs to the archived 0.6 build. Exercise its decision
            # gate separately from the live candidate's source mismatch above.
            with patch("experimental.production.source", return_value=review["source"]):
                self.assertEqual(assess(folder)["status"], "blocked")

    def test_review_requests_and_context_ranges(self):
        from experimental.decisions import requests
        from experimental.lookup import windows

        item = dict(span=[4, 50], ref="x")
        self.assertEqual(requests([item], [[0, 7, 9]]), [dict(ref="x", start=7, end=9)])
        for selection in ([[0, 1, 7]], [[0, 50, 51]], [-1], [0] * 17):
            with self.assertRaises(ValueError):
                requests([item], selection)
        rows = [
            ["f.py", "a", 1, 8, "setup", 6, "", "text"],
            ["f.py", "b", 9, 16, "setup", 14, "", "text"],
        ]
        self.assertEqual(
            windows(rows, [[0, "full", 3, 25, "setup"]]),
            [dict(ref="full", start=3, end=25)],
        )
        other = [["g.py", "a", 1, 8, "setup", 6, "", "text"], rows[1]]
        self.assertEqual(
            [r["ref"] for r in windows(other, [[1, "full", 3, 25, "setup"]])],
            ["a", "full"],
        )
