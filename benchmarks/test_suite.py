"""Synthetic failure tests. No real questions, model access, or indexes."""

from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.decisions import (
    check_attempt,
    validate_grade,
    decision_gates,
    status,
    delivered,
)
from benchmarks.inputs import verified, dump, fingerprint
from benchmarks.metrics import CAPS, evidence, quantile, summarize
from benchmarks.runner import replay, wire, check_pin, requests
from benchmarks.replay import checked_spans
from benchmarks.store import existing, save, cell, restore, locked, execute


class EvidenceTests(unittest.TestCase):
    key = dict(pins=[["worker.py", 2, "execute()"]], support=[["worker.py", 1, 2]])

    def test_exact_text_and_path(self):
        self.assertFalse(
            evidence([("other.py", 2, 2, "execute()")], self.key)["complete"]
        )
        self.assertFalse(
            evidence([("worker.py", 3, 3, "execute()")], self.key)["complete"]
        )
        with self.assertRaisesRegex(ValueError, "differs"):
            evidence([("worker.py", 2, 2, "skip()")], self.key)

    def test_blank_and_duplicate_reads(self):
        span = ("worker.py", 2, 2, "execute()")
        got = evidence([("worker.py", 1, 1, " "), span, span], self.key)
        self.assertEqual(
            got, dict(hits=[("worker.py", 2)], complete=True, useful=2, count=3)
        )

    def test_nearest_rank(self):
        self.assertEqual(quantile(range(1, 21)), 19)
        for bad in ([], [float("nan")], [-1]):
            with self.assertRaises(ValueError):
                quantile(bad)

    @staticmethod
    def pair():
        def arm(n):
            return dict(hits=[("worker.py", n)], useful=1, count=2, complete=False)

        return [
            dict(
                group="primary",
                key="example",
                cap=c,
                connected=arm(1),
                planned=arm(2),
                candidate=arm(1),
                bytes=500,
                times=[100, 100],
            )
            for c in CAPS
        ]

    def test_same_total_cannot_hide_loss(self):
        result = summarize(self.pair(), False)[0]
        self.assertFalse(result["gates"]["no_lost_pins"])
        self.assertEqual(result["losses"], [["primary/example", [("worker.py", 2)]]])

    def test_pooled_precision_cannot_hide_regression(self):
        rows = self.pair()
        for r in deepcopy(rows):
            r["group"] = "fresh"
            r["candidate"]["useful"] = 2
            rows.append(r)
        rows[0]["candidate"]["useful"] = 0
        self.assertEqual(summarize(rows, False)[0]["precision_failures"], ["primary"])

    def test_limits_apply_to_each_session(self):
        rows = self.pair()
        self.assertTrue(summarize(rows, False)[0]["gates"]["latency"])
        rows[0]["times"].append(1)
        self.assertFalse(summarize(rows, False)[0]["gates"]["latency"])
        rows[1]["bytes"] = 16385
        with self.assertRaisesRegex(ValueError, "budget"):
            summarize(rows, False)

    def test_partial_runs_cannot_pass(self):
        rows = self.pair()
        with self.assertRaisesRegex(ValueError, "cohort"):
            summarize(rows, True)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            summarize(rows + rows, False)


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.pin = dict(sha="a" * 40, repo="repo", scope="")
        self.ref = dict(start=6, end=6, ref="xref")
        self.act = dict(
            **self.pin,
            action="read",
            reason="test this effect",
            key="a",
            cap=8192,
            selections=[dict(path="t.py", match="test", **self.ref)],
        )
        self.seed = dict(
            **self.pin,
            session="s",
            items=[],
            suggestions=[dict(path="t.py", match="test", request=self.ref)],
        )
        self.follow = dict(
            **self.pin, session="s", items=[[0, 6, 6, "assert ok", None]]
        )

    def run_case(self):
        events = []

        def call(name, **kwargs):
            events.append(name)
            if name == "discover":
                self.assertEqual(
                    set(kwargs),
                    {"read", "question", "repo", "sha", "max_bytes", "context"},
                )
                self.assertEqual(kwargs["context"], [])
                return deepcopy(self.seed), 30
            self.assertEqual(kwargs, dict(session="s", compact=True, refs=[self.ref]))
            return deepcopy(self.follow), 4

        row = replay(call, "g", "what?", self.act, lambda: events.append("note"))
        self.assertEqual(events, ["discover", "note", "inspect"])
        return row

    def test_managed_route_uses_investigation_and_only_offered_addresses(self):
        calls = []

        def call(name, **kwargs):
            calls.append(name)
            if name == "investigate":
                self.assertNotIn("read", kwargs)
                self.assertNotIn("symbols", kwargs)
                return dict(deepcopy(self.seed), state="ready"), 1
            self.assertEqual(kwargs["refs"], [self.ref])
            return deepcopy(self.follow), 2

        call.managed = True
        row = replay(call, "g", "what?", self.act, lambda: calls.append("log"))
        self.assertEqual(calls, ["investigate", "log", "inspect"])
        self.assertEqual(row["ms"], [1, 2])
        self.seed["suggestions"] = []
        with self.assertRaisesRegex(ValueError, "address unavailable"):
            replay(call, "g", "what?", self.act, lambda: None)

    def test_charge_all_bytes_log_before_read(self):
        row = self.run_case()
        self.assertEqual(row["bytes"], len(wire(self.seed)) + len(wire(self.follow)))
        self.assertEqual(row["ms"], [30, 4])
        self.assertEqual(
            checked_spans(row, self.act), [("t.py", 6, 6, "assert ok", None)]
        )

    def test_no_credit_for_suggestions(self):
        row = self.run_case()
        row.update(follow=None, ms=[30])
        self.act.update(action="stop", selections=[])
        self.assertEqual(checked_spans(row, self.act), [])

    def test_no_silent_replacement_of_missing_lead(self):
        self.act["selections"][0]["path"] = "elsewhere"
        with self.assertRaisesRegex(ValueError, "unavailable"):
            requests(self.seed, self.act)

    def test_omission_is_visible(self):
        row = self.run_case()
        row["follow"]["items"] = []
        with self.assertRaisesRegex(ValueError, "omitted"):
            checked_spans(row, self.act)

    def test_budget_overflow_or_replaced_session(self):
        self.act["cap"] = len(wire(self.seed))
        with self.assertRaisesRegex(ValueError, "budget"):
            self.run_case()
        self.act["cap"] = 8192
        self.follow["session"] = "new"
        with self.assertRaisesRegex(ValueError, "Session"):
            self.run_case()

    def test_scope_and_pin(self):
        for k in self.pin:
            with self.assertRaises(ValueError):
                check_pin({**self.pin, k: "different"}, "repo", "a" * 40)


class StorageTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()

    def test_replay_identity_tracks_launchers_separately_from_archived_python(self):
        folder = self.root / "experimental"
        runtime = folder / ".runtime-pin/nexa_code/_version.py"
        runtime.parent.mkdir(parents=True)
        runtime.write_text("version = 'fixture'")
        profile = dict(
            candidate=str(self.root),
            version="0.6.1.dev18",
            git=str(runtime),
            repos={},
            reference=str(self.root),
            choices=str(self.root),
        )
        with patch(
            "benchmarks.inputs.verified",
            side_effect=lambda root, names: dict.fromkeys(names, "fixture"),
        ):
            original, archive = fingerprint(profile)
            run = folder / "run"
            serve = folder / "serve"
            run.write_text("run")
            serve.write_text("serve")
            first, identity = fingerprint(profile)
            self.assertNotEqual(first, original)
            self.assertEqual(identity["source"], archive["source"])
            self.assertEqual(first, fingerprint(profile)[0])
            for launcher in (run, serve):
                with self.subTest(name=launcher.name):
                    previous = launcher.read_text()
                    launcher.write_text("modified")
                    self.assertNotEqual(fingerprint(profile)[0], first)
                    launcher.write_text(previous)
                    self.assertEqual(fingerprint(profile)[0], first)

    def test_corrupt_receipt(self):
        path = self.root / "input"
        path.write_bytes(b"initial")
        (self.root / "SHA256SUMS").write_text(
            hashlib.sha256(b"initial").hexdigest() + "  input\n"
        )
        verified(self.root, ["input"])
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            verified(self.root, ["input"])

    def test_resume_only_matching_cells(self):
        tag = ("g", "a", 8192)
        jobs = {tag: ("question", {})}
        path = cell(self.root, tag)
        self.assertEqual(existing(self.root, "abc", jobs), {})
        row = dict(group="g", k="a", c=8192)
        save(path, dict(fingerprint="abc", choice={}, row=row))
        self.assertEqual(existing(self.root, "abc", jobs), {tag: row})
        with self.assertRaises(ValueError):
            existing(self.root, "stale", jobs)
        with self.assertRaises(ValueError):
            save(path, {})
        path.write_bytes(b"truncated")
        with self.assertRaises(OSError):
            restore(path)

    def test_one_writer(self):
        with locked(self.root):
            with self.assertRaises(BlockingIOError), locked(self.root):
                pass

    def test_stop_before_full_replay_when_smoke_fails(self):
        with (
            patch("benchmarks.store.cases", return_value={}),
            patch("benchmarks.store.run") as run,
            patch("benchmarks.store.score", return_value=EvidenceTests.pair()),
            patch("benchmarks.store.fingerprint", return_value=("abc", {})),
        ):
            report = execute({}, "abc", self.root, "replay")
        self.assertFalse(report["passed"])
        run.assert_called_once()

    def test_progress_does_not_qualify_a_run(self):
        attempts = self.root / "qual/attempts"
        attempts.mkdir(parents=True)
        one = dict(key="a", v=18, cap=8192, thread="thread", bytes=120)
        (attempts / "one.json").write_text(dump(one))
        self.assertTrue(status(self.root)["unverified"])
        (attempts / "other.json").write_text(dump(one))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            status(self.root)


