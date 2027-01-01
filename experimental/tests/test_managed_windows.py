"""Deferred managed source must remain reachable, pinned and uncitable until opened."""

from concurrent.futures import Future
import os
import unittest
from unittest.mock import patch

from nexa_code.evidence import result_size
from experimental.decision_view import DecisionView
from experimental.navigator.managed import ManagedServer
from experimental.tests import test_connect


class Windows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = cls.fixture = test_connect.Connected()
        cls.addClassCleanup(fixture.doCleanups)
        fixture.setUp()
        cls.enterClassContext(
            patch.dict(os.environ, NEXA_CODE_NAVIGATION_ROOT=str(fixture.base / "nav"))
        )
        fixture.setup_repo(
            **{
                f"pkg/job_{i}.py": f"def restore_checkpoint_{i}(state):\n"
                + "".join(f"    state['step_{j}'] = {j} + {i}\n" for j in range(15))
                + "    return state\n"
                for i in range(6)
            }
        )
        for path in (fixture.root / "pkg").iterdir():
            path.write_text("dirty")

    def setUp(self):
        s = self.server = ManagedServer(self.fixture.base, self.fixture.cfg, route=True)
        self.addCleanup(s.close)

    def seed(self, **kw):
        return self.server.investigate(
            dict(
                repo="demo",
                sha=self.fixture.sha,
                scope="pkg",
                question="How does restore checkpoint update the state?",
                context=[],
                **kw,
            )
        )

    def test_batch_matches_full_source_in_original_order(self):
        for budget in (8192, 16384):
            expected = self.seed(max_bytes=budget)
            self.assertNotIn("deferred", expected)
            page = self.seed(initial_windows=1, max_bytes=budget, max_calls=2)
            self.assertEqual(page["items"], expected["items"][:1])
            self.assertEqual(page["state"], "partial")
            self.assertIn("deferred_source", page["gaps"])
            pending = page["deferred"]
            self.assertGreater(len(pending), 1)
            self.assertEqual(
                [x[:3] for x in pending], [x[:3] for x in expected["items"][1:]]
            )
            sid = page["session"]
            follow = self.server.call(
                "inspect",
                dict(session=sid, refs=[x[-1] for x in pending], compact=True),
            )
            self.assertFalse(follow["omitted"])
            self.assertEqual(follow["sha"], self.fixture.sha)
            rows = [[pending[i][0], a, b, text] for i, a, b, text, _ in follow["items"]]
            self.assertEqual(page["items"] + rows, expected["items"])
            session = self.server.sessions[sid]
            self.assertEqual(session.opened_rows, expected["items"])
            self.assertEqual(session.calls_left, 0)
            self.assertEqual(
                session.remaining, budget - result_size(page) - result_size(follow)
            )

    def test_coordinates_are_leads_until_chosen(self):
        page = self.seed(initial_windows=1)
        sid = page["session"]
        a, b = page["deferred"][:2]
        claim = dict(session=sid, citations=[a[:3], b[:3]])
        before = self.server.call("check_decision", claim)
        self.assertEqual(before["citations"], [])
        self.server.call("inspect", dict(session=sid, refs=[b[-1]], compact=True))
        after = self.server.call("check_decision", claim)
        self.assertEqual(after["citations"], [b[:3]])
        self.assertEqual(after["missing"], [a[:3]])
        with self.assertRaises(ValueError):
            self.server.call(
                "inspect",
                dict(session=sid, refs=[dict(ref=a[-1], start=a[1], end=a[2] + 1)]),
            )

    def test_view_inspects_deferred_source_and_keeps_the_mcp_row_index(self):
        view = DecisionView(repo="demo", sha=self.fixture.sha, scope="pkg")

        def call(name, **args):
            return self.server.call(name, args)

        next(
            view.investigate(
                call,
                question="How does restore checkpoint update the state?",
                context=[],
                initial_windows=1,
            )
        )
        session = self.server.sessions[view.session]
        self.assertEqual(len(session.opened_rows), 1)
        first = view.inspect(call, ["@1", "@2"])
        self.assertIn('"at":[1,', first)
        self.assertEqual(len(session.opened_rows), 3)
        for p, a, b, text in session.opened_rows:
            tag = view.refs.files[p]
            self.assertEqual(view.citations([f"{tag}{a}-{b}"]), [[p, a, b]])
            self.assertEqual("\n".join(view.lines[p, i] for i in range(a, b + 1)), text)
        self.assertNotIn("dirty", first)

    def test_grouped_files_keep_disjoint_windows_and_delivery_order(self):
        from experimental.navigator.managed_read import source_range

        # Interleave the ranked windows while reading the real pinned blobs.
        a, b, c = [f"pkg/job_{i}.py" for i in range(3)]
        ranked = [(a, 1, 4), (b, 2, 7), (a, 10, 17), (c, 3, 14), (b, 9, 16)]
        expected = []

        def discover(s, *args, **kwargs):
            expected.extend(source_range(s, *coords) for coords in ranked)
            return dict(items=expected)

        with patch("experimental.navigator.managed_read.directed.discover", discover):
            page = self.seed(initial_files=1)
        self.assertEqual(page["items"], [expected[0], expected[2]])
        self.assertNotIn("dirty", str(page))
        sid = page["session"]
        session = self.server.sessions[sid]
        self.assertEqual(session.read_spans, [ranked[0], ranked[2]])
        leads = page["deferred"]
        self.assertEqual([r[0] for r in leads], [b, c, b])
        chosen = [leads[2][-1], leads[0][-1]]
        batch = self.server.call(
            "inspect", dict(session=sid, refs=chosen, compact=True)
        )
        self.assertFalse(batch["omitted"])
        self.assertEqual(session.read_spans, [ranked[i] for i in [0, 2, 4, 1]])
        self.assertEqual(session.opened_rows, [expected[i] for i in [0, 2, 4, 1]])
        proposal = [[b, 9, 16], [c, 3, 14], [a, 5, 9]]
        check = self.server.call(
            "check_decision", dict(session=sid, citations=proposal)
        )
        self.assertEqual(check["citations"], [[b, 9, 16]])
        self.assertCountEqual(check["missing"], proposal[1:])

    def test_final_collection_after_poll_cannot_offer_unreadable_windows(self):
        expected = self.seed()["items"]
        pending = Future()
        state = dict(source="missing", navigation="missing")
        with (
            patch("experimental.navigator.managed.health", return_value=state),
            patch.object(self.server.maintenance, "submit", return_value=pending),
        ):
            page = self.seed(initial_windows=1, max_calls=3)
        try:
            token = dict(resume=page["resume"])
            poll = self.server.investigate(token)
            self.assertEqual(poll["calls_left"], 1)
        finally:
            pending.set_result(None)
        final = self.server.investigate(dict(token, collect="wait"))
        self.assertEqual(final["calls_left"], 0)
        self.assertNotIn("deferred", final)
        self.assertEqual(final["items"], expected)

    def test_cold_file_preview_keeps_a_call_for_inspect(self):
        expected = self.seed()["items"]
        for polls in (0, 5):
            pending = Future()
            state = dict(source="missing", navigation="missing")
            with (
                patch("experimental.navigator.managed.health", return_value=state),
                patch.object(self.server.maintenance, "submit", return_value=pending),
            ):
                page = self.seed(initial_files=1)
            token = dict(resume=page["resume"])
            try:
                for _ in range(polls):
                    self.assertEqual(self.server.investigate(token)["state"], "pending")
                if polls:
                    with self.assertRaisesRegex(ValueError, "reserved"):
                        self.server.investigate(token)
            finally:
                pending.set_result(None)
            result = self.server.investigate(dict(token, collect="wait"))
            self.assertIn("deferred", result)
            self.assertEqual(result["calls_left"], 6 - polls)
            sid = result["session"]
            refs = [r[-1] for r in result["deferred"]]
            batch = self.server.call(
                "inspect", dict(session=sid, refs=refs, compact=True)
            )
            self.assertFalse(batch["omitted"])
            self.assertCountEqual(self.server.sessions[sid].opened_rows, expected)
            self.assertEqual(self.server.sessions[sid].calls_left, 5 - polls)

    def test_no_unreachable_offer_and_invalid_modes(self):
        page = self.seed(initial_windows=1, max_calls=1)
        self.assertNotIn("deferred", page)
        self.assertEqual(page["items"], self.seed()["items"])
        small = self.seed(max_bytes=1024, initial_windows=1)
        self.assertNotIn("deferred", small)
        self.assertLessEqual(result_size(small), 1024)
        with self.assertRaises(ValueError):
            self.server.investigate(
                dict(session=page["session"], question="Which job?", initial_windows=2)
            )
        for args in (
            dict(initial_windows=True),
            dict(initial_windows=0),
            dict(initial_windows=17),
            dict(initial_files=0),
            dict(initial_files=1, initial_windows=1),
            dict(initial_files=1, path="pkg/job_1.py"),
            dict(initial_windows=1, path="pkg/job_1.py"),
            dict(initial_windows=1, symbols=["foo"]),
        ):
            with self.assertRaises(ValueError):
                self.seed(**args)
