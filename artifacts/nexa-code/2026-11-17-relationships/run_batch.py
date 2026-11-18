"""Freeze and compare the same questions through real local MCP stdio."""
import hashlib
import json
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).parent
SHA = 'ba09210c4385a6259c9b23dd65800cacad8029d0'
QUESTIONS = [
    ('replay', 'How does checkpoint saving preserve the old file after serialization fails, and which test reads the preserved bytes?', ('tests/training/test_checkpoint_failure_paths.py', 19), ('nexa_train/core/training/checkpoint.py', 26)),
    ('replay', 'Which test proves the launcher rejects unsupported backend inspection and checks the error message?', ('tests/training/test_unsloth_preview.py', 94), ('nexa_train/launcher.py', 90)),
    ('fresh', 'Which assertion confirms checkpoint bytes remain unchanged when serialization fails, and where is the destination replacement?', ('tests/training/test_checkpoint_failure_paths.py', 19), ('nexa_train/core/training/checkpoint.py', 26)),
    ('fresh', 'Why are previous checkpoint bytes preserved after a failed overwrite?', ('tests/training/test_checkpoint_failure_paths.py', 19), ('nexa_train/core/training/checkpoint.py', 26)),
    ('fresh', 'Where does the launcher reject unsupported backend inspection, and which test checks stderr?', ('tests/training/test_unsloth_preview.py', 94), ('nexa_train/launcher.py', 90)),
    ('fresh', 'Which test confirms an HF inspection error exits with code 2?', ('tests/training/test_unsloth_preview.py', 94), ('nexa_train/launcher.py', 90)),
    ('fresh', 'Where is the ResourceBroker class defined?', ('nexa_compute/workflows/control_plane.py', 187)),
    ('fresh', 'Which checkpoint test proves the previous bytes are preserved after serialization fails using encryption?', None),
    ('fresh', 'Which test proves missing config is rejected before backend selection in the launcher?', None),
    ('fresh', 'Which test proves the launcher accepts unsupported backend inspection?', None),
    ('fresh', 'Which test proves checkpoint bytes are unchanged after a successful overwrite?', None),
    ('fresh', 'Which implementation and test prove a late release cannot remove the replacement lease?', None),
]
# Expected spans and dispositions are fixed before either server runs.
(ROOT / 'questions.json').write_text(json.dumps(QUESTIONS, indent=2))
BASELINE = '''
import importlib.util
import sys
import nexa_code
for name in ('retrieval', 'evidence'):
    spec = importlib.util.spec_from_file_location('nexa_code.'+name, '/tmp/nexa-proven-relationships/'+name+'.before.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules['nexa_code.'+name] = module
    spec.loader.exec_module(module)
from nexa_code.tools import OPERATIONS
OPERATIONS['read_evidence'] = sys.modules['nexa_code.evidence'].read_evidence
from lab_memory_mcp.mcp_server import McpServer
McpServer(identity='Nexa_Code').serve_stdio()
'''


def run(label, command):
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True)
    def call(number, method, params):
        start = time.perf_counter()
        process.stdin.write(json.dumps(dict(jsonrpc='2.0', id=number, method=method, params=params))+'\n')
        process.stdin.flush()
        response = json.loads(process.stdout.readline())
        return response, (time.perf_counter()-start)*1000
    try:
        initialize, _ = call(1, 'initialize', dict(protocolVersion='2024-11-05', capabilities={}, clientInfo=dict(name='relationship-check',version='1')))
        discovery, _ = call(2, 'tools/list', {})
        records = []
        for i, (batch, question, *expected) in enumerate(QUESTIONS, 3):
            response, elapsed = call(i, 'tools/call', dict(name='read_evidence', arguments=dict(repo='nexa',sha=SHA,question=question,compact=True,max_bytes=12000)))
            result = response.get('result', {}).get('structuredContent', {})
            excerpts = result.get('excerpts', [])
            assert result.get('sha') == SHA, response
            for excerpt in excerpts:
                raw = subprocess.check_output(['git','show',SHA+':'+excerpt['path']],cwd='/Users/allanmurimiwandia/Nexa_compute')
                assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest() == excerpt['blob']
                assert b''.join(raw.splitlines(keepends=True)[excerpt['start_line']-1:excerpt['end_line']]).decode() == excerpt['text']
            cited = {(e['path'],e['anchor_line']) for e in excerpts}
            complete = not excerpts if expected == [None] else all(tuple(span) in cited for span in expected)
            records.append(dict(batch=batch,question=question,ms=elapsed,expected=expected,complete=complete,response=response))
            print(label, batch, result.get('status'), round(elapsed,1), complete, sorted(cited), flush=True)
        (ROOT / (label+'.json')).write_text(json.dumps(dict(sha=SHA,initialize=initialize,discovery=discovery,records=records),indent=2))
    finally:
        process.terminate()
        process.wait(timeout=10)

run('before', ['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/python','-c',BASELINE])
run('after', ['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp'])
