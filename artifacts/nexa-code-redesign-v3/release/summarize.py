import hashlib,json,math,statistics,subprocess
from pathlib import Path
root=Path(__file__).parent;data=json.loads((root/'cases.json').read_text());rows={}
for split in ['regression','acceptance']:
 for p in (root/'runs/final'/split).glob('*-B_*.json'):
  r=json.loads(p.read_text());rows[r['id'],r['approach']]=r
summary={'version':'0.5.4','evaluation':'52-case final corrected replay; 36 original cases plus 16 added formulations. Initial fresh failures retained; no independent blind qualification.','approaches':{},'new_regressions':[],'frozen_files_verified':True,'remaining':[]}
for k in ['B_previous','B_new']:
 rs=[rows[c['id'],k] for c in data['cases']];t=sorted(t for r in rs for t in r['warm_ms']);fresh=[rows[c['id'],k] for c in data['cases'] if c['split']=='acceptance'];ft=sorted(t for r in fresh for t in r['warm_ms']);summary['approaches'][k]={'passed':sum(r['passed'] for r in rs),'total':len(rs),'added_set_passed':sum(r['passed'] for r in fresh),'added_set_total':len(fresh),'warm_p50_ms':statistics.median(t),'warm_p95_ms':t[math.ceil(.95*len(t))-1],'added_set_p95_ms':ft[math.ceil(.95*len(ft))-1],'critical_issues':[r['id'] for r in rs if r['issues'] or r['forbidden']],'failures':[r['id'] for r in rs if not r['passed']]}
summary['new_regressions']=[c['id'] for c in data['cases'] if rows[c['id'],'B_previous']['passed'] and not rows[c['id'],'B_new']['passed']]
summary['remaining']=[{'id':id,'question':rows[id,'B_new']['question'],'status':rows[id,'B_new']['result']['status']} for id in summary['approaches']['B_new']['failures']]
frozen=json.loads((root/'implementation-freeze.json').read_text())
for name,digest in frozen['candidate'].items():assert hashlib.sha256((root/'candidate-source'/name).read_bytes()).hexdigest()==digest,name
for name,digest in frozen['evaluation'].items():assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,name
summary['functional_gates_passed']=summary['approaches']['B_new']['passed']/52>=.9 and summary['approaches']['B_new']['added_set_passed']/16>=.9 and not summary['approaches']['B_new']['critical_issues'] and not summary['new_regressions'];summary['aggregate_latency_gate_passed']=summary['approaches']['B_new']['warm_p95_ms']<=250
# The raw key is retained; record the concrete valid alternative for F05 separately.
r=rows['F05','B_new']['result'];alternative=next(h for h in r['excerpts'] if h['symbol']=='test_checkpoint_tampering_rejects_incomplete_state');assert 'with pytest.raises(ValueError)' in alternative['text'] and 'torch.equal(value, before[key])' in alternative['text']
audit={'case':'F05','frozen_result':'fail, retained','finding':'Incomplete gold alternatives: a returned test checks tampered checkpoint rejection and unchanged model state. It satisfies the user request even though the key selected a different test.','alternative':alternative,'raw_score_not_rewritten':True,'supplemental_score':{'passed':summary['approaches']['B_new']['passed']+1,'total':52},'independent_judge':False};(root/'gold-audit.json').write_text(json.dumps(audit,indent=2)+'\n')
(root/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
