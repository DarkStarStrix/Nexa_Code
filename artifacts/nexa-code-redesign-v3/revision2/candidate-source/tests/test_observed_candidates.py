import ast
import unittest
from pathlib import PurePosixPath

from nexa_code.observed_candidates import dependency_span
from nexa_code.mutation_candidates import reported_diagnostics
from nexa_code.pairing import bindings, tokens


class Sources:
    def __init__(self, files):
        self.files = {}
        for path, text in files.items():
            tree = ast.parse(text)
            path = PurePosixPath(path)
            self.files[path] = (str(path), text.splitlines(), tree, *bindings(tree, path))

    def load(self, path):
        return self.files.get(path)


class ObservedCandidateTests(unittest.TestCase):
    def test_returned_key_traces_only_stable_local_values(self):
        text = "def calculate(x):\n    squared = x * x\n    total = squared + 1\n    return {'score': total}"
        fn = ast.parse(text).body[0]
        self.assertEqual(dependency_span(fn, "score", text.splitlines(), tokens("squared score")), (2, 3))
        text = text.replace("    return", "    total = 0\n    return")
        self.assertIsNone(
            dependency_span(ast.parse(text).body[0], "score", text.splitlines(), tokens("squared score"))
        )

    def test_diagnostic_must_flow_to_returned_collection(self):
        path = "tests/test_receipt.py"
        test = "from p.receipt import inspect_receipt\ndef test_missing_marker():\n    result = inspect_receipt()\n    assert any('missing marker' in item for item in result)"
        row = (path.encode(), path, "text", "test_missing_marker", 3, 4, test)
        for var, expected in [("issues", True), ("unrelated", False)]:
            body = f"def inspect_receipt():\n    issues = []\n    unrelated = []\n    {var}.append('missing marker')\n    return issues"
            src = Sources({path: test, "p/receipt.py": body})
            got = reported_diagnostics(
                src, [row], "Which diagnostic reports a missing marker in a receipt?", "", lambda q: [row]
            )
            self.assertEqual(got is not None, expected)


class ParsedSourceTests(unittest.TestCase):
    def test_cache_is_content_and_path_sensitive_with_bounded_storage(self):
        from nexa_code.pairing import ParsedSources

        cache = ParsedSources(byte_limit=4096, entry_limit=4)
        body = "from .worker import run\n"
        one = cache(PurePosixPath("pkg/a.py"), body)
        two = cache(PurePosixPath("other/a.py"), body)
        self.assertNotEqual(one[2], two[2])
        self.assertIs(one, cache(PurePosixPath("pkg/a.py"), body))
        self.assertNotEqual(one[2], cache(PurePosixPath("pkg/a.py"), "from .new import run\n")[2])
        for i in range(8):
            cache(PurePosixPath("v.py"), f"value = {i}\n")
        self.assertLessEqual(cache.bytes, cache.byte_limit)
        self.assertLessEqual(len(cache.entries), cache.entry_limit)
        self.assertEqual(one[2], cache(PurePosixPath("pkg/a.py"), body)[2])
