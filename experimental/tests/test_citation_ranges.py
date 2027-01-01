"""Proposed citations use the managed session's delivered bytes and Git pin."""

import json
import os
import unittest
from unittest.mock import patch

from experimental.navigator.citation_ranges import plan_ranges
from experimental.navigator.managed import ManagedServer
from experimental.navigator.managed_read import source_range
from experimental.tests import test_connect

PATH = "pkg/choose.py"
OTHER = "pkg/other.py"


class CitationRanges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = cls.fixture = test_connect.Connected()
        cls.addClassCleanup(fixture.doCleanups)
        fixture.setUp()
        cls.enterClassContext(
            patch.dict(os.environ, NEXA_CODE_NAVIGATION_ROOT=str(fixture.base / "nav"))
        )
        source = (
            "def choose(x):\n"
            "    value = x + 1\n"
            "\n"
            " \t\n"
            "    selected = value\n"
            "    if not selected:\n"
            "        raise ValueError('unseen failure')\n"
            "\n"
            "    # unseen comment\n"
            "    return selected\n"
        )
        fixture.setup_repo(
            **{
                PATH: source,
                OTHER: "a = 1\nb = 2\nc = 3\nd = 4\n",
                "pkg/long.txt": "x\n" * 200 + "\n" + "x\n" * 199,
                "pkg/other.txt": b"first\n\xff\nlast\n",
            }
        )
        cls.pin = fixture.sha
        # Neither HEAD nor a dirty file may authorize the old pin's gaps.
        fixture.setup_repo(**{PATH: source.replace("\n\n", "\n    pass\n")})
        (fixture.root / PATH).write_text("\n" * 10)

    def setUp(self):
        self.server = ManagedServer(self.fixture.base, self.fixture.cfg, route=True)
        self.addCleanup(self.server.close)
        self.args = dict(repo="demo", sha=self.pin, scope="pkg")

    def read(self, first, last, path=PATH):
        page = self.server.investigate(
            dict(
                self.args,
                question="What can choose return?",
                context=[],
                path=path,
                start=first,
                end=last,
            )
        )
        self.args = dict(session=page["session"])
        self.session = self.server.sessions[page["session"]]

    def test_verified_separator_splits_without_publishing_source_or_labels(self):
        self.read(1, 2)
        self.read(5, 5)
        opened = self.session.opened_rows.copy()
        result = plan_ranges(self.session, [[PATH, 1, 5]])
        self.assertEqual(
            json.loads(json.dumps(result)),
            dict(
                citation_status="ready",
                support_status="not_assessed",
                citations=[[PATH, 1, 2], [PATH, 5, 5]],
                missing=[],
                skipped_blank=[[PATH, 3, 4]],
            ),
        )
        self.assertEqual(self.session.opened_rows, opened)
        self.assertIsNone(self.session.decision_packet)
        self.assertEqual(
            plan_ranges(self.session, [[PATH, 3, 4]])["missing"], [[PATH, 3, 4]]
        )

    def test_unread_guard_and_comment_withhold_entire_range_until_read(self):
        self.read(5, 5)
        self.read(10, 10)
        self.read(1, 1, OTHER)
        proposed = [[PATH, 5, 10], [OTHER, 1, 1]]
        result = plan_ranges(self.session, proposed)
        self.assertEqual(result["citation_status"], "missing")
        self.assertEqual(result["citations"], [[OTHER, 1, 1]])
        self.assertEqual(result["missing"], [[PATH, 6, 7], [PATH, 9, 9]])
        self.assertEqual(result["skipped_blank"], [[PATH, 8, 8]])
        self.assertIn("investigate", result["next_step"])
        self.assertNotIn("unseen", json.dumps(result))
        for path, first, last in result["missing"]:
            self.read(first, last, path)
        repaired = plan_ranges(self.session, proposed)
        self.assertEqual(repaired["citation_status"], "ready")
        self.assertEqual(
            repaired["citations"], [[PATH, 5, 7], [PATH, 9, 10], [OTHER, 1, 1]]
        )

    def test_only_overlaps_share_citations_and_edges_stay_unread(self):
        self.read(1, 2, OTHER)
        self.read(3, 4, OTHER)
        self.read(5, 5)
        with patch(
            "experimental.navigator.citation_ranges.source_range",
            side_effect=AssertionError,
        ):
            result = plan_ranges(
                self.session,
                [
                    [OTHER, 4, 4],
                    [OTHER, 1, 2],
                    [OTHER, 2, 3],
                    [OTHER, 1, 2],
                    [PATH, 4, 6],
                    ["pkg/unopened.py", 1, 2],
                ],
            )
        self.assertEqual(result["citations"], [[OTHER, 4, 4], [OTHER, 1, 3]])
        self.assertEqual(
            result["missing"], [[PATH, 4, 4], [PATH, 6, 6], ["pkg/unopened.py", 1, 2]]
        )

    def test_conflicting_receipt_cannot_authorize_a_split(self):
        self.read(1, 2)
        self.read(5, 5)
        self.session.opened_rows[-1][3] = "    selected = changed"
        with self.assertRaisesRegex(ValueError, "pinned revision"):
            plan_ranges(self.session, [[PATH, 1, 5]])

    def test_oversized_unions_and_missing_windows_stay_resubmittable(self):
        path = "pkg/long.txt"
        self.read(1, 200, path)
        self.read(201, 400, path)
        proposals = [[path, 1, 200], [path, 200, 201], [path, 201, 400]]
        result = plan_ranges(self.session, proposals)
        self.assertEqual(result["citations"], proposals)
        self.assertEqual(plan_ranges(self.session, result["citations"]), result)
        missing = plan_ranges(
            self.session, [[PATH, 1, 200], [PATH, 180, 379], [PATH, 380, 579]]
        )
        self.assertEqual(
            missing["missing"], [[PATH, 1, 200], [PATH, 201, 400], [PATH, 401, 579]]
        )

    def test_expiry_during_a_read_stops_further_proposals(self):
        self.read(1, 2)
        self.read(5, 5)
        self.read(10, 10)

        def expire(session, *args):
            session.deadline = 0
            return source_range(session, *args)

        with (
            patch(
                "experimental.navigator.citation_ranges.source_range",
                side_effect=expire,
            ) as read,
            self.assertRaisesRegex(ValueError, "Time limit"),
        ):
            plan_ranges(self.session, [[PATH, 1, 5], [PATH, 5, 10]])
        self.assertEqual(read.call_count, 1)

    def test_unread_invalid_encoding_never_appears_in_an_error(self):
        path = "pkg/other.txt"
        self.read(1, 1, path)
        self.read(3, 3, path)
        with self.assertRaisesRegex(ValueError, "^Cannot verify separators as UTF-8$"):
            plan_ranges(self.session, [[path, 1, 3]])

    def test_blank_only_proof_malformed_ranges_and_scope_escape_are_rejected(self):
        self.read(1, 5)
        self.assertEqual(
            plan_ranges(self.session, [[PATH, 1, 5]])["citations"], [[PATH, 1, 5]]
        )
        for invalid in (
            [],
            [[PATH, 1, 2]] * 17,
            [[PATH, 3, 4]],
            [[PATH, True, 1]],
            [[PATH, 1, 2.0]],
            [[PATH, 1, 201]],
            [[PATH, 0, 2]],
            [[PATH, 2, 1]],
            [[PATH, 1, 2, "pretend source"]],
            [["app.py", 1, 2]],
            [["pkg/../app.py", 1, 2]],
            [{"path": PATH}],
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                plan_ranges(self.session, invalid)
