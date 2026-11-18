"""Fresh-process protocol verification; separate from the already-running chat."""
import importlib.metadata,importlib.util,json,subprocess
from pathlib import Path
import nexa_code.source_search

root=Path('/Users/allanmurimiwandia/nexa-code');directory=Path(__file__).parent
questions=['How does checkpoint restoration work?','Where are checkpoint files saved atomically?','Where is HostInventory defined?','Which test proves restoration always succeeds for every incompatible checkpoint?']
requests=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-11-25'}},{'jsonrpc':'2.0','method':'notifications/initialized'},{'jsonrpc':'2.0','id':2,'method':'tools/list'}]
requests += [{'jsonrpc':'2.0','id':i+3,'method':'tools/call','params':{'name':'read_evidence','arguments':{'question':question}}} for i,question in enumerate(questions)]
process=subprocess.run([str(root/'.venv/bin/nexa-code-mcp')],input=''.join(json.dumps(r)+'\n' for r in requests),capture_output=True,text=True,check=True,timeout=120,cwd='/tmp')
responses=[json.loads(line) for line in process.stdout.splitlines()]
assert len(responses)==6
assert responses[0]['result']['serverInfo']['version']=='0.4.1'
assert [t['name'] for t in responses[1]['result']['tools']]==['read_evidence']
assert responses[1]['result']['tools'][0]['inputSchema']['required']==['question']
results=[r['result']['structuredContent'] for r in responses[2:]]
assert all(r['server_version']=='0.4.1' for r in results)
assert [r['status'] for r in results]==['source_evidence','source_evidence','definition','insufficient_evidence']
assert any(h['symbol'].endswith('resume_from_checkpoint') or h['symbol']=='restore_training_checkpoint' for h in results[0]['excerpts'])
assert not any(h['symbol'].split('.')[-1] in ('save_checkpoint','checkpoint') for h in results[0]['excerpts'])
h=next(h for h in results[0]['excerpts'] if h['symbol']=='restore_training_checkpoint')
assert (h['start_line'],h['end_line'])==(371,496)
assert h['context_truncated'] is False
for text in ['strategy.restore(optimizer, state["optimizer"])','_restore_rng(context','mode="exact"','checkpoint model layout differs']:
 assert text in h['text'], text
assert any(h['symbol']=='save_checkpoint' for h in results[1]['excerpts'])
assert results[3]['excerpts']==[]
assert importlib.util.find_spec('lab_memory_mcp') is None
assert importlib.util.find_spec('nexa_code.restoration') is None
receipt={'version':importlib.metadata.version('nexa-code'),'module_path':nexa_code.source_search.__file__,'advertised_tools':['read_evidence'],'required_arguments':['question'],'fresh_process_protocol_passed':True,'old_template_module_removed':True,'lab_memory_mcp_installed':False,'calls':[{'arguments':{'question':q},'result':r} for q,r in zip(questions,results)]}
(directory/'deployment-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps({'version':receipt['version'],'tools':receipt['advertised_tools'],'statuses':[r['status'] for r in results],'restore_symbols':[h['symbol'] for h in results[0]['excerpts']],'module':receipt['module_path']},indent=2))
