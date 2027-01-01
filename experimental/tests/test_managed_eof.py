"""Explicit path ranges may overrun EOF, but only delivered lines are citable."""

import os
import unittest

from nexa_code.evidence import result_size
from experimental.navigator.managed import ManagedServer
from experimental.navigator.managed_read import source_range
from experimental.tests import test_connect


class ManagedEOF(unittest.TestCase):
    def setUp(self):
        fixture = self.fixture = test_connect.Connected()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        os.environ["NEXA_CODE_NAVIGATION_ROOT"] = str(fixture.base / "nav")
        fixture.setup_repo(
            **{
                "pkg/main.py": "def choose():\n    return 'café'\n",
                "pkg/notes.txt": "a\n\nlast",
                "pkg/large.txt": "z" * 1500,
            }
        )
        self.server = ManagedServer(fixture.base, fixture.cfg, route=True)
        self.addCleanup(self.server.close)
        self.args = dict(
            repo="demo",
            sha=fixture.sha,
            scope="pkg",
            path="pkg/main.py",
            question="What does choose return?",
            context=[],
            start=2,
            end=201,
        )

    def test_short_read_does_not_authorize_undelivered_lines(self):
        (self.fixture.root / "pkg/main.py").write_text("dirty\n" * 8)
        page = self.server.investigate(self.args | {"required_outcomes": ["result"]})
        self.assertEqual((page["sha"], page["scope"]), (self.fixture.sha, "pkg"))
        self.assertEqual(page["items"], [["pkg/main.py", 2, 2, "    return 'café'"]])
        self.assertEqual(page["state"], "partial")
        self.assertIn("end_past_eof", page["gaps"])
        self.assertEqual(page["short_read"], {"requested_end": 201, "actual_end": 2})
        sid = page["session"]
        labels = self.server.call("check_decision", dict(session=sid))
        self.assertEqual(labels["ranges"], [["A", "pkg/main.py", 2, 2]])
        with self.assertRaisesRegex(ValueError, "opened source labels"):
            self.server.call(
                "check_decision",
                dict(
                    session=sid,
                    packet=labels["packet"],
                    draft='{"outcomes":{"result":[[],["A3"],"Past EOF."]}}',
                ),
            )
        self.assertEqual(
            self.server.sessions[sid].remaining,
            16384 - result_size(page) - result_size(labels),
        )

    def test_cold_read_and_collection_share_one_ledger(self):
        fixture = self.fixture
        (fixture.root / "pkg/notes.txt").write_text("a\n\nfinal")
        fixture.git("commit", "-am", "unindexed")
        sha = fixture.git("rev-parse", "HEAD").decode().strip()
        with self.assertRaises(ValueError):
            self.server.investigate(self.args | dict(sha=sha, start=3))
        self.assertFalse(self.server.pending)
        first = self.server.investigate(
            self.args | dict(path="pkg/notes.txt", sha=sha, max_calls=2, max_bytes=1024)
        )
        self.assertEqual(first["origin"], "git")
        self.assertEqual(first["items"], [["pkg/notes.txt", 2, 3, "\nfinal"]])
        final = self.server.investigate(dict(resume=first["resume"], collect="wait"))
        for page in (first, final):
            self.assertEqual((page["sha"], page["scope"]), (sha, "pkg"))
            self.assertEqual(page["state"], "partial")
            self.assertIn("end_past_eof", page["gaps"])
            self.assertEqual(
                page["short_read"], {"requested_end": 201, "actual_end": 3}
            )
        self.assertTrue(final["already_opened"])
        self.assertEqual(final["items"], [])
        self.assertEqual(final["calls_left"], 0)
        self.assertEqual(
            final["bytes_left"], 1024 - result_size(first) - result_size(final)
        )
        session = self.server.sessions[final["session"]]
        self.assertEqual(session.read_spans, [("pkg/notes.txt", 2, 3)])

    def test_invalid_and_structural_ranges_stay_strict(self):
        for overrides in (
            dict(start=3),
            dict(end=202),
            dict(end=1),
            dict(path="app.py"),
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                self.server.investigate(self.args | overrides)
        page = self.server.investigate(self.args | dict(end=2))
        self.assertEqual(page["state"], "ready")
        self.assertNotIn("short_read", page)
        with self.assertRaises(ValueError):
            source_range(self.server.sessions[page["session"]], "pkg/main.py", 2, 3)

    def test_budget_rejection_adds_no_citable_span(self):
        page = self.server.investigate(
            self.args | dict(path="pkg/large.txt", start=1, end=200, max_bytes=1024)
        )
        self.assertIn("range_exceeds_budget", page["gaps"])
        self.assertEqual(page["items"], [])
        self.assertNotIn("already_opened", page)
        self.assertEqual(self.server.sessions[page["session"]].read_spans, [])
