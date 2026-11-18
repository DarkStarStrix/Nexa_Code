from pathlib import Path
p=Path('/private/tmp/nexa-fixture-UnzDzb/candidate/tests/test_input_evidence.py')
s=p.read_text()
s+='''
    def test_latest_write_is_selected_and_literal_beats_topic_only(self):
        repeated = ('import pytest\\nfrom restore import adopt\\ndef test_campaign_restore():\\n'
                    '    path.write_bytes(b"original")\\n    path.write_bytes(b"tampered")\\n'
                    '    with pytest.raises(ValueError):\\n        adopt(path)')
        impl = ('def adopt(path):\\n    if path.hash != expected:\\n'
                '        raise ValueError("campaign source data identity mismatch")')
        files = SourceFiles({'test_restore.py': repeated, 'restore.py': impl})
        row = (b'test_restore.py','test','text','test_campaign_restore',4,7,repeated)
        pair = mutation_candidates(files,[row],
            'Which campaign source data identity check rejects an altered file?', '"campaign"',lambda q:[row])
        self.assertIsNotNone(pair)
        self.assertEqual(pair[0][4],5)
        text = ('import pytest\\nfrom store import load\\ndef test_evidence_artifact():\\n'
                '    path.write_text("{}")\\n    other.touch("unexpected")\\n'
                '    with pytest.raises(ValueError):\\n        load(path)')
        impl = 'def load(path):\\n    raise ValueError("unexpected evidence artifact contents")'
        files = SourceFiles({'test_store.py':text,'store.py':impl})
        row = (b'test_store.py','test','text','test_evidence_artifact',4,7,text)
        pair = mutation_candidates(files,[row],
            'Which evidence artifact check rejects an unexpected file?', '"evidence"',lambda q:[row])
        self.assertIsNotNone(pair)
        self.assertEqual(pair[0][4],5)
'''
p.write_text(s)
