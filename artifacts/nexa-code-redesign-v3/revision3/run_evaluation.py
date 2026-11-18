"""Immutable case replay, complete-context scoring, paired sequential timing."""
import argparse,hashlib,json,math,os,statistics,subprocess,time,sys
from pathlib import Path

def main():
 p=argparse.ArgumentParser();p.add_argument('--split',choices=['regression','acceptance'],required=True);p.add_argument('--label',required=True);args=p.parse_args()
 directory=Path(__file__).parent;frozen=json.loads((directory/'freeze.json').read_text())
 for name,digest in frozen['files'].items():assert hashlib.sha256((directory/name).read_bytes()).hexdigest()==digest
 frozen=json.loads((directory/'cases.json').read_text());cases=[c for c in frozen['cases'] if c['split']==args.split];out=directory/'runs'/args.label/args.split;out.mkdir(parents=True,exist_ok=False)
 workers={};receipts={};logs=[]
 for approach in ['B_previous','B_new']:
  env=dict(os.environ,PYTHONPATH=str(directory.parent.parent/'nexa-code-redesign-v2/candidate-source') if approach=='B_previous' else str(directory/'candidate-source'),OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='2',MKL_NUM_THREADS='2',HF_HOME='/tmp/nexa-redesign/hf-cache')
  stderr=(out/(approach+'-stderr.log')).open('w');logs.append(stderr);begin=time.perf_counter()
  proc=subprocess.Popen([sys.executable,str(directory/'worker.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=stderr,text=True,env=env);ready=json.loads(proc.stdout.readline());assert ready['ready'];ready['startup_ms']=(time.perf_counter()-begin)*1000;receipts[approach]=ready;workers[approach]=proc
 ledger=[];blobs={}
 try:
  for ci,case in enumerate(cases):
   order=['B_previous','B_new'];order=order[ci%2:]+order[:ci%2]
   for approach in order:
    root=Path(frozen['repositories'][case['repo']])
    proc=workers[approach];samples=[];results=[];errors=[]
    for _ in range(3):
     request=dict(question=case['question'],repo=case['repo'],sha=case['sha'],scope=case['scope']);proc.stdin.write(json.dumps(request)+'\n');proc.stdin.flush();r=json.loads(proc.stdout.readline());errors.append(r.get('error'));samples.append(r.get('elapsed_ms'));results.append(r.get('result',{}))
    r=results[0];excerpts=r.get('excerpts',[]);issues=[]
    if any(e is not None for e in errors):issues.extend([e for e in errors if e])
    if any(x!=r for x in results[1:]):issues.append('non-deterministic response')
    if len(json.dumps(r,separators=(',',':')).encode())>8192:issues.append('byte budget exceeded')
    def overlap(h,g):return h['path']==g['path'] and max(h['start_line'],g['start_line'])<=min(h['end_line'],g['end_line'])
    for h in excerpts:
     path=h['path']
     key=(case['repo'],case['sha'],path)
     if key not in blobs:
      raw=subprocess.check_output(['git','show',case['sha']+':'+path],cwd=root);oid=subprocess.check_output(['git','rev-parse',case['sha']+':'+path],cwd=root,text=True).strip();blobs[key]=(raw,oid)
     raw,oid=blobs[key];wanted=b''.join(raw.splitlines(keepends=True)[h['start_line']-1:h['end_line']]);actual=h['text'].encode(h.get('encoding','utf-8'))
     if actual not in (wanted,wanted.removesuffix(b'\n')) or h['blob']!=oid:issues.append('invalid citation: '+path)
     if case['scope'] and not path.startswith(case['scope']+'/'):issues.append('scope escape: '+path)
    forbidden=[g['symbol'] for g in case['forbidden'] if any(overlap(h,g) for h in excerpts)]
    groups=[]
    for group in case['groups']:
     groups.append(any(any(overlap(h,g) and all(s in h['text'] for s in g['required']) for h in excerpts) for g in group))
    passed=(not excerpts and r.get('status')=='insufficient_evidence') if case['kind']=='abstain' else bool(groups) and all(groups) and r.get('status') in ('source_evidence','definition','supported_relationship')
    passed=passed and not forbidden and not issues
    row=dict(id=case['id'],approach=approach,question=case['question'],passed=passed,groups=groups,forbidden=forbidden,issues=issues,first_ms=samples[0],warm_ms=samples[1:],result=r)
    ledger.append(row);(out/(case['id']+'-'+approach+'.json')).write_text(json.dumps(row,indent=2)+'\n')
   print(case['id'],{r['approach']:r['passed'] for r in ledger[-2:]},flush=True)
 finally:
  for proc in workers.values():proc.stdin.close();proc.wait(timeout=30)
  for log in logs:log.close()
 summary={'split':args.split,'label':args.label,'worker_startup':receipts,'approaches':{}}
 for approach in workers:
  rows=[r for r in ledger if r['approach']==approach];times=sorted(t for r in rows for t in r['warm_ms'] if t is not None)
  summary['approaches'][approach]=dict(cases=len(rows),passed=sum(r['passed'] for r in rows),failures=[r['id'] for r in rows if not r['passed']],critical_issues=[{'id':r['id'],'issues':r['issues'],'forbidden':r['forbidden']} for r in rows if r['issues'] or r['forbidden']],warm_p50_ms=statistics.median(times),warm_p95_ms=times[math.ceil(.95*len(times))-1],first_request_ms=[r['first_ms'] for r in rows])
 (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