class DecisionTests(unittest.TestCase):
    def test_redacted_ledger_charges_previews_and_suggestions(self):
        pages = [dict(items=["preview"]), dict(items=[], suggestions=["unread"])]
        actions = [dict(action="stop", reason="enough")]
        sizes = [len(wire(dict(page, session="a" * 21))) for page in pages]
        a = dict(data=pages, actions=actions, cap=8192, bytes=sum(sizes))
        check_attempt(a, actions)
        for incorrect in (*sizes, sum(sizes) - 1):
            with self.assertRaisesRegex(ValueError, "byte ledger"):
                check_attempt(dict(a, bytes=incorrect), actions)

    def test_reject_missing_extra_or_rewritten_decisions(self):
        actions = [dict(action="stop", reason="enough")]
        for recorded in ([], actions * 2, [dict(action="stop", reason="another")]):
            with self.assertRaisesRegex(ValueError, "Decision ledger"):
                check_attempt(dict(actions=actions), recorded)

    def test_separate_initial_evidence_and_later_reads(self):
        first = ["x", 4, 4, "initial()"]
        later = ["x", 9, 9, "effect()"]
        data = dict(sha="sha", repo="r", scope="")
        a = dict(
            pages=[dict(data, items=[first]), dict(data, read="after", items=[later])],
            elapsed=[10, 50],
            times=[10, 4],
            actions=[dict(action="after", offset=42), dict(action="stop")],
        )
        self.assertEqual(delivered(a, "r", "sha"), ([first], [later]))
        # Before initial evidence, during the read, or after the response.
        for offset in (9, 48, 51):
            a["actions"][0]["offset"] = offset
            with self.assertRaisesRegex(ValueError, "prior decision"):
                delivered(a, "r", "sha")

    def test_preview_only_is_not_a_read(self):
        data = dict(sha="sha", repo="r", scope="")
        a = dict(data=[dict(data, items=[["x", "id", 3, 6, "fn", 5, "line"]]), {}])
        self.assertEqual(delivered(a, "r", "sha"), ([], []))

    def test_invalid_reference_remains_in_denominator(self):
        g = dict(id=0, full=True, wrong=False, direct=[True, True])
        r = dict(n=2, valid=[True, False], full=False, wrong=False, direct=1)
        validate_grade(r, g, 0)
        with self.assertRaises(ValueError):
            validate_grade(dict(r, full=True), g, 0)

    def test_no_rounding_or_false_claims(self):
        s = dict(
            full=45,
            multi=24,
            cited=100,
            direct=85,
            wrong=[],
            losses={},
            excerpts=9,
            useful=2,
            request_p95_ms=100,
            question_p95_ms=200,
        )
        self.assertTrue(all(decision_gates(s, s).values()))
        for k, v in dict(
            full=44,
            multi=23,
            wrong=["case"],
            direct=84,
            losses={"case": [1]},
            excerpts=10,
            request_p95_ms=100.001,
            question_p95_ms=201,
        ).items():
            self.assertFalse(all(decision_gates({**s, k: v}, s).values()), k)
