"""Small end-to-end stdio timing sample, separate from the 40-case benchmark."""
import json,os,subprocess,time,statistics
from pathlib import Path
out=Path(__file__).parent;rows={}
for approach in ['A','B','C']:
 env=dict(os.environ,PYTHONPATH='/tmp/nexa-redesign/baseline' if approach=='A' else '/tmp/nexa-redesign/candidate',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='2',HF_HOME='/tmp/nexa-redesign/hf-cache')
 start=time.perf_counter();process=subprocess.Popen(['/tmp/nexa-semantic-env/bin/python',str(out/'mcp_experiment.py'),'--approach',approach],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
 def send(request):
  process.stdin.write(json.dumps(request)+'\n');process.stdin.flush();return json.loads(process.stdout.readline())
 initialized=send({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-11-25'}});startup=(time.perf_counter()-start)*1000
 samples=[]
 for qi,q in enumerate(['How does checkpoint restoration work?','Where is HostInventory defined?']):
  timings=[]
  for repeat in range(3):
   begin=time.perf_counter();r=send({'jsonrpc':'2.0','id':qi*3+repeat+2,'method':'tools/call','params':{'name':'read_evidence','arguments':{'question':q}}});timings.append((time.perf_counter()-begin)*1000);assert not r['result'].get('isError')
  samples.append({'question':q,'first_ms':timings[0],'warm_ms':timings[1:],'warm_median_ms':statistics.median(timings[1:])})
 process.stdin.close();process.wait(timeout=30);assert process.returncode==0;rows[approach]={'startup_to_initialize_ms':startup,'samples':samples}
(out/'mcp-timings.json').write_text(json.dumps({'method':'Actual MCP request-to-response wall time, two representative questions, two warm repeats each; not a production p95 qualification.','results':rows},indent=2)+'\n');print(json.dumps(rows,indent=2))
