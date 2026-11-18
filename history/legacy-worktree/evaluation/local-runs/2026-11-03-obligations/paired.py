"""Measure the same warm local workflow with old and new calls interleaved."""
from pathlib import Path
import subprocess,json,random,sys,math,time,statistics,resource
d=Path(__file__).resolve().parent
if len(sys.argv)>1:
 arm=sys.argv[1];sys.path.insert(0,str(d/arm))
 from nexa_code.workflow import evidence_workflow
 from lab_memory_mcp.config import LabMemoryConfig,RegistrySource
 cfg={s['lines']:(LabMemoryConfig(db_path=d/'scale'/f'index{i}'/'unused',sources=[RegistrySource('nexa',d/'scale/repo',kind='repository')]),s['sha']) for i,s in enumerate(json.load(open(d/'scale/fixture.json')))}
 for line in sys.stdin:
  size,q,scope=json.loads(line);config,sha=cfg[size];start=time.perf_counter()
  result=evidence_workflow(config,'nexa',sha,q,scope=scope);ms=(time.perf_counter()-start)*1000
  print(json.dumps([ms,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,[(h['path'],h['anchor_line']) for h in result['excerpts'][:2]]]),flush=True)
 sys.exit()
root=Path('/Users/allanmurimiwandia/lab-memory-mcp/evaluation/local-runs')
questions={c['id']:(c['question'],c['scope']) for c in json.load(open(root/'2026-11-03-recall-ceiling/heldback.json'))['cases']}
for line in open(root/'2026-11-03-final-build-021/fresh.tsv'):
 q,t,i=line.rstrip().split('\t');questions['adjacent-'+t]=(q,'')
for fname in ['holdout.tsv','independent.tsv']:
 for line in open(d/fname):
  ident,q,*_=line.rstrip().split('\t');questions[ident]=(q,'')
procs={arm:subprocess.Popen([sys.executable,__file__,arm],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) for arm in ('baseline','experimental')}
reference={(arm,r['scale'],r['id']):r['anchors'] for arm in procs for r in map(json.loads,open(d/(arm+'-scale.jsonl'))) if r['round']==1}
try:
 with open(d/'paired.jsonl','w') as f:
  for size in (544677,1000000,2000000):
   for rnd in range(4):
    ids=list(questions);random.Random(330+rnd).shuffle(ids)
    for k,ident in enumerate(ids):
     for arm in (['baseline','experimental'] if (k+rnd)%2 else ['experimental','baseline']):
      p=procs[arm];p.stdin.write(json.dumps([size,*questions[ident]])+'\n');p.stdin.flush()
      ms,rss,anchors=json.loads(p.stdout.readline());assert anchors==reference[arm,size,ident]
      print(json.dumps(dict(id=ident,arm=arm,round=rnd,scale=size,ms=ms,peak_bytes=rss)),file=f,flush=True)
   print('paired',size,flush=True)
finally:
 for p in procs.values():p.stdin.close();p.wait()
