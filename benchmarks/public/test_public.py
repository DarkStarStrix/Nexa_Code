"""The public comparison must reject an unverifiable retrieval, not count it as a miss."""

import json
from pathlib import Path
import tempfile
import unittest

from . import fixture, readers
from .__main__ import METHODS, REPEATS, pins, score, summarize


class PublicBenchmarkTest(unittest.TestCase):
    def test_fixture_pin_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp).resolve()
            env = fixture.environment(directory)
            repo, source = fixture.build(directory, env)
            self.assertEqual(env["HOME"], str(directory))
            self.assertNotIn("NEXA_CODE_INDEX_PATH", env)
            self.assertEqual(set(source), set(fixture.FILES))
            cases = json.loads(Path(__file__).with_name("cases.json").read_bytes())
            self.assertEqual(len(cases), 8)
            self.assertEqual(sum(len(pins(c, source)) for c in cases), 32)
            fixture.verify(repo, env)
            (repo / fixture.FILES[0]).write_text("changed")
            with self.assertRaisesRegex(ValueError, "Fixture changed"):
                fixture.verify(repo, env)

    def test_exact_coverage_counts_distinct_pins_once(self):
        source = {"a.py": ["guard", "effect"]}
        required = {("a.py", 1), ("a.py", 2)}
        part = ["a.py", 1, 1, "guard"]
        result = score([part, part], source, required)
        self.assertEqual(result["hits"], 1)
        self.assertTrue(result["all_files"])
        self.assertFalse(score([], source, required)["all_files"])
        self.assertFalse(result["complete"])
        self.assertTrue(
            score([["a.py", 1, 2, "guard\neffect"]], source, required)["complete"]
        )
        for row in (
            ["a.py", 2, 2, "guard"],
            ["b.py", 1, 1, "guard"],
            ["a.py", 1, 3, "guard\neffect"],
            ["a.py", 0, 1, "guard"],
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                score([row], source, required)

    def test_generated_pattern_is_only_question_words(self):
        self.assertEqual(
            readers.question_pattern("Why lock? LOCK, -file.* a path_2"),
            "lock|file|path_2",
        )
        with self.assertRaises(ValueError):
            readers.question_pattern("a + b?")

    def test_mcp_requires_pinned_prepared_content(self):
        page = dict(state="ready", repo="demo", sha=fixture.SHA, scope="", items=[])
        for changes in (
            {"sha": "0" * 40},
            {"repo": "other"},
            {"scope": "other"},
            {"resume": "wait"},
            {"state": "failed"},
            {"meta": "x" * readers.CAP},
        ):
            with self.assertRaises(ValueError):
                readers.mcp_rows(dict(structuredContent={**page, **changes}))

    def test_grep_whole_records_and_context(self):
        text = b"a.py:1:if flag:\na.py-2-    change()\n--\n"
        rows, size, capped = readers.grep_rows(
            text + b"a.py:4:" + b"x" * readers.CAP + b"\n", "grep"
        )
        self.assertEqual(
            rows, [("a.py", 1, 1, "if flag:"), ("a.py", 2, 2, "    change()")]
        )
        self.assertEqual(size, len(text))
        self.assertTrue(capped)
        full, _, clipped = readers.grep_rows(text, "grep", cap=len(text))
        self.assertEqual(rows, full)
        self.assertFalse(clipped)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            readers.grep_rows(b"a.py:1:partial", "grep")
        with self.assertRaisesRegex(ValueError, "revision"):
            readers.grep_rows(b"branch:a.py:1:guard\n", "git_grep")
        with self.assertRaisesRegex(ValueError, "record"):
            readers.grep_rows(b"not a grep record\n", "grep")

    def test_summary_excludes_warmup_and_repeated_hits(self):
        observations = [
            dict(
                methods={
                    m: dict(
                        result=dict(hits=3, all_files=True, complete=True, bytes=300),
                        times_ms=[1, 2, 10],
                    )
                    for m in METHODS
                }
            )
        ]
        summary = summarize(observations, "nexa_code")
        self.assertEqual(summary["calls"], REPEATS)
        self.assertEqual(summary["hits"], 3)
        self.assertEqual(summary["complete"], 1)
        self.assertEqual(summary["median_ms"], 2)
        self.assertEqual(summary["p95_ms"], 10)
