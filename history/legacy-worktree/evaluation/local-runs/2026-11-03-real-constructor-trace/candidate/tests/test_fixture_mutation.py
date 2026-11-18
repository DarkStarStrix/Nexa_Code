import unittest
from nexa_code.mutation_candidates import mutation_candidates
from test_candidate_selection import SourceFiles


class FixtureMutationTests(unittest.TestCase):
    def test_modified_bytes_reaches_the_expected_guard_without_a_named_owner(self):
        text = ('import pytest\nfrom planner import load\ndef test_artifacts():\n'
                '    path.write_bytes(b"changed")\n'
                '    with pytest.raises(ValueError, match="size changed"):\n        load(path)')
        impl = ('def load(path):\n    if path.size != expected:\n'
                '        raise ValueError("input size changed")\n'
                '    if path.hash != expected:\n        raise ValueError("input hash changed")')
        files = SourceFiles({'test_artifacts.py': text, 'planner.py': impl})
        row = (b'test_artifacts.py', 'blob', 'text', 'test_artifacts', 1, 6, text)
        question = 'Which test modifies input bytes and which guard checks the input size?'
        hit = mutation_candidates(files, [row], question, '"input"', lambda q: [row])
        self.assertEqual((hit[0][4], hit[1][4]), (5, 3))
        wrong = SourceFiles({'test_artifacts.py': text, 'planner.py': impl.replace('size changed','hash changed')})
        self.assertIsNone(mutation_candidates(wrong,[row],question,'"input"',lambda q:[row]))
