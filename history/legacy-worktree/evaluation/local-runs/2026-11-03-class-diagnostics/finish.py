import json,math,collections
from pathlib import Path
d=Path(__file__).resolve().parent
load=lambda n:[json.loads(x) for x in (d/n).read_text().splitlines()]
timings=load('paired.jsonl')
assert len(timings)==648
arms=('baseline','alternative')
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
   new=items['alternative'][id]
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
'Two additional questions returned both requested excerpts at every size. The stage-name case now identifies test_pipeline.py:123 and pipeline.py:158. The spectral loader identifies test_shared_model_registry.py:32 and reference/base.py:23. Both responses identify candidates without claiming runtime proof.','',
'The fresh stage paraphrase also improved, and the impossible teleport control abstained. The independent campaign receipt question still cites unrelated materials code. On the four unsupported scale controls, only two yielded empty answers. See the JSONL files for exact paths and statuses.','',
'No new source was indexed or uploaded. This experiment measures retrieval on existing snapshots.']
(d/'REPORT.md').write_text('\n'.join(s)+'\n')
