import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from nexa_code.config import CodeConfig, RegistrySource, load_config
from nexa_code.mcp_server import McpServer
from nexa_code.service import retrieve


class StandaloneTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.git('init', '-q')
        self.git('config', 'core.hooksPath', str(self.root/'no-hooks'))
        (self.repo/'inventory.py').write_text('class HostInventory:\n    cpu_total: int\n')
        (self.repo/'.env.local').write_text('class HiddenCredential:\n    pass\n')
        self.first = self.commit()
        self.config = CodeConfig(sources=[RegistrySource('demo', self.repo)], code_index_path=self.root/'cache.sqlite')
        self.server = McpServer(self.config)

    def git(self, *args):
        return subprocess.check_output(['git', '-c', 'user.name=Fixture', '-c', 'user.email=fixture@invalid', '-c', 'commit.gpgSign=false', *args], cwd=self.repo).decode().strip()

    def commit(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'fixture')
        return self.git('rev-parse', 'HEAD')

    def call(self, args, name='read_evidence'):
        return self.server.handle({'jsonrpc':'2.0', 'id':1, 'method':'tools/call', 'params':{'name':name, 'arguments':args}})

    def test_exactly_one_tool_and_question_only_call_builds_missing_index(self):
        tools = self.server.handle({'jsonrpc':'2.0','id':1,'method':'tools/list'})['result']['tools']
        self.assertEqual([t['name'] for t in tools], ['read_evidence'])
        self.assertEqual(tools[0]['inputSchema']['required'], ['question'])
        self.assertFalse(self.config.code_index_path.exists())
        result = self.call({'question':'Where is HostInventory defined?'})['result']
        self.assertNotIn('isError', result)
        body = result['structuredContent']
        self.assertEqual(body['status'], 'definition')
        self.assertEqual(body['sha'], self.first)
        self.assertEqual(body['excerpts'][0]['path'], 'inventory.py')
        self.assertEqual(body['excerpts'][0]['anchor_line'], 1)
        self.assertIn('class HostInventory:', result['content'][0]['text'])
        self.assertTrue(self.config.code_index_path.exists())

    def test_changed_head_pinned_commit_and_uncommitted_exclusion(self):
        first = retrieve(self.config, 'Where is HostInventory defined?')
        (self.repo/'inventory.py').write_text('class NewInventory:\n    pass\n')
        self.assertEqual(retrieve(self.config, 'Where is HostInventory defined?'), first)
        second = self.commit()
        self.assertEqual(retrieve(self.config, 'Where is NewInventory defined?')['sha'], second)
        self.assertEqual(retrieve(self.config, 'Where is HostInventory defined?', sha=self.first), first)

    def test_absence_ambiguity_exclusions_and_scope(self):
        for question in ('Where is MissingInventory defined?', 'Where is HiddenCredential defined?'):
            result = retrieve(self.config, question)
            self.assertEqual(result['status'], 'insufficient_evidence')
            self.assertEqual(result['excerpts'], [])
        (self.repo/'other').mkdir()
        (self.repo/'other/inventory.py').write_text('class HostInventory:\n    pass\n')
        self.commit()
        self.assertEqual(retrieve(self.config, 'Where is HostInventory defined?')['excerpts'], [])
        scoped = retrieve(self.config, 'Where is HostInventory defined?', scope='other')
        self.assertEqual(scoped['excerpts'][0]['path'], 'other/inventory.py')

    def test_invalid_arguments_and_unavailable_commits_fail(self):
        invalid = [{}, {'question':''}, {'question':True}, {'question':'x','scope':'../'}, {'question':'x','sha':'HEAD'}, {'question':'x','sha':'0'*40}, {'question':'x','repo':'unknown'}, {'question':'x','max_bytes':True}, {'question':'x','scope':None}]
        for args in invalid:
            with self.subTest(args=args):
                self.assertTrue(self.call(args)['result']['isError'])
        for tool in ('search_code','append_note','read_code','find_symbol'):
            self.assertEqual(self.call({'question':'x'},tool)['error']['code'], -32602)
        self.assertEqual(self.call({'question':'x','unknown':1})['error']['code'], -32602)

    def test_repository_selection_and_default(self):
        ambiguous = CodeConfig(sources=[RegistrySource('one',self.repo),RegistrySource('two',self.repo)],code_index_path=self.root/'other.sqlite')
        with self.assertRaisesRegex(ValueError,'Select repo'):
            retrieve(ambiguous,'Where is HostInventory defined?')
        chosen = CodeConfig(sources=ambiguous.sources,default_repo='two',code_index_path=ambiguous.code_index_path)
        self.assertEqual(retrieve(chosen,'Where is HostInventory defined?')['repo'],'two')

    def test_index_failure_is_error_and_no_fallback(self):
        with patch('nexa_code.service.build_index',side_effect=OSError('cache unavailable')):
            response = self.call({'question':'Where is HostInventory defined?'})['result']
        self.assertTrue(response['isError'])
        self.assertIn('cache unavailable',response['content'][0]['text'])
        self.assertNotIn('structuredContent',response)

    def test_stdio_survives_bad_json_and_has_no_lab_imports(self):
        inputs = 'invalid json\n[]\n'+json.dumps({'jsonrpc':'2.0','method':'notifications/initialized'})+'\n'+json.dumps({'jsonrpc':'2.0','id':7,'method':'tools/list'})+'\n'
        output = io.StringIO()
        with patch('sys.stdin',io.StringIO(inputs)),patch('sys.stdout',output):
            self.server.serve_stdio()
        responses = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([r['error']['code'] for r in responses[:2]],[-32700,-32600])
        self.assertEqual(responses[2]['id'],7)
        self.assertFalse(any(n == 'lab_memory_mcp' or n.startswith('lab_memory_mcp.') for n in sys.modules))

    def test_toml_configuration_is_explicit_and_additive(self):
        config = self.root/'config.toml'
        config.write_text(f'default_repo = "demo"\ncode_index_path = "{self.root}/custom.sqlite"\nignore_dirs = ["private"]\n[repositories.demo]\npath = "{self.repo}"\n')
        parsed = load_config(config)
        self.assertEqual(parsed.default_repo,'demo')
        self.assertEqual(parsed.sources[0].path,self.repo)
        self.assertTrue({'.git','private'} <= parsed.ignore_dirs)
        with patch.dict(os.environ,{'NEXA_CODE_CONFIG':str(config)}):
            self.assertEqual(load_config(),parsed)
        for text in ('default_repo = "absent"','code_index_path = "relative"','ignore_dirs = "private"','max_file_bytes = true','unrecognized = true','[repositories.demo]\npath = "relative"'):
            config.write_text(text)
            with self.subTest(text=text),self.assertRaises(ValueError):
                load_config(config)

if __name__ == '__main__':
    unittest.main()
