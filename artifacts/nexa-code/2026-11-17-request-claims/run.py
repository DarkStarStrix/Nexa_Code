from pathlib import Path
import json, math, statistics, sys
ROOT=Path(__file__).parent
prior=ROOT.parent/'2026-11-17-hf-route/run_batch.py'
ns={'__file__':str(prior),'__name__':'claims_benchmark'}
src=prior.read_text().split("run('before',",1)[0].replace("(ROOT/'questions.json').write_text(json.dumps(CASES,indent=2))",'')
exec(compile(src,str(prior),'exec'),ns)
ns['ROOT']=ROOT
CP,CLI=ns['CP'],ns['CLI']
fresh=[
('fresh','Show me the regression that verifies checkpoint bytes remain intact when serialization fails.',CP),
('fresh','Find the assertion checking the previous checkpoint bytes following a failed save.',CP),
('fresh','Identify the test demonstrating unchanged checkpoint contents after serialization failure.',CP),
('fresh','Which regression confirms that a serialization failure leaves the old checkpoint intact?',CP),
('fresh','Point me to the test verifying HF inspection exits with code 2.',CLI),
('fresh','Locate the assertion checking stderr after HF inspection fails.',CLI),
('fresh','Show me the regression demonstrating rejection of unsupported backend inspection.',CLI),
('fresh','Find the test reporting an error message for HF inspection.',CLI),
('boundary','Show the test verifying HF inspection exits with code 2 within 2 seconds.',None),
('boundary','Find the checkpoint regression verifying preservation after disk failure.',None),
('boundary','Locate the test proving HF inspection never fails.',None),
('boundary','Show the checkpoint assertion verifying unchanged bytes after a successful save.',None),
('boundary','Find the test demonstrating HF inspection rejects every backend.',None),
('boundary','Locate the assertion checking HF inspection error messages on Windows.',None),
('boundary','Show the test verifying checkpoint bytes remain intact when serialization fails using compression.',None),
('boundary','Identify the test proving HF inspection exits with code 2 and writes a receipt.',None),
]
if not (ROOT/'fresh-questions.json').exists(): (ROOT/'fresh-questions.json').write_text(json.dumps(fresh,indent=2))
reg=json.loads((ROOT.parent/'2026-11-17-diagnostic-round/questions.json').read_text())
reg+=json.loads((ROOT.parent/'2026-11-17-hf-route/questions.json').read_text())
for filename in ['final-regression-first.json', 'final-regression-second.json', 'independent-after.json']:
    path=ROOT.parent/'2026-11-17-hf-route'/filename
    if path.exists():
        reg += [(row['batch'],row['question'],row['expected']) for row in json.loads(path.read_text())['records']]
reg=list({row[1]:row for row in reg}.values())
label=sys.argv[1]
ns['CASES']=reg if label.startswith('regression') else json.loads((ROOT/'fresh-questions.json').read_text())
command=['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp']
if label.startswith('fresh-before'):
    baseline = """
import importlib.util
import nexa_code.retrieval as retrieval
spec=importlib.util.spec_from_file_location('nexa_code.behavior_relationships_before','/Users/allanmurimiwandia/Documents/ChatGPT/Nexa_Local/artifacts/nexa-code/2026-11-17-request-claims/behavior_relationships.before.py')
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
retrieval.behavior_relationship=m.behavior_relationship
from lab_memory_mcp.mcp_server import McpServer
McpServer(identity='Nexa_Code').serve_stdio()
"""
    command=['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/python','-c',baseline]
ns['run'](label,command)
data=json.loads((ROOT/(label+'.json')).read_text())['records']
t=sorted(r['ms'] for r in data)
print(json.dumps(dict(label=label,answerable=sum(r['expected'] is not None for r in data),pairs=sum(r['complete'] for r in data if r['expected'] is not None),abstentions=sum(r['complete'] for r in data if r['expected'] is None),negative=sum(r['expected'] is None for r in data),p95=t[math.ceil(.95*len(t))-1],median=statistics.median(t),max=max(t))))
