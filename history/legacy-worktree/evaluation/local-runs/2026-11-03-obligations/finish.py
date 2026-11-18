import json,math,collections
from pathlib import Path
d=Path(__file__).resolve().parent
load=lambda n:[json.loads(x) for x in (d/n).read_text().splitlines()]
timings=load('paired.jsonl')
assert len(timings)==648
arms=('baseline','experimental')
summary=[]
for size in (544677,1000000,2000000):
 row={'lines':size}
 for suite in ['scale','large-all']:
  items={}
  for arm in arms:
   values=[v for v in load(arm+'-'+suite+'.jsonl') if v['scale']==size]
   first={r['id']:r for r in values if not r['round']}
   assert len(first)==(27 if suite=='scale' else 76)
   assert all(first[r['id']]['anchors']==r['anchors'] for r in values)
   items[arm]=first
  for id,prior in items['baseline'].items():
   new=items['experimental'][id]
   assert set(prior['hits'])<=set(new['hits']) and not(prior['empty'] and not new['empty']),id
  for arm in arms:
   group=row.setdefault(arm,{})
   for groupname in ('scale',) if suite=='scale' else ('frozen','stress'):
    vs=[r for r in items[arm].values() if groupname=='scale' or r['set']==groupname]
    group[groupname]=sum({'implementation','test'}<=set(r['hits']) for r in vs)
    group[groupname+'_empty']=sum(r['empty'] for r in vs if r['kind'] in ('unsupported','outside','absent'))
   times=sorted(x['ms'] for x in timings if x['arm']==arm and x['scale']==size and x['round'])
   group['p95_ms']=round(times[math.ceil(len(times)*.95)-1],1)
 summary.append(row)
(d/'metrics.json').write_text(json.dumps(summary,indent=2))
print(summary)
s=['# Nexa_Code evidence selection on Nexa_Compute','','The score counts questions whose first two excerpts contain both Git-pinned lines. The frozen whole-repo and stress suites are separate from the 23 scale questions. Synthetic Python files extend the real 544,677-line snapshot at 0671b821283ee2303c9cfcb250e1c27a05a61495. Each arm uses the existing SQLite index. All measurements are local.','','| Eligible lines | Scale pairs (of 23) | Whole repo (of 26) | Stress (of 32) | Warm p95, old → new (ms) |','|---:|---:|---:|---:|---:|']
for row in summary:
 a,b=[row[arm] for arm in arms]
 s.append('| '+' | '.join([str(row['lines'])]+[f'{a[k]} → {b[k]}' for k in ['scale','frozen','stress','p95_ms']])+' |')
s+=['','Timing uses 81 interleaved warm calls per version and size, excluding stdio. Every returned scale excerpt was checked against the selected Git blob. Each size retained every previously matched reference line and empty answer.','',
'The input-size question now returns tests/data/test_data_runtime.py:134 and nexa_compute/data_runtime/planner.py:34 at all sizes. The tool admits mutation-oriented tests even when the initial lexical shortlist does not identify an owner. Matching still requires an expected exception and a matching source diagnostic.','',
'All four unsupported scale controls now yield zero excerpts. A requested action whose object is absent from the selected excerpts fails the evidence check. An affirmative symlink traversal request fails when the selected code explicitly skips symlinks. These are bounded checks, not general semantic verification. The independent campaign receipt miss and the real-repo qualification gaps remain. The acceptance set remains unqueried.','',
'No new source was indexed or uploaded. This experiment measures retrieval on existing snapshots.']
(d/'REPORT.md').write_text('\n'.join(s)+'\n')
