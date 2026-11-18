import unittest
from types import SimpleNamespace
from unittest.mock import patch

from nexa_code import evidence

class StrictResponseTests(unittest.TestCase):
    def test_unproven_relationships_abstain_before_reading_blobs(self):
        hit = dict(path='tests/test_owner.py', blob='a'*40, start_line=4)
        impl = dict(path='owner.py', blob='b'*40, start_line=9)
        edge = dict(test_path=hit['path'], target_path=impl['path'], call_line=4)
        cases = [
            {'matches': [dict(hit, static_test_call=edge), dict(impl, static_test_call=edge)]},
            {'matches': [hit, impl], 'assertion_match': {'kind': 'fixture_method', 'test_path': hit['path'], 'assertion_line': 4, 'target_path': impl['path'], 'guard_line': 9, 'observation': 'replacement'}},
            {'matches': [hit, impl], 'fixture_call': {'test_path': hit['path'], 'call_end_line': 4, 'target_path': impl['path'], 'guard_line': 9}},
            {'matches': [hit, impl]},
        ]
        for ranked in cases:
            with self.subTest(ranked=ranked), patch.object(evidence, 'rank_revision', return_value=dict(parser_failures=[], **ranked)):
                result = evidence.read_revision_evidence(SimpleNamespace(repo='repo', sha='c'*40), 'Which regression test proves the owner release preserves a replacement?', '', 8192)
                self.assertEqual(result['status'], 'insufficient_evidence')
                self.assertEqual(result['excerpts'], [])
                self.assertIsNone(result['link'])

class ExactClassTests(unittest.TestCase):
    def test_exact_class_scope_and_ambiguity(self):
        import subprocess
        import tempfile
        from pathlib import Path
        from nexa_code.config import CodeConfig as LabMemoryConfig, RegistrySource
        from nexa_code import build_index, read_evidence
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            repo=root/'repo'
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(['git','-c','user.name=Fixture','-c','user.email=fixture@invalid','-c','commit.gpgSign=false',*args],cwd=repo).decode().strip()
            git('init','-q')
            git('config','core.hooksPath',str(root/'no-hooks'))
            for folder in ('one','two'):
                (repo/folder).mkdir()
                (repo/folder/'owner.py').write_text('class ReservationOwner:\n    pass\n')
            git('add','.')
            git('commit','-qm','fixture')
            sha=git('rev-parse','HEAD')
            config=LabMemoryConfig(db_path=root/'docs.sqlite',sources=[RegistrySource('fixture',repo,kind='repository')])
            build_index(config,'fixture',sha)
            question='Where is the ReservationOwner class defined?'
            ambiguous=read_evidence(config,'fixture',sha,question)
            self.assertEqual(ambiguous['status'],'insufficient_evidence')
            self.assertEqual(ambiguous['excerpts'],[])
            scoped=read_evidence(config,'fixture',sha,question,scope='one')
            self.assertEqual(scoped['status'],'definition')
            self.assertEqual(scoped['sha'],sha)
            self.assertEqual(scoped['excerpts'][0]['path'],'one/owner.py')
            self.assertIn('class ReservationOwner:',scoped['excerpts'][0]['text'])
            absent=read_evidence(config,'fixture',sha,'Where is the InventedOwner class defined?')
            self.assertEqual(absent['excerpts'],[])
