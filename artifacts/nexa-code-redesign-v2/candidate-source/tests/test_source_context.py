"""Operation context must include executable work and retain whole statements."""

import ast
import json
import textwrap
import unittest
import test_source_search


def context_body(padding=45):
    return (
        "def recover_archive(target, reader, engine, *, exact=True):\n"
        "    document = reader.read_archive()\n"
        "    if document is None:\n"
        '        raise ValueError("missing archive")\n'
        + "".join(
            f'    field_{i} = document.get("field_{i}")\n' for i in range(padding)
        )
        + "    if exact:\n"
        "        engine.restore(target, document)\n"
        "        target.load_state_dict(document)\n"
        "    else:\n"
        '        raise ValueError("incompatible archive")\n'
        '    return dict(mode="exact", position=document["position"])\n'
    )


class SourceContextTests(unittest.TestCase):
    setUp = test_source_search.SourceSearchTests.setUp
    git = test_source_search.SourceSearchTests.git
    snapshot = test_source_search.SourceSearchTests.snapshot
    query = test_source_search.SourceSearchTests.query

    def test_complete_operation_function_within_budget(self):
        body = context_body()
        self.snapshot({"archive.py": body})
        r = self.query("How does archive recovery work?")
        h = r["excerpts"][0]
        self.assertEqual(h["text"], body.rstrip("\n"))
        self.assertFalse(h["context_truncated"])
        self.assertEqual(h["start_line"], 1)
        self.assertIn("engine.restore(target, document)", h["text"])
        self.assertFalse(r["test_relationship_verified"])

    def test_oversized_operation_keeps_whole_control_block(self):
        body = context_body(500)
        self.snapshot({"archive.py": body})
        r = self.query("How does archive recovery work?", max_bytes=4096)
        self.assertEqual(r["status"], "source_evidence")
        h = r["excerpts"][0]
        self.assertTrue(h["context_truncated"])
        self.assertIn("engine.restore(target, document)", h["text"])
        self.assertIn("if exact:", h["text"])
        self.assertIn('raise ValueError("incompatible archive")', h["text"])
        ast.parse(textwrap.dedent(h["text"]))
        self.assertEqual(
            h["text"], "\n".join(body.splitlines()[h["start_line"] - 1 : h["end_line"]])
        )
        self.assertLessEqual(len(json.dumps(r, separators=(",", ":")).encode()), 4096)

    def test_remaining_budget_preserves_second_relevant_function(self):
        self.snapshot(
            {"a_archive.py": context_body(45), "z_archive.py": context_body(110)}
        )
        r = self.query("How does archive recovery work?")
        self.assertEqual(r["status"], "source_evidence")
        hits = {h["path"]: h for h in r["excerpts"]}
        self.assertEqual(set(hits), {"a_archive.py", "z_archive.py"})
        self.assertFalse(hits["a_archive.py"]["context_truncated"])
        self.assertTrue(hits["z_archive.py"]["context_truncated"])
        self.assertIn("engine.restore(target, document)", hits["z_archive.py"]["text"])
        self.assertLessEqual(len(json.dumps(r, separators=(",", ":")).encode()), 8192)
