import hashlib,json,statistics
from pathlib import Path

def read_rows(name):return [json.loads(l) for l in Path(name).read_text().splitlines()]
def pair(roles):return {'implementation','test'}<=set(roles)
rows=read_rows('comparison.jsonl');hold=read_rows('transfer-release.jsonl')
assert len(rows)==608 and len(hold)==80
metrics=json.loads(Path('metrics.json').read_text())
reference={}
for r in rows:
    k=(r['id'],r['arm'])
    signature=(r['status'],r['hit'],[(h['path'],h['blob'],h['start_line'],h['end_line']) for h in r['output']['excerpts']])
    if k in reference:assert reference[k]==signature,k
    else:reference[k]=signature
    assert len(json.dumps(r['output'],separators=(',',':')).encode())<=r['input'].get('max_bytes',8192)
for r in rows:
    if r['round']==1 and r['kind'] in ('absent','outside','unsupported'):
        assert reference[(r['id'],'old')][0]==reference[(r['id'],'new')][0]
    if r['arm']=='new':
        assert set(reference[(r['id'],'old')][1])<=set(r['hit']),r['id']
counts={}
for version,file in [('old','previous-recall.json'),('new','updated-recall.json')]:
    cases=json.loads(Path(file).read_text())
    assert len(cases)==26
    counts[version]={k:sum(pair(c[k]) for c in cases) for k in ('lexical12','routed12','cited2')}
held={}
for version in ['old','new']:
    held[version]={}
    for kind in ['positive','fresh','unsupported']:
        rr=[r for r in hold if r['round']==1 and r['arm']==version and r['kind']==kind]
        held[version][kind]={'n':len(rr),'pairs':sum(pair(r['hit']) for r in rr),'empty':sum(r['empty'] for r in rr)}
    
spec=json.loads(Path('/Users/allanmurimiwandia/lab-memory-mcp/evaluation/local-runs/2026-11-03-whole-repo/frozen.json').read_text())
doccounts={}
for arm in ['old','new']:
    docs=0
    for c in spec['cases']:
        targets=[g for g in c['gold'] if g['role']=='documentation']
        if not targets:continue
        r=next(x['output'] for x in rows if x['round']==1 and x['arm']==arm and x['id']==c['id'])
        docs+=sum(any(e['role']=='documentation' and e['path']==g['path'] and e['blob']==g['blob'] and e['start_line']<=g['line']<=e['end_line'] for e in r['excerpts']) for g in targets)
    doccounts[arm]=docs
summary={'frozen':metrics,'candidate_recall':counts,'documentation':doccounts,'held_back':held,'rounds':{'comparison':len(rows),'transfer':len(hold)},'heldback_sha256':hashlib.sha256(Path('heldback.json').read_bytes()).hexdigest()}
Path('outcome.json').write_text(json.dumps(summary,indent=2)+'\n')
print(counts,doccounts,held)
