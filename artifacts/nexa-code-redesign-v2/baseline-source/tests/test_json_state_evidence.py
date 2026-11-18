import unittest

from nexa_code.state_candidates import state_candidates
from test_candidate_selection import SourceFiles


class JsonStateEvidenceTests(unittest.TestCase):
    def select(self, content="not-json", exception="json.JSONDecodeError"):
        test = ('from engine.flow.state import TaskState\nfrom engine.flow.run import Runner\n'
                'def test_invalid_manifest_blocks():\n    path.write_text(' + repr(content) + ')\n'
                '    receipt = Runner().advance()\n    assert receipt.state is TaskState.BLOCKED')
        source = ('import json\ndef validate(raw):\n    try:\n        value = json.loads(raw)\n'
                  '    except '+exception+':\n        errors.append("invalid manifest")')
        files = SourceFiles({'tests/test_flow.py': test, 'engine/flow/readiness.py': source})
        row = (b'tests/test_flow.py', 'test', 'text', 'test_invalid_manifest_blocks', 6, 6, test)
        guard = (b'engine/flow/readiness.py', 'guard', 'text', 'validate', 1, 6, source)
        def lookup(query, limit):
            return [row] if 'path : tests' in query else [guard]
        return state_candidates(files, 'Unreadable JSON leaves a dependent task blocked', '"json"', lookup)

    def test_decode_failure_is_paired_with_invalid_fixture_and_blocked_assertion(self):
        pair = self.select()
        self.assertEqual((pair[0][4], pair[1][4]), (6, 6))

    def test_valid_fixture_and_unrelated_handler_do_not_establish_decode_failure(self):
        self.assertIsNone(self.select(content='{"ok": true}'))
        self.assertIsNone(self.select(exception='ValueError'))
