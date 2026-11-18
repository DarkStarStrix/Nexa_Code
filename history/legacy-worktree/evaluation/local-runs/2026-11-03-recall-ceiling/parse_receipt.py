import json,sys,time,resource
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
from lab_memory_mcp.config import load_config
from nexa_code import pairing
from nexa_code.workflow import evidence_workflow
from functools import lru_cache
engine=Path('/Users/allanmurimiwandia/lab-memory-mcp')
spec=json.loads((engine/'evaluation/stress_v1.json').read_text())
sha=json.loads((engine/'evaluation/local-runs/2026-11-03-whole-repo/frozen.json').read_text())['sha']
orig=pairing.parse_source
data=[]
def metered(path,body):
    t=time.perf_counter();result=orig(path,body);data.append((str(path),len(body),(time.perf_counter()-t)*1000));return result
pairing.parse_source=metered
if hasattr(pairing,'ParsedSources'):pairing.cached_source=pairing.ParsedSources()
else:pairing.cached_source=lru_cache(maxsize=48)(metered)
cfg=load_config()
cases=[c for c in spec['cases'] if c['id'] in ('macro-paraphrase','global-paraphrase','embedding-direct','corrupt-direct')]
for c in cases:evidence_workflow(cfg,'nexa',sha,c['q'],c['scope'])
data.clear()
for c in cases:evidence_workflow(cfg,'nexa',sha,c['q'],c['scope'])
print(json.dumps({'cases':[c['id'] for c in cases],'reparses':len(data),'parse_ms':sum(q[2] for q in data),
 'peak_process_rss_bytes_macos':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'cache_key_bytes':getattr(pairing.cached_source,'bytes',None)}))
