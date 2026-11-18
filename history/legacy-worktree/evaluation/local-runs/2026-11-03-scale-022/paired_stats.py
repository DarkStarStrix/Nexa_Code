import json,math,statistics
from pathlib import Path
d=Path(__file__).parent;rows=list(map(json.loads,(d/'paired.jsonl').read_text().splitlines()))
assert len(rows)==648
summary=json.load(open(d/'scale-summary.json'))
for out in summary:
 arm='old' if out['arm']=='old' else 'mmap'
 r=[x for x in rows if x['arm']==arm and x['scale']==out['scale'] and x['round']]
 times=sorted(x['ms'] for x in r)
 out.update(p50=statistics.median(times),p95=times[math.ceil(len(times)*.95)-1],calls=len(times),peak_mib=max(x['peak_bytes'] for x in r)/2**20)
(d/'scale-summary.json').write_text(json.dumps(summary,indent=2))
print([(x['scale'],x['arm'],round(x['p95'],1),round(x['peak_mib'])) for x in summary])
