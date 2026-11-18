"""Break the same-path and assertion contracts using isolated Git snapshots."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from nexa_code.config import CodeConfig as LabMemoryConfig, RegistrySource
from nexa_code import build_index, read_evidence


FIXTURES = Path(__file__).parent / 'fixtures' / 'behavior_relationships'
FILES = {
    'checkpoint.txt': 'nexa_train/core/training/checkpoint.py',
    'checkpoint_test.txt': 'tests/training/test_checkpoint.py',
    'launcher.txt': 'nexa_train/launcher.py',
    'launcher_test.txt': 'tests/training/test_launcher.py',
    'package.txt': 'nexa_train/__init__.py',
}
CHECKPOINT = 'Which checkpoint test proves the previous file bytes are preserved after serialization fails?'
LAUNCHER = 'Which test proves the launcher rejects unsupported backend inspection and checks the error message?'


class BehaviorRelationshipTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.git('init', '-q')
        self.git('config', 'core.hooksPath', str(self.root / 'no-hooks'))
        for fixture, relative in FILES.items():
            path = self.repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text((FIXTURES / fixture).read_text())
        self.config = LabMemoryConfig(
            db_path=self.root / 'docs.sqlite',
            sources=[RegistrySource('fixture', self.repo, kind='repository')],
        )

    def git(self, *args):
        return subprocess.check_output(
            ['git', '-c', 'user.name=Fixture', '-c', 'user.email=fixture@invalid',
             '-c', 'commit.gpgSign=false', *args], cwd=self.repo,
        ).decode().strip()

    def query(self, question):
        self.git('add', '.')
        self.git('commit', '-qm', 'fixture')
        sha = self.git('rev-parse', 'HEAD')
        build_index(self.config, 'fixture', sha)
        result = read_evidence(self.config, 'fixture', sha, question)
        self.assertEqual(result['sha'], sha)
        for excerpt in result['excerpts']:
            text = self.git('show', sha + ':' + excerpt['path'])
            expected = '\n'.join(text.splitlines()[excerpt['start_line'] - 1:excerpt['end_line']])
            self.assertEqual(excerpt['text'].rstrip('\n'), expected)
        return result

    def replace(self, fixture, old, new):
        path = self.repo / FILES[fixture]
        source = path.read_text()
        self.assertIn(old, source)
        path.write_text(source.replace(old, new))

    def assert_abstains(self, question):
        result = self.query(question)
        self.assertEqual(result['status'], 'insufficient_evidence')
        self.assertEqual(result['excerpts'], [])

    def test_checkpoint_same_path_assertion_and_staged_replace(self):
        result = self.query(CHECKPOINT)
        self.assertEqual(result['status'], 'supported_relationship')
        self.assertEqual([e['role'] for e in result['excerpts']], ['test', 'implementation'])
        self.assertIn('path.read_bytes() == previous', result['excerpts'][0]['text'])
        self.assertIn('staged.replace(path)', result['excerpts'][1]['text'])

    def test_checkpoint_other_path_abstains(self):
        self.replace('checkpoint_test.txt', 'assert path.read_bytes() == previous', 'assert (tmp_path / "other.pt").read_bytes() == previous')
        self.assert_abstains(CHECKPOINT)

    def test_checkpoint_unrelated_saved_bytes_abstain(self):
        self.replace('checkpoint_test.txt', 'previous = path.read_bytes()', 'previous = (tmp_path / "other.pt").read_bytes()')
        self.assert_abstains(CHECKPOINT)

    def test_checkpoint_direct_destination_write_abstains(self):
        self.replace('checkpoint.txt', 'torch.save(state, handle)', 'torch.save(state, path)')
        self.assert_abstains(CHECKPOINT)

    def test_checkpoint_replacement_before_serialization_abstains(self):
        self.replace('checkpoint.txt', '        with handle:', '        staged.replace(path)\n        with handle:')
        self.assert_abstains(CHECKPOINT)

    def test_checkpoint_nonfailing_payload_abstains(self):
        self.replace('checkpoint_test.txt', 'raise ValueError("serialization failed")', 'return str, ("fine",)')
        self.assert_abstains(CHECKPOINT)

    def test_checkpoint_extra_encryption_claim_abstains(self):
        self.assert_abstains(CHECKPOINT + ' using encryption')

    def test_launcher_call_exit_assertion_and_guard_diagnostic(self):
        result = self.query(LAUNCHER)
        self.assertEqual(result['status'], 'supported_relationship')
        self.assertIn('capsys.readouterr().err', result['excerpts'][0]['text'])
        self.assertIn('parser.error(', result['excerpts'][1]['text'])

    def test_launcher_other_diagnostic_abstains(self):
        self.replace('launcher_test.txt', '"only for Unsloth"', '"unrelated message"')
        self.assert_abstains(LAUNCHER)

    def test_launcher_wrong_exit_assertion_abstains(self):
        self.replace('launcher_test.txt', 'caught.value.code == 2', 'caught.value.code == 0')
        self.assert_abstains(LAUNCHER)

    def test_launcher_unrelated_call_abstains(self):
        self.replace('launcher_test.txt', 'launcher.main(', 'unrelated.main(')
        self.assert_abstains(LAUNCHER)

    def test_launcher_dynamic_package_attribute_abstains(self):
        self.replace('package.txt', 'raise AttributeError(f"module {__name__!r} has no attribute {name!r}")', 'return object()')
        self.assert_abstains(LAUNCHER)

    def test_launcher_missing_config_test_is_unproven(self):
        self.assert_abstains('Which test proves the launcher rejects missing config before backend selection?')

    def test_launcher_extra_remote_execution_claim_abstains(self):
        self.assert_abstains(LAUNCHER + ' on a lunar GPU')

    def test_launcher_negated_claim_abstains(self):
        self.assert_abstains('Which test proves the launcher does not reject unsupported backend inspection?')

    def test_launcher_wrong_exit_code_question_abstains(self):
        self.assert_abstains(LAUNCHER + ' with exit code 99')

    def test_checkpoint_dependency_rebinding_abstains(self):
        self.replace('checkpoint_test.txt', 'class BrokenPayload:', 'torch.save = lambda *args: None\n\nclass BrokenPayload:')
        self.assert_abstains(CHECKPOINT)

    def test_checkpoint_unconditional_preservation_abstains(self):
        self.assert_abstains('Which checkpoint test proves saving always preserves old file bytes?')

    def test_launcher_supported_backend_rejection_abstains(self):
        self.assert_abstains('Which test proves the launcher rejects Unsloth backend inspection?')

    def test_launcher_parser_replacement_abstains(self):
        self.replace('launcher.txt', '    return parser', '    setattr(parser, "error", print)\n    return parser')
        self.assert_abstains(LAUNCHER)

    def test_hf_inspection_paraphrase_keeps_assertion_and_guard(self):
        result = self.query('Which test confirms an HF inspection error exits with code 2?')
        self.assertEqual(result['status'], 'supported_relationship')
        self.assertIn('capsys.readouterr().err', result['excerpts'][0]['text'])
        self.assertIn('parser.error(', result['excerpts'][1]['text'])

    def test_hf_question_with_another_short_backend_abstains(self):
        self.assert_abstains('Which test confirms HF and TF inspection errors exit with code 2?')

    def test_hf_wrong_exit_code_abstains(self):
        self.assert_abstains('Which test confirms an HF inspection error exits with code 99?')

    def test_hf_inspection_without_error_assertion_abstains(self):
        self.replace('launcher_test.txt', 'assert "only for Unsloth" in capsys.readouterr().err', 'assert True')
        self.assert_abstains('Which test confirms an HF inspection error exits with code 2?')

    def test_hf_failure_wording_retains_the_guard(self):
        result = self.query('Which regression test proves HF inspection fails?')
        self.assertEqual(result['status'], 'supported_relationship')

    def test_checkpoint_guarded_wording_retains_the_pair(self):
        result = self.query('Where is the failed checkpoint replacement guarded, and which assertion checks preserved bytes?')
        self.assertEqual(result['status'], 'supported_relationship')

    def test_saved_checkpoint_inflection_keeps_the_pair(self):
        result = self.query('Which assertion checks the saved checkpoint bytes are preserved when serialization fails?')
        self.assertEqual(result['status'], 'supported_relationship')

    def test_lowercase_unsupported_short_backend_abstains(self):
        self.assert_abstains('Which test checks hf tf inspection errors?')
