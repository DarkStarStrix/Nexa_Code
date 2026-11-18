"""Exercise the actual stdio MCP contract for each local backend."""
import json,os,subprocess,time
from pathlib import Path
out=Path(__file__).parent;all_results={};schemas=[]
for approach in ['A','B','C']:
 env=dict(os.environ,PYTHONPATH='/tmp/nexa-redesign/baseline' if approach=='A' else '/tmp/nexa-redesign/candidate',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='2',HF_HOME='/tmp/nexa-redesign/hf-cache')
 queries=[{'question':'How does checkpoint restoration work?'},{'question':'Which test proves all checkpoint restoration paths are safe against every possible corrupt payload?'},{'question':'Show only checkpoint save_checkpoint atomic persistence code, not restoration.','scope':'nexa_train/core/training'},{'question':'Find ResourceBroker.release implementation.','scope':'nexa_train'}]
 requests=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-11-25'}},{'jsonrpc':'2.0','id':2,'method':'tools/list'}]
 requests += [{'jsonrpc':'2.0','id':i+3,'method':'tools/call','params':{'name':'read_evidence','arguments':query}} for i,query in enumerate(queries)]
 requests += [{'jsonrpc':'2.0','id':9,'method':'tools/call','params':{'name':'other_tool','arguments':{}}}]
 start=time.perf_counter();proc=subprocess.run(['/tmp/nexa-semantic-env/bin/python',str(out/'mcp_experiment.py'),'--approach',approach],input=''.join(json.dumps(r)+'\n' for r in requests),capture_output=True,text=True,env=env,check=True,timeout=120);elapsed=(time.perf_counter()-start)*1000
 results=[json.loads(line) for line in proc.stdout.splitlines()];tools=results[1]['result']['tools'];assert [t['name'] for t in tools]==['read_evidence'];assert tools[0]['inputSchema']['required']==['question'];schemas.append(tools)
 calls=[r['result']['structuredContent'] for r in results[2:6]];assert [r['status'] for r in calls]==['source_evidence','insufficient_evidence','source_evidence','insufficient_evidence'];assert not calls[1]['excerpts'];assert not calls[3]['excerpts'];assert results[-1]['error']['code']==-32602
 recovery=next(h for h in calls[0]['excerpts'] if h['symbol']=='restore_training_checkpoint');assert recovery['context_truncated'] is False and 'strategy.restore(optimizer' in recovery['text']
 all_results[approach]={'total_process_ms_including_startup':elapsed,'server_version':results[0]['result']['serverInfo']['version'],'tools':[t['name'] for t in tools],'calls':calls,'responses':results}
assert schemas[0]==schemas[1]==schemas[2]
(out/'mcp-verification.json').write_text(json.dumps(all_results,indent=2)+'\n');print({k:{'version':r['server_version'],'tools':r['tools'],'statuses':[c['status'] for c in r['calls']]} for k,r in all_results.items()})
