"""Committed Markdown regressions for navigation and decision mode."""

import unittest

from nexa_code.evidence import result_size
from nexa_code.repository import Revision
from experimental.navigator.context import ContextNavigator
from experimental.navigator.context_index import prepare
from experimental.tests import test_connect, test_context


class Passages(unittest.TestCase):
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo
    discover_site = test_connect.Connected.discover_site
    invoke = test_context.Context.invoke
    rule = "A reservation survives expiry\nand remains exclusive\nunless its owner releases it."

    def setUp(self):
        test_connect.Connected.setUp(self)
        docs = {
            "docs/a.md": "# Durable capacity management\n## Ownership\n### Timing\n"
            + self.rule
            + "\n- Another policy\n~~~python\n# Fake heading\nexample()\n~~~\n"
            "## Other\nOther terms.\n",
            "docs/noise.md": "".join(
                f"- Durable capacity management overview {i}\n" for i in range(12)
            ),
            "docs/history/old.md": "# Durable capacity management\nOld text.\n",
            "docs/long.md": "# Other\nTokenneedle\n" + "界" * 500 + "\n",
        }
        self.setup_repo(
            "from worker import process\ndef launch(x):\n    return process(x)\n",
            **docs,
            **{"worker.py": "def process(x):\n    return x+1\n"},
        )
        self.server = ContextNavigator(self.base, self.cfg, route=True)
        prepare(self.base, Revision(self.cfg, "demo", self.sha), docs)
        self.pin = dict(repo="demo", workspace=str(self.root), topic="reservation")

    def test_title_beyond_line_pool(self):
        q = self.pin | dict(topic="durable capacity management")
        r = self.invoke("recall", q)
        self.assertEqual(r["recall"][0]["path"], "docs/a.md")
        self.assertIn("Ownership", r["recall"][0]["heading"])
        self.assertFalse(
            self.invoke("recall", q | dict(scope="docs/history"))["recall"]
        )
        self.assertFalse(self.invoke("recall", q | dict(scope="worker"))["recall"])

    def test_rule_boundaries_and_budget(self):
        for word in ["reservation", "exclusive", "releases"]:
            row = self.invoke("recall", self.pin | dict(topic=word))["recall"][0]
            self.assertEqual(row["lines"], [4, 6])
            self.assertEqual(row["quote"], self.rule)
        tiny = self.invoke("recall", self.pin | dict(topic="tokenneedle", budget=1024))
        self.assertIn("recall:budget", tiny["gaps"])
        self.assertLessEqual(result_size(tiny), 1024)

    def test_discovery_and_decision(self):
        d = self.invoke(
            "discover",
            self.args
            | dict(question="launch reservation", context=["recall"], budget=2800),
        )
        self.assertEqual(d["context"]["recall"][0]["quote"], self.rule)
        self.assertLessEqual(result_size(d), 2800)
        site = self.discover_site(3)
        c = self.invoke(
            "connect",
            site
            | dict(
                mode="decision",
                needs=["binding", "contract"],
                topic="reservation",
                budget=4096,
            ),
        )
        self.assertEqual(c["recall"][0]["quote"], self.rule)
        self.assertLessEqual(result_size(c), 4096)

    def test_duplicate_titles_do_not_hide_other_candidates(self):
        from experimental.navigator.context_index import passage_match
        import sqlite3
        from contextlib import closing
        from experimental.navigator.context_index import location

        self.setup_repo(
            **{
                "other/b.md": "# Durable capacity management\n## Rules\nSecond contract.\n"
            }
        )
        rev = Revision(self.cfg, "demo", self.sha)
        prepare(self.base, rev, ["docs/a.md", "other/b.md"])
        with closing(sqlite3.connect(location(self.base, rev))) as db:
            terms = {"durable", "capacity", "management"}
            self.assertIsNone(passage_match(db, terms, "", False, 0))
            self.assertEqual(
                passage_match(db, terms, "other/", False, 0)[0][1], "other/b.md"
            )

    def test_wrapped_matches_across_lines(self):
        self.setup_repo(
            **{
                "docs/target.md": "# Guidelines\nThe controller maintains reservations\nthrough restarts and expiry\nuntil the scheduler releases them.\n",
                "docs/noise.md": "# Other\n"
                + "".join(f"- Scheduler expiry event {i}\n" for i in range(30)),
            }
        )
        rev = Revision(self.cfg, "demo", self.sha)
        prepare(self.base, rev, ["docs/target.md", "docs/noise.md"])
        row = self.invoke(
            "recall",
            self.pin | dict(topic="scheduler expiry controller restarts reservations"),
        )["recall"][0]
        self.assertEqual(row["path"], "docs/target.md")
        self.assertEqual(row["lines"], [2, 4])

    def test_list_fence_and_heading_boundaries(self):
        from experimental.navigator.markdown import passages

        lines = "# Outer\n- First\n  continuation\n- Second\n~~~\n# Fake\n~~~\nBack to prose\n## Sub\nText".splitlines()
        self.assertEqual(
            list(passages(lines)),
            [
                (2, 3, ((1, 1),)),
                (4, 4, ((1, 1),)),
                (6, 6, ((1, 1),)),
                (8, 8, ((1, 1),)),
                (10, 10, ((1, 1), (2, 9))),
            ],
        )

    def test_only_discovery_can_offer_a_marked_preview(self):
        from experimental.navigator.context import pack

        row = dict(
            lines=[7, 9],
            quote="x" * 1200
            + ".\nValidate input identity.\nNever retry a partial load.",
        )
        for topic in [None, "validate input identity", "partial load"]:
            data = {"gaps": []}
            pack(data, {"recall": [row]}, 1, 1024, preview_topic=topic)
            self.assertLessEqual(result_size(data), 1024)
            self.assertIn("recall:budget", data["gaps"])
            if topic is None:
                self.assertEqual(data["recall"], [])
            else:
                self.assertIn("recall:partial", data["gaps"])
                preview = data["recall"][0]
                self.assertTrue(preview["partial"])
                line = preview["lines"][0]
                self.assertEqual(preview["lines"], [line, line])
                self.assertEqual(preview["quote"], row["quote"].splitlines()[line - 7])
