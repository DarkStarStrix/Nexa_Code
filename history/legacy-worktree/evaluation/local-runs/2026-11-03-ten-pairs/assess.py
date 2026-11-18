import json, statistics, math, collections
from pathlib import Path
rows=[json.loads(x) for x in Path('comparison.jsonl').read_text().splitlines()]
by={(r['id'],r['round'],r['arm']):r for r in rows}
stats={}
for s in ['broad','stress']:
 keep=[r for r in rows if (r['id'].startswith('old-')==(s=='stress')) and r['round']>0]
 stats[s]={}
 for a in ['old','new']:
  sub=[r for r in keep if r['arm']==a];unique=[r for r in sub if r['round']==1];ts=sorted(r['ms'] for r in sub)
  if not ts:continue
  stats[s][a]={'calls':len(ts),'pairs':sum({'implementation','test'}<=set(r['hit']) for r in unique),'empty_controls':sum(r['empty'] for r in unique if r['kind'] in ('absent','unsupported','outside')),'p50_ms':statistics.median(ts),'p95_ms':ts[math.ceil(.95*len(ts))-1]}
 stats[s]['changed']=[dict(id=r['id'],before=by[r['id'],1,'old']['hit'],after=r['hit']) for r in keep if r['arm']=='new' and r['round']==1 and (r['id'],1,'old') in by and by[r['id'],1,'old']['hit']!=r['hit']]
 stats[s]['lost_anchors']=[r['id'] for r in keep if r['arm']=='new' and set(by.get((r['id'],r['round'],'old'),{}).get('hit',[]))-set(r['hit'])]
Path('metrics.json').write_text(json.dumps(stats,indent=2)+'\n')
print(json.dumps(stats))
