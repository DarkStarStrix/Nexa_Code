import json, math, statistics, collections
from pathlib import Path
rows=[json.loads(line) for line in Path('comparison.jsonl').read_text().splitlines()]
stats={}
for suite in ('broad','stress'):
 for arm in ('old','new'):
  subset=[r for r in rows if (r['id'].startswith('old-')==(suite=='stress')) and r['arm']==arm and r['round']>0];unique=[r for r in subset if r['round']==1]
  ms=sorted(r['ms'] for r in subset)
  stats[suite+'-'+arm]=dict(calls=len(ms),median=statistics.median(ms),p95=ms[math.ceil(.95*len(ms))-1],pairs=sum({'implementation','test'}<=set(r['hit']) for r in unique),abstained=sum(r['empty'] for r in unique if r['kind'] in ('absent','outside','unsupported')))
Path('metrics.json').write_text(json.dumps(stats,indent=2)+'\n')
print(stats)
