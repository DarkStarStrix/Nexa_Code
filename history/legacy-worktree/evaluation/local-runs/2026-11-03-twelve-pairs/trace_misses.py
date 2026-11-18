import json,sys
from pathlib import Path
from lab_memory_mcp.config import load_config
from nexa_code import retrieval
from nexa_code.workflow import evidence_workflow

base=Path('/Users/allanmurimiwandia/lab-memory-mcp/evaluation/local-runs')
s=json.loads((base/'2026-11-03-whole-repo/frozen.json').read_text())
previous={r['id']:r for r in map(json.loads,(base/'2026-11-03-ten-pairs/comparison.jsonl').open()) if r['round']==1 and r['arm']=='new'}
original=retrieval.rank_passages
def capture(*args):
    global rows
    rows,linked=original(*args)
    return rows,linked
retrieval.rank_passages=capture
cfg=load_config()
out=[]
for c in s['cases']:
    if c['kind']!='positive' or {'implementation','test'}<=set(previous[c['id']]['hit']):continue
    r=evidence_workflow(cfg,'nexa',s['sha'],c['question'])
    evidence=[]
    for g in c['gold']:
        rank=next((i for i,h in enumerate(rows,1) if h[0].decode()==g['path'] and h[4]<=g['line']<=h[5]),None)
        first_path=next((i for i,h in enumerate(rows,1) if h[0].decode()==g['path']),None)
        hit=any(h['path']==g['path'] and h['start_line']<=g['line']<=h['end_line'] for h in r['excerpts'][:2])
        evidence.append(dict(role=g['role'],lexical_rank=rank,path_rank=first_path,selected=hit))
    out.append(dict(id=c['id'],gold=evidence,final_status=r['status']))
print(json.dumps(out,indent=2))
