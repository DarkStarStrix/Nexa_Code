"""The comparison reports retrieval losses and rejects unverifiable inputs."""

from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import compare, fixture, readers


class ComparisonTest(unittest.TestCase):
    def test_losses_include_unpinned_lines_and_keep_case_identity(self):
        cells = {
            "stable": {"result": {"ranges": [["a", 1, 3], ["a", 1, 1]]}},
            "candidate": {"result": {"ranges": [["a", 3, 4], ["b", 1, 1]]}},
        }
        records = [
            {"required": [("a", 1), ("b", 1)], "methods": cells},
            {"required": [("a", 3)], "methods": cells},
        ]
        self.assertEqual(
            compare.changes(records),
            dict(lost_lines=4, gained_lines=4, lost_pins=1, gained_pins=1),
        )
        delta = records[0]["delta"]
        self.assertEqual(delta["lost_lines"], [("a", 1), ("a", 2)])
        self.assertEqual(delta["lost_pins"], [("a", 1)])
        self.assertEqual(delta["gained_pins"], [("b", 1)])
        self.assertEqual(records[1]["delta"]["lost_pins"], [])

    def test_panel_identity_and_pattern_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            panel, patterns = Path(tmp) / "panel", Path(tmp) / "patterns"
            case = dict(id="a", question="Which lock?", pins={"maintenance.py": [235]})
            panel.write_text(json.dumps([case]))
            cases, hashes = compare.load_panel(panel, None)
            self.assertEqual(cases[0]["pattern"], "which|lock")
            self.assertEqual(
                hashes["panel_sha256"], sha256(panel.read_bytes()).hexdigest()
            )
            patterns.write_text('{"a":"custom"}')
            cases, hashes = compare.load_panel(panel, patterns)
            self.assertEqual(cases[0]["pattern"], "custom")
            self.assertEqual(
                hashes["patterns_sha256"], sha256(patterns.read_bytes()).hexdigest()
            )
            patterns.write_text('{"typo":"custom"}')
            with self.assertRaisesRegex(ValueError, "Unknown case"):
                compare.load_panel(panel, patterns)
            panel.write_text(json.dumps([case, case]))
            with self.assertRaisesRegex(ValueError, "Duplicate case"):
                compare.load_panel(panel, None)

    def test_serial_one_request_per_method_misses_are_measured(self):
        case = json.loads(Path(__file__).with_name("cases.json").read_bytes())[0]
        path = "experimental/navigator/maintenance.py"
        calls = []

        def server(method):
            def ask(question):
                self.assertEqual(question, case["question"])
                calls.append(method)
                page = dict(
                    state="partial",
                    repo="demo",
                    sha=fixture.SHA,
                    scope="",
                    items=[],
                    gaps=[],
                    calls_left=7,
                    bytes_left=1000,
                )
                page["bytes_left"] = readers.CAP - len(readers.wire(page))
                return dict(structuredContent=page)

            return ask

        def grep(method, pattern, repo, env, *, files):
            self.assertEqual(pattern, case["pattern"])
            self.assertEqual(files, (path,))
            calls.append(method)
            return b""

        servers = {name: server(name) for name in ("stable", "candidate")}
        with patch.object(readers, "grep_request", grep):
            rows = compare.measure(
                [case], None, {path: ["line"] * 240}, {}, servers, cap=readers.CAP
            )
        order = [*servers, "git_grep", "grep"]
        self.assertEqual(len(calls), 16)
        for i, method in enumerate(order):
            self.assertEqual(calls[i * 4 : i * 4 + 4], order[i:] + order[:i])
            summary = compare.summary(rows, method)
            self.assertEqual(summary["calls"], 3)
            self.assertEqual(summary["complete"], 0)
            self.assertEqual(summary["hits"], 0)
