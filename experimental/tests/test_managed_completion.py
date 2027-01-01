"""Supplementary text reads must preserve the committed primary result."""

import os
import unittest
from unittest.mock import patch

from nexa_code.evidence import result_size
from experimental.navigator import managed_read, search
from experimental.navigator.managed import ManagedServer
from experimental.tests import test_connect


class Completion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = cls.fixture = test_connect.Connected()
        cls.addClassCleanup(f.doCleanups)
        f.setUp()
        cls.enterClassContext(
            patch.dict(os.environ, NEXA_CODE_NAVIGATION_ROOT=str(f.base / "nav"))
        )
        f.setup_repo(
            **{
                "pkg/lease.py": (
                    "MAX_AGE = 45\n"
                    + "\n" * 24
                    + "def renew_lease(age):\n"
                    + "    if age < MAX_AGE:\n"
                    + "        return 'renewed'\n"
                    + "".join(f"    age += {i}\n" for i in range(18))
                    + "    return 'expired'\n"
                ),
                "other/lease.py": "MAX_AGE = 99\ndef renew_lease(age): return 'outside'\n",
                "many/handlers.py": "".join(
                    f"def register_event_{i}(event): return event + {i}\n"
                    for i in range(50)
                ),
            }
        )
        (f.root / "pkg/lease.py").write_text("MAX_AGE = 999")

    def setUp(self):
        self.server = ManagedServer(self.fixture.base, self.fixture.cfg, route=True)
        self.addCleanup(self.server.close)

    def read(self, scope, question, **options):
        return self.server.investigate(
            dict(
                repo="demo",
                sha=self.fixture.sha,
                scope=scope,
                question=question,
                context=[],
                **options,
            )
        )

    def test_module_bound_effect_and_original_row_numbers_survive(self):
        for cap in (8192, 16384):
            args = dict(scope="pkg", question="Who can renew lease?", max_bytes=cap)
            with patch.object(managed_read, "_complete"):
                primary = self.read(**args)["items"]
            page = self.read(**args)
            self.assertTrue(primary)
            self.assertEqual(primary, page["items"][: len(primary)])
            self.assertGreater(len(page["items"]), len(primary))
            seen = {}
            for path, a, b, text in page["items"]:
                self.assertEqual(path, "pkg/lease.py")
                lines = text.split("\n")
                self.assertEqual(b - a + 1, len(lines))
                for i, line in enumerate(lines, a):
                    self.assertNotIn(i, seen)
                    seen[i] = line
            self.assertEqual(seen[1], "MAX_AGE = 45")
            self.assertIn("    return 'expired'", seen.values())
            self.assertEqual(result_size(page) + page["bytes_left"], cap)
            self.assertGreaterEqual(page["bytes_left"], 1024)

    def test_saturated_definitions_still_get_one_text_search(self):
        with patch.object(
            search, "ranked_candidates", wraps=search.ranked_candidates
        ) as ranked:
            self.read("many", "Where do handlers register an event?")
            ranked.assert_called_once()
            self.assertEqual(ranked.call_args.args[3], 8)
            ranked.reset_mock()
            self.read("pkg", "How does renew lease handle age?")
            ranked.assert_called_once()
            ranked.reset_mock()
            self.read("pkg", "Read the bound", path="pkg/lease.py", start=1, end=1)
            ranked.assert_not_called()
