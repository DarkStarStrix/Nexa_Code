import json
import unittest
import test_source_search
from nexa_code.service import retrieve


BODY = '''from dataclasses import dataclass, field

@dataclass(frozen=True)
class Record:
    title: str
    items: tuple
    private_labels: dict = field(default_factory=dict)
    criteria: dict = field(default_factory=dict)
    revision: str = "1"

@dataclass(frozen=True)
class LockedRecord:
    record: Record
    record_id: str

    def adapter_view(self):
        """Expose subject-visible material to acquisition adapters."""
        visible = Record(
            title=self.record.title,
            items=tuple(dict(x) for x in self.record.items),
            revision=self.record.revision,
        )
        return LockedRecord(visible, self.record_id)
'''


class ProjectionContextTests(unittest.TestCase):
    setUp = test_source_search.SourceSearchTests.setUp
    git = test_source_search.SourceSearchTests.git
    snapshot = test_source_search.SourceSearchTests.snapshot

    def query(self, question, **kwargs):
        return retrieve(self.config, question, **kwargs)

    def test_hidden_fields_include_committed_schema_and_defaults(self):
        sha = self.snapshot({'records.py': BODY})
        (self.repo / 'records.py').write_text(BODY.replace('private_labels', 'dirty_secret'))
        for hint in (None, ['LockedRecord.adapter_view']):
            for question in (
                'What does LockedRecord.adapter_view hide from acquisition adapters?',
                'What does LockedRecord.adapter_view expose to acquisition adapters?',
            ):
                with self.subTest(hint=hint, question=question):
                    r = self.query(question, symbols=hint)
                    self.assertEqual(r['status'], 'source_evidence')
                    hits = {h['symbol']: h for h in r['excerpts']}
                    self.assertIn('LockedRecord.adapter_view', hits)
                    self.assertIn('Record', hits)
                    schema = hits['Record']
                    self.assertIn('private_labels: dict = field(default_factory=dict)', schema['text'])
                    self.assertIn('criteria: dict = field(default_factory=dict)', schema['text'])
                    self.assertNotIn('dirty_secret', schema['text'])
                    self.assertEqual(r['sha'], sha)
                    self.assertFalse(r['coverage_complete'])
                    self.assertFalse(r['test_relationship_verified'])
                    self.assertFalse(schema['context_truncated'])

    def test_required_schema_cannot_be_silently_dropped_for_budget(self):
        self.snapshot({'records.py': BODY.replace('    revision: str = "1"',
            '    revision: str = "1"\n' + ''.join(
                f'    hidden_{i}: str = "' + 'x' * 100 + '"\n' for i in range(35)))})
        r = self.query('What does LockedRecord.adapter_view hide from acquisition adapters?',
                       symbols=['LockedRecord.adapter_view'], max_bytes=2048)
        self.assertEqual(r['status'], 'budget_exceeded')
        self.assertEqual(r['excerpts'], [])
        self.assertLessEqual(len(json.dumps(r, separators=(',', ':')).encode()), 2048)

    def test_unrelated_class_and_shadowed_constructor_are_not_dependencies(self):
        for suffix, body in (
            ('ordinary', BODY.replace('visible = Record(', 'visible = other(')),
            ('shadowed', BODY.replace('def adapter_view(self):', 'def adapter_view(self, Record):')),
            ('custom_init', BODY.replace('    title: str', '    def __init__(self, **kwargs): pass\n    title: str')),
            ('rebound', BODY + '\nRecord = replacement\n'),
        ):
            with self.subTest(case=suffix):
                self.snapshot({'records.py': body})
                r = self.query('What does LockedRecord.adapter_view hide from acquisition adapters?',
                               symbols=['LockedRecord.adapter_view'])
                self.assertNotIn('Record', [h.get('symbol') for h in r['excerpts']])

    def test_each_selected_projection_binds_its_own_schema(self):
        second = BODY.replace('from dataclasses import dataclass, field\n', '').replace('LockedRecord', 'LockedOther').replace('Record', 'Other')
        self.snapshot({'records.py': BODY + second})
        r = self.query('What does LockedRecord.adapter_view hide from acquisition adapters?',
                       symbols=['LockedRecord.adapter_view'])
        symbols = [h['symbol'] for h in r['excerpts']]
        self.assertIn('Record', symbols)
        self.assertNotIn('Other', symbols)

    def test_existing_schema_is_not_duplicated(self):
        self.snapshot({'records.py': BODY})
        r = self.query('Show the full Record fields and the adapter view.')
        self.assertEqual(r['status'], 'source_evidence')
        self.assertEqual([h['symbol'] for h in r['excerpts']].count('Record'), 1)

    def test_scope_and_proof_boundaries_are_preserved(self):
        self.snapshot({'private/records.py': BODY, 'public/other.py': 'def other(): return 1\n'})
        r = self.query('What does LockedRecord.adapter_view hide from acquisition adapters?',
                       symbols=['LockedRecord.adapter_view'], scope='public')
        self.assertEqual(r['excerpts'], [])
        r = self.query('Prove that a test verifies LockedRecord.adapter_view hides private labels.',
                       symbols=['LockedRecord.adapter_view'])
        self.assertEqual(r['status'], 'insufficient_evidence')
        self.assertEqual(r['excerpts'], [])


if __name__ == '__main__':
    unittest.main()
