from pathlib import Path
import json
ROOT=Path(__file__).parent
prior=ROOT.parent/'2026-11-17-hf-route/run_batch.py'
ns={'__file__':str(prior),'__name__':'cross_module'}
s=prior.read_text().split("run('before',",1)[0].replace("(ROOT/'questions.json').write_text(json.dumps(CASES,indent=2))",'')
s=s.replace("            assert result.get('sha')==SHA,response", "            if response.get('result',{}).get('isError'):\n                records.append(dict(batch=batch,question=question,expected=expected,complete=False,ms=ms,response=response,error=True))\n                continue\n            assert result.get('sha')==SHA,response")
exec(compile(s,str(prior),'exec'),ns);ns['ROOT']=ROOT
import sys
label=sys.argv[1]
cases=json.loads((ROOT/('fresh-questions.json' if label.startswith('fresh') else 'independent-questions.json' if label.startswith('independent') else 'holdout-questions.json' if label.startswith('holdout') else 'questions.json')).read_text())
if label.startswith('retained'):
 cases=[(r['batch'],r['question'],r['expected']) for r in json.loads((ROOT.parent/'2026-11-17-request-claims/regression-complete.json').read_text())['records']]
command=['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp']

for i in range(1 if label.startswith('retained') else 3):
 ns['CASES']=cases[i:]+cases[:i]
 ns['run'](label+'-'+str(i+1),command)
