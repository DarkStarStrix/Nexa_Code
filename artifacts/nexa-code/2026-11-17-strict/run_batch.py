import json
import subprocess
import time
from pathlib import Path

ROOT=Path(__file__).parent
SHA='ba09210c4385a6259c9b23dd65800cacad8029d0'
QUESTIONS=[
'Where is the ResourceBroker class defined in the workflow control plane?',
'Which implementation and regression test prove that a late lease release cannot remove a replacement?',
'Where does the training launcher reject a missing config path before backend selection, and which test exercises it?',
'How does checkpoint saving preserve the old file after serialization fails, and which test reads the preserved bytes?',
'Which geocoder adds GPS coordinates to every uploaded spectrum label?',
'Where is the HostInventory class defined?',
'Where is the TrainingPipeline class defined?',
'Which assertion proves an unknown lease release leaves the current GPU reservation intact?',
'Which test proves missing --config is rejected before get_backend is called?',
'Which checkpoint test proves a failed overwrite leaves the previous weight readable?',
'Which test proves cancellation prevents a stale attempt from publishing artifacts?',
'Which test demonstrates that the launcher sends training secrets to a lunar GPU relay?',
]
(ROOT/'questions.json').write_text(json.dumps(QUESTIONS,indent=2))
p=subprocess.Popen(['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
def call(i,method,params):
    t=time.perf_counter()
    p.stdin.write(json.dumps(dict(jsonrpc='2.0',id=i,method=method,params=params))+'\n');p.stdin.flush()
    result=json.loads(p.stdout.readline())
    return result,round((time.perf_counter()-t)*1000,2)
try:
    init,_=call(1,'initialize',{'protocolVersion':'2024-11-05','capabilities':{},'clientInfo':{'name':'strict-local-check','version':'1'}})
    records=[]
    for i,q in enumerate(QUESTIONS,2):
        result,ms=call(i,'tools/call',{'name':'read_evidence','arguments':{'repo':'nexa','sha':SHA,'question':q,'compact':True,'max_bytes':12000}})
        records.append(dict(question=q,ms=ms,response=result))
        r=result.get('result',{}).get('structuredContent',{})
        print(json.dumps(dict(question=q,ms=ms,status=r.get('status'),excerpts=[(e['path'],e['anchor_line']) for e in r.get('excerpts',[])],error=result.get('error') or result.get('result',{}).get('isError'))),flush=True)
    (ROOT/'results.json').write_text(json.dumps(dict(initialization=init,sha=SHA,records=records),indent=2))
finally:
    p.terminate();p.wait(timeout=10)
