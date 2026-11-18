from pathlib import Path
import json,math,statistics,hashlib,datetime
root=Path(__file__).parent

def summary(names):
 rows=[r for n in names for r in json.loads((root/(n+'.json')).read_text())['records']]
 times=sorted(r['ms'] for r in rows)
 answer=sorted(r['ms'] for r in rows if r['expected'] is not None)
 return dict(calls=len(rows),pairs=sum(r['complete'] for r in rows if r['expected'] is not None),answerable=sum(r['expected'] is not None for r in rows),abstentions=sum(r['complete'] for r in rows if r['expected'] is None),required_abstentions=sum(r['expected'] is None for r in rows),p95_ms=times[math.ceil(.95*len(times))-1],median_ms=statistics.median(times),max_ms=max(times),answerable_p95_ms=answer[math.ceil(.95*len(answer))-1],verified_excerpts=sum(len(r['response']['result']['structuredContent']['excerpts']) for r in rows))
s={'baseline':summary(['fresh-before','fresh-before-2','fresh-before-3']), 'candidate':summary(['fresh-final-1','fresh-final-2','fresh-final-3']), 'regression':summary(['regression-complete'])}
(root/'summary.json').write_text(json.dumps(s,indent=2))
files=[Path('/Users/allanmurimiwandia/lab-memory-mcp')/p for p in ['nexa_code/request_claims.py','nexa_code/behavior_relationships.py','tests/test_request_claims.py']]+[root/'fresh-questions.json',root/'behavior_relationships.before.py']
(root/'manifest.json').write_text(json.dumps({'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sha':'ba09210c4385a6259c9b23dd65800cacad8029d0','files':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}},indent=2))
print(json.dumps(s,indent=2))
