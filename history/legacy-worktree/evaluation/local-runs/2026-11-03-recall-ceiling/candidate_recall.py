"""Report the lexical pool, the routed pool and the returned lines separately."""
import json, re, sys
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
from nexa_code import retrieval
from nexa_code.repository import Revision
from nexa_code.workflow import evidence_workflow
from lab_memory_mcp.config import load_config
engine=Path('/Users/allanmurimiwandia/lab-memory-mcp')
spec=json.loads((engine/'evaluation/local-runs/2026-11-03-whole-repo/frozen.json').read_text())
cfg=load_config()
stage={}
def wrap(name):
    fn=getattr(retrieval,name,None)
    if fn is None:return
    def instrument(*args,**kwargs):
        result=fn(*args,**kwargs)
        if name=='best_evidence_pair':
            stage['entry']=list(args[1][:12])
        elif result[0] is not None:
            stage['entry']=list(result[0])
            stage['route']=result[1]
        return result
    setattr(retrieval,name,instrument)
for name in ['independent_route','shortlist_route','observation_candidates','best_evidence_pair']:wrap(name)
out=[]
for c in spec['cases']:
    if c['kind']!='positive':continue
    stage.clear()
    terms=list(dict.fromkeys(w for w in re.findall(r"[^\W_]+",c['question'].lower()) if w not in retrieval.STOP))
    match=' OR '.join(f'"{w}"' for w in terms)
    rev=Revision(cfg,'nexa',spec['sha'])
    with retrieval.revision_snapshot(rev,c['scope'],8) as (db,p,_):
        allrows,_=retrieval.rank_passages(db,p,match,terms,8)
    result=evidence_workflow(cfg,'nexa',spec['sha'],c['question'],scope=c['scope'])
    pool=stage.get('entry',allrows)[:12]
    def covered(rows):
        return [g['role'] for g in c['gold'] if any(r[0].decode()==g['path'] and r[1]==g['blob'] and r[4]<=g['line']<=min(r[4]+11,r[5]) for r in rows)]
    out.append(dict(id=c['id'],lexical12=covered(allrows[:12]),routed12=covered(pool),route=stage.get('route'),
        cited2=[g['role'] for g in c['gold'] if any(h['path']==g['path'] and h['blob']==g['blob'] and
                   h['start_line']<=g['line']<=h['end_line'] for h in result['excerpts'][:2])],
        documentation=[{'path':h['path'],'line':h['anchor_line']} for h in result['excerpts'] if h['role']=='documentation']))
print(json.dumps(out,indent=2))
