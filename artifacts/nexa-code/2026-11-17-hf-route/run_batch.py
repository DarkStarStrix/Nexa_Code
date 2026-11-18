"""Frozen new questions and prior regressions against local MCP stdio."""
import hashlib
import json
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).parent
SHA = 'ba09210c4385a6259c9b23dd65800cacad8029d0'
CP = [('tests/training/test_checkpoint_failure_paths.py',19),('nexa_train/core/training/checkpoint.py',26)]
CLI = [('tests/training/test_unsloth_preview.py',94),('nexa_train/launcher.py',90)]
CASES = [
 ('regression','Which test confirms an HF inspection error exits with code 2?',CLI),
 ('regression','How does checkpoint saving preserve the old file after serialization fails, and which test reads the preserved bytes?',CP),
 ('regression','Which test proves the launcher rejects unsupported backend inspection and checks the error message?',CLI),
 ('fresh','Which test checks the HF inspection error message?',CLI),
 ('fresh','Where does HF inspection reject the backend, and which assertion checks stderr?',CLI),
 ('fresh','Which regression test proves HF inspection fails?',CLI),
 ('fresh','Which test checks that previous checkpoint bytes remain unchanged after serialization fails?',CP),
 ('fresh','Where is the failed checkpoint replacement guarded, and which assertion checks preserved bytes?',CP),
 ('fresh','Where is the HostInventory class defined?', [('nexa_compute/workflows/control_plane.py',155)]),
 ('fresh','Where is the TrainingPipeline class defined?', [('nexa_train/core/pipeline.py',54)]),
 ('fresh','Which test confirms an HF inspection error exits with code 3?',None),
 ('fresh','Which test proves HF inspection and TF inspection both exit with code 2?',None),
 ('fresh','Which checkpoint test proves bytes are preserved after serialization fails using cloud replication?',None),
 ('fresh','Which test proves the launcher rejects a missing config before backend selection?',None),
 ('fresh','Which test proves an HF inspection error uploads a receipt to a lunar server?',None),
]
# Freeze ground truth anchors before running either candidate.
(ROOT/'questions.json').write_text(json.dumps(CASES,indent=2))
BASELINE = '''
import importlib.util
import nexa_code.retrieval as retrieval
spec=importlib.util.spec_from_file_location('nexa_code.behavior_relationships_before','/tmp/nexa-hf-route/behavior_relationships.before.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
retrieval.behavior_relationship=module.behavior_relationship
from lab_memory_mcp.mcp_server import McpServer
McpServer(identity='Nexa_Code').serve_stdio()
'''


def run(label, command):
    process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    def call(number,method,params):
        started=time.perf_counter()
        process.stdin.write(json.dumps(dict(jsonrpc='2.0',id=number,method=method,params=params))+'\n')
        process.stdin.flush()
        return json.loads(process.stdout.readline()), (time.perf_counter()-started)*1000
    try:
        initialization,_=call(1,'initialize',dict(protocolVersion='2024-11-05',capabilities={},clientInfo=dict(name='hf-route-check',version='1')))
        discovery,_=call(2,'tools/list',{})
        records=[]
        for number,(batch,question,expected) in enumerate(CASES,3):
            response,ms=call(number,'tools/call',dict(name='read_evidence',arguments=dict(repo='nexa',sha=SHA,question=question,compact=True,max_bytes=12000)))
            result=response.get('result',{}).get('structuredContent',{})
            assert result.get('sha')==SHA,response
            excerpts=result.get('excerpts',[])
            for excerpt in excerpts:
                raw=subprocess.check_output(['git','show',SHA+':'+excerpt['path']],cwd='/Users/allanmurimiwandia/Nexa_compute')
                assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()==excerpt['blob']
                assert b''.join(raw.splitlines(keepends=True)[excerpt['start_line']-1:excerpt['end_line']]).decode()==excerpt['text']
            anchors={(entry['path'],entry['anchor_line']) for entry in excerpts}
            complete=not excerpts if expected is None else all(tuple(span) in anchors for span in expected)
            records.append(dict(batch=batch,question=question,expected=expected,complete=complete,ms=ms,response=response))
            print(label,batch,result.get('status'),round(ms,1),complete,question,flush=True)
        (ROOT/(label+'.json')).write_text(json.dumps(dict(sha=SHA,initialization=initialization,discovery=discovery,records=records),indent=2))
    finally:
        process.terminate()
        process.wait(timeout=10)

run('before',['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/python','-c',BASELINE])
run('after',['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp'])
