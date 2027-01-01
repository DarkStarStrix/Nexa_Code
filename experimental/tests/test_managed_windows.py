"""Deferred managed source must remain reachable, pinned and uncitable until opened."""

from concurrent.futures import Future
import os
import unittest
from unittest.mock import patch

from nexa_code.evidence import result_size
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
            dict(initial_windows=1, path="pkg/job_1.py"),
            dict(initial_windows=1, symbols=["foo"]),
        ):
            with self.assertRaises(ValueError):
                self.seed(**args)
