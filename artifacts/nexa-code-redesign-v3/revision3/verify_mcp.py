import json,os,subprocess
from pathlib import Path
root=Path(__file__).parent;env=dict(os.environ,PYTHONPATH=str(root/'candidate-source'))
queries=[{'question':'How does checkpoint restoration work?'},{'question':'Find test source for BatchPlan sample partitioning.','scope':'tests/training'},{'question':'Find both restore_catalog implementation and test source for invalid records.','repo':'fixture','scope':'catalog'},{'question':'Which test proves all archive restoration always succeeds?','repo':'fixture','scope':'catalog'},{'question':'Find code for catalog saving rather than restoration.','repo':'fixture','scope':'catalog'}]
requests=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-11-25'}},{'jsonrpc':'2.0','id':2,'method':'tools/list'}]+[{'jsonrpc':'2.0','id':i+3,'method':'tools/call','params':{'name':'read_evidence','arguments':q}} for i,q in enumerate(queries)]
r=subprocess.run(['python3',str(root/'mcp_smoke.py')],input=''.join(json.dumps(x)+'\n' for x in requests),env=env,capture_output=True,text=True,check=True,timeout=120);responses=[json.loads(x) for x in r.stdout.splitlines()];assert [x['name'] for x in responses[1]['result']['tools']]==['read_evidence'];assert responses[1]['result']['tools'][0]['inputSchema']['required']==['question'];calls=[x['result']['structuredContent'] for x in responses[2:]]
assert calls[0]['server_version']=='0.5.3';assert calls[0]['status']=='source_evidence'
assert calls[1]['status']=='source_evidence' and any(h['role']=='test' for h in calls[1]['excerpts'])
assert calls[2]['status']=='source_evidence' and {h['role'] for h in calls[2]['excerpts']}=={'implementation','test'}
assert calls[3]['status']=='insufficient_evidence' and calls[3]['excerpts']==[]
assert not any(h['symbol']=='restore_catalog' for h in calls[4]['excerpts'])
assert all(not c.get('test_relationship_verified',False) for c in calls)
(root/'mcp-verification.json').write_text(json.dumps({'tool_count':1,'required':['question'],'responses':responses},indent=2)+'\n');print([(x['status'],x.get('search_intent'),x.get('server_version')) for x in calls])
