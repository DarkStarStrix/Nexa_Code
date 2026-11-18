import json, math, statistics
from pathlib import Path
d=Path(__file__).parent
allrows=[]
for arm in ['old','new']:
 rows=list(map(json.loads,(d/(arm+'-scale.jsonl')).read_text().splitlines()))
 assert len(rows)==3*3*27
 allrows.extend(dict(r,arm=arm) for r in rows)
data=[]
def complete(r):
 return {'test','implementation'}<=set(r['hits'])
for s in sorted(set(r['scale'] for r in allrows)):
 for arm in ['old','new']:
  bucket=[r for r in allrows if (r['scale'],r['arm'])==(s,arm)]
  cases=[r for r in bucket if r['round']==1]
  for r in cases:
   assert all(x['hits']==r['hits'] and x['anchors']==r['anchors'] and x['status']==r['status'] for x in bucket if x['id']==r['id'])
  times=sorted(r['ms'] for r in bucket if r['round']>0)
  out=dict(scale=s,arm=arm,p50=statistics.median(times),p95=times[math.ceil(.95*len(times))-1],calls=len(times),empty=sum(r['empty'] for r in cases if r['kind']=='unsupported'),pairs=sum(complete(r) for r in cases),byset={},gained=[],lost=[])
  for name in ['transfer','adjacent','development','independent']:
   out['byset'][name]=sum(complete(r) for r in cases if r['set']==name)
  if arm=='new':
   older={r['id']:r for r in allrows if r['scale']==s and r['arm']=='old' and r['round']==1}
   for r in cases:
    old=older[r['id']]
    if complete(r) and not complete(old):out['gained'].append(r['id'])
    if set(old['hits'])-set(r['hits']) or old['empty'] and not r['empty']:out['lost'].append(r['id'])
  data.append(out)
(d/'scale-summary.json').write_text(json.dumps(data,indent=2))
print(json.dumps(data))
