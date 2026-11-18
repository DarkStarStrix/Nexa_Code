from pathlib import Path
import json,statistics,math,subprocess,hashlib,datetime
p=Path(__file__).parent
allrows=[r for i in range(1,4) for r in json.loads((p/f'fresh-{i}.json').read_text())['records']]
old=json.loads((p/'retained.json').read_text())['records']
def stat(rows):
 t=sorted(r['ms'] for r in rows)
 return dict(calls=len(rows),answerable=sum(r['expected'] is not None for r in rows),complete_pairs=sum(r['complete'] for r in rows if r['expected'] is not None),required_abstentions=sum(r['expected'] is None for r in rows),correct_abstentions=sum(r['complete'] for r in rows if r['expected'] is None),errors=sum(bool(r.get('error')) for r in rows),median_ms=statistics.median(t),p95_ms=t[math.ceil(.95*len(t))-1],max_ms=max(t),verified_excerpts=sum(len(r['response']['result'].get('structuredContent',{}).get('excerpts',[])) for r in rows))
s={'fresh':stat(allrows),'retained':stat(old),'per_process':[stat(json.loads((p/f'fresh-{i}.json').read_text())['records']) for i in range(1,4)]}
(p/'summary.json').write_text(json.dumps(s,indent=2))
sha='ba09210c4385a6259c9b23dd65800cacad8029d0';repo='/Users/allanmurimiwandia/Nexa_compute'
evidence={}
for _,q,spans in json.loads((p/'questions.json').read_text()):
 if spans is None:continue
 evidence[q]=[]
 for path,line in spans:
  raw=subprocess.check_output(['git','show',sha+':'+path],cwd=repo)
  lines=raw.decode().splitlines();lo=max(1,line-8);hi=min(len(lines),line+8)
  evidence[q].append(dict(path=path,required_line=line,blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest(),start=lo,end=hi,text='\n'.join(f'{n}: {lines[n-1]}' for n in range(lo,hi+1))))
(p/'ground-truth.json').write_text(json.dumps(dict(sha=sha,questions=evidence),indent=2))
files=[Path('/Users/allanmurimiwandia/lab-memory-mcp/nexa_code')/f for f in ['request_claims.py','behavior_relationships.py','relevance_gate.py','retrieval.py','evidence.py']]
(p/'manifest.json').write_text(json.dumps(dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),sha=sha,source_hashes={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in files}),indent=2))
print(json.dumps(s,indent=2))
