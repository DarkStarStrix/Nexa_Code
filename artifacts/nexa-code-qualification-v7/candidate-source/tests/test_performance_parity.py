"""Challenge the faster sizing/walk path against existing independent outputs."""
import ast
import json
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
import unittest

from nexa_code.navigation import File
from nexa_code import pairing, source_search
import test_source_context


class PerformanceParityTests(unittest.TestCase):
    def file(self, raw, suffix=".py"):
        return File(SimpleNamespace(path="fixture" + suffix, oid="a" * 40), raw)

    def test_exact_json_sizes_across_encodings_and_subintervals(self):
        # A later invalid UTF-8 line changes decoding of the entire citation,
        # including an earlier line that is independently valid UTF-8.
        raw = b"plain\nquotes: \" \\\t\r\nUTF8: \xc3\xa9\nLatin1: \xe9\n\ncontrol: \x01\n"
        source = self.file(raw, ".txt")
        for start, end in ((1, len(source.lines)), (2, 5)):
            fast = source_search.json_window_sizer(source, start, end)
            for lo in range(start, end + 1):
                for hi in range(lo, end + 1):
                    expected = len(json.dumps(source.cite(lo, "implementation", hi)["text"], ensure_ascii=False).encode("utf-8"))
                    self.assertEqual(fast(lo, hi), expected, (lo, hi))

    def test_context_selection_matches_frozen_previous_algorithm(self):
        baseline = Path(__file__).resolve().parents[3] / "nexa-code-qualification-v5/dev-source/nexa_code/source_search.py"
        previous = next(n for n in ast.parse(baseline.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == "window")
        namespace = dict(ast=ast, json=json, local_nodes=pairing.local_nodes,
                         operation_words=source_search.operation_words, dotted=pairing.dotted, words=source_search.words)
        exec(compile(ast.Module(body=[previous], type_ignores=[]), str(baseline), "exec"), namespace)
        for padding in (45, 110, 300):
            body = test_source_context.context_body(padding)
            for encoding in ("utf-8", "latin-1"):
                raw = ("# coding: " + encoding + "\n" + body.replace("missing archive", "missing café archive")).encode(encoding)
                source = self.file(raw)
                node = source.tree.body[0]
                for budget in (1024, 4096, 8192):
                    args = source, node, {"archive"}, {"load"}, budget
                    self.assertEqual(source_search.window(*args), namespace["window"](*args), (padding, encoding, budget))

    def test_cached_walks_preserve_scope_sequences_and_structure(self):
        text = "class Owner:\n    async def read(self):\n        def helper():\n            return 'nested'\n        return self.value\ndef build():\n    return Owner()\n"
        source = self.file(text.encode())
        self.assertEqual(ast.dump(source.tree, include_attributes=True), ast.dump(ast.parse(text), include_attributes=True))
        scopes = [n for n in ast.walk(source.tree) if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))]
        for scope in scopes:
            expected = list(pairing._walk_local(scope))
            self.assertEqual(list(pairing.local_nodes(scope)), expected)
            self.assertEqual(list(pairing.local_nodes(scope)), expected)
        parsed = pairing.parse_source(PurePosixPath("fixture.py"), text)
        self.assertEqual(ast.dump(parsed[1]), ast.dump(source.tree))


if __name__ == "__main__":
    unittest.main()
