"""Synthetic sealed replies only. No private study or server."""

from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.audit.view_replay import replay
from benchmarks.inputs import digest
from benchmarks.store import save
from experimental.decision_view import DecisionView


def reply(rows, name="git_read", **page):
    text = json.dumps({"items": rows, **page}, ensure_ascii=False)
    req = dict(returned_bytes=len(text.encode()), ok=True)
    return dict(name=name, result=text, rows=rows, request=req)


class ReplayTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cell = self.root / "attempts/001.gz"
        self.cell.parent.mkdir()
        self.schedule = self.root / "schedule.json"
        self.schedule.write_text('[["q","git"],["q","managed"]]')

    def seal(self, calls, raw=""):
        event = dict(
            id="q",
            arm="managed",
            repo="demo",
            sha="a" * 40,
            requests=[c["request"] for c in calls],
            limits=dict(budget_bytes=16384),
            answer_sha256=sha256(raw.encode()).hexdigest(),
        )
        save(self.cell, dict(event=event, events=calls, raw_answer=raw))
        # Deliberately do not create the git attempt, grades or answer keys.
        files = {
            "attempts/001.gz": digest(self.cell),
            "schedule.json": digest(self.schedule),
            "keys.json": "unavailable",
        }
        manifest = self.root / "decision-seal.json"
        manifest.write_text(json.dumps(dict(sha256=files)))
        return digest(manifest)

    def test_overlap_inspection_errors_and_unavailable_citations(self):
        rows = [["a.py", 1, 2, "β\n     two"]]
        inspect = reply(
            [["a.py", 2, 2, "     two"]],
            "inspect",
            items=[[0, 2, 2, "     two", "utf-8"]],
        )
        error = dict(request=dict(ok=False, returned_bytes=3), result="bad", rows=[])
        calls = [reply(rows), inspect, error, reply([["a.py", 4, 4, "\tfour"]])]
        citations = [["a.py", 1, 2], ["a.py", 2, 4], ["absent", 1, 1], None]
        r = replay(self.root, self.seal(calls, json.dumps(dict(citations=citations))))
        self.assertEqual(
            (r["calls"], r["rendered_calls"], r["failed_bytes"]), (4, 3, 3)
        )
        self.assertEqual(
            (r["delivered_lines"], r["unique_lines"], r["retained_lines"]), (4, 3, 3)
        )
        self.assertEqual((r["citation_hits"], r["invalid_citations"]), (1, 3))
        self.assertEqual(
            r["original_bytes"], sum(len(c["result"].encode()) for c in calls)
        )
        self.assertEqual(r["delta_bytes"], r["view_bytes"] - r["original_bytes"])

    def test_cost_includes_metadata_and_utf8_even_over_budget(self):
        rows = [["a.py", 1, 1, "β" * 8192]]
        r = replay(self.root, self.seal([reply(rows)]))
        self.assertGreater(r["view_bytes"], 16384)
        self.assertEqual((r["view_over_16k"], r["empty_answers"]), (1, 1))

    def test_mismatched_pin_before_normalization(self):
        seal = self.seal([reply([], scope="other")])
        with self.assertRaisesRegex(ValueError, "page pin"):
            replay(self.root, seal)

    def test_normalized_inspection_cannot_replace_returned_text(self):
        call = reply(
            [["a.py", 1, 1, "other"]], "inspect", items=[[0, 1, 1, "original", "utf-8"]]
        )
        with self.assertRaisesRegex(ValueError, "Different inspection"):
            replay(self.root, self.seal([call]))

    def test_corrupt_display_even_with_intact_client_state(self):
        seal = self.seal([reply([["a.py", 1, 1, "original"]])])
        deliver = DecisionView.deliver

        def corrupt(view, page):
            return deliver(view, page).replace("original", "changed")

        with patch.object(DecisionView, "deliver", corrupt):
            with self.assertRaisesRegex(ValueError, "coverage changed"):
                replay(self.root, seal)

    def test_stale_seal_and_modified_attempt(self):
        seal = self.seal([reply([])])
        with self.assertRaisesRegex(ValueError, "decision-seal"):
            replay(self.root, "0" * 64)
        self.cell.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "001.gz"):
            replay(self.root, seal)

    def test_post_replay_guard(self):
        seal = self.seal([reply([])])

        def change(page):
            self.schedule.write_text("[]")
            return "{}"

        with patch.object(DecisionView, "deliver", side_effect=change):
            with self.assertRaisesRegex(ValueError, "schedule.json"):
                replay(self.root, seal)
