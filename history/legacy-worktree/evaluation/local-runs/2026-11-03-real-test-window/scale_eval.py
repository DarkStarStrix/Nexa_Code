import json,sys,subprocess,time,random
from pathlib import Path
d=Path(__file__).resolve().parent
arm=sys.argv[1];sys.path.insert(0,str(d/arm))
from lab_memory_mcp.config import LabMemoryConfig,RegistrySource
from nexa_code.workflow import evidence_workflow
root=Path('/Users/allanmurimiwandia/lab-memory-mcp')
spec=json.load(open(root/'evaluation/local-runs/2026-11-03-recall-ceiling/heldback.json'))
cases=spec['cases']
for c in cases:c['set']='transfer'
for q,t,i in [x.rstrip().split('\t') for x in open(root/'evaluation/local-runs/2026-11-03-final-build-021/fresh.tsv')]:
 cases.append(dict(id='adjacent-'+t,question=q,kind='positive',set='adjacent',scope='',gold=[dict(path=p,line=int(n),role=role) for role,p,n in [('test','tests/evals/test_protocol_core.py',t),('implementation','nexa_evals/core/evidence.py',i)]]))
for fname,group in [('holdout.tsv','development'),('independent.tsv','independent')]:
 for ident,q,tp,t,ip,i in [x.rstrip().split('\t') for x in open(d/fname)]:
  cases.append(dict(id=ident,question=q,kind='positive',set=group,scope='',gold=[dict(path=p,line=int(n),role=role) for role,p,n in [('test',tp,t),('implementation',ip,i)]]))
fixtures=json.load(open(d/'scale/fixture.json'))
repo=d/'scale/repo'
from functools import lru_cache
@lru_cache(None)
def source(sha,path):
 oid=subprocess.check_output(['git','-C',repo,'rev-parse',sha+':'+path]).decode().strip()
 return oid,subprocess.check_output(['git','-C',repo,'cat-file','blob',oid]).splitlines(keepends=True)
with open(d/(arm+'-scale.jsonl'),'w') as f:
 for j,fixture in enumerate(fixtures[:1]):
  cfg=LabMemoryConfig(db_path=d/'scale'/f'index{j}'/'unused',sources=[RegistrySource('nexa',repo,kind='repository')]);sha=fixture['sha']
  for rnd in range(3):
   order=cases.copy();random.Random(381+rnd).shuffle(order)
   for c in order:
    t=time.perf_counter();r=evidence_workflow(cfg,'nexa',sha,c['question'],scope=c['scope']);elapsed=(time.perf_counter()-t)*1000
    assert r['sha']==sha and r['scope']==c['scope']
    for h in r['excerpts']:
     oid,lines=source(sha,h['path']); assert oid==h['blob'] and (not c['scope'] or h['path'].startswith(c['scope']+'/'))
     raw=b''.join(lines[h['start_line']-1:h['end_line']])
     if 'encoding' in h: assert raw.decode(h['encoding'])==h['text']
     else: assert raw.removesuffix(b'\n').decode('utf-8')==h['text']
    hits=[g['role'] for g in c['gold'] if any(h['path']==g['path'] and h['start_line']<=g['line']<=h['end_line'] for h in r['excerpts'][:2])]
    print(json.dumps(dict(id=c['id'],scale=fixture['lines'],round=rnd,ms=elapsed,set=c['set'],kind=c['kind'],hits=hits,empty=not r['excerpts'],status=r['status'],anchors=[(h['path'],h['anchor_line']) for h in r['excerpts'][:2]])),file=f,flush=True)
  print(arm,fixture['lines'],flush=True)
