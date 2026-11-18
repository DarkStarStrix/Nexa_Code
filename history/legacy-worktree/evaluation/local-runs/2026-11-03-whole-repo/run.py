import collections,hashlib,importlib.util,io,json,math,os,platform,random,select,statistics,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path
from lab_memory_mcp.config import LabMemoryConfig,RegistrySource
from nexa_code.repository import Revision
ROOT=Path(__file__).resolve().parent
REPO=Path('/Users/allanmurimiwandia/Nexa_compute')
ENGINE=Path('/Users/allanmurimiwandia/lab-memory-mcp')
spec=json.loads((ROOT/'frozen.json').read_text());sha=spec['sha']
assert hashlib.sha256((ROOT/'frozen.json').read_bytes()).hexdigest()==(ROOT/'frozen.sha256').read_text().split()[0]
module=importlib.util.spec_from_file_location('baseline',ENGINE/'evaluation/stress_replay.py');baseline=importlib.util.module_from_spec(module);module.loader.exec_module(baseline)
revision=Revision(LabMemoryConfig(sources=[RegistrySource('nexa',REPO,kind='repository')]),'nexa',sha)
allowed={e.path:e.oid for e in revision.entries()}
cache={}
def lines(blob):
 if blob not in cache: cache[blob]=list(io.BytesIO(revision.git('cat-file','blob',blob)))
 return cache[blob]
for c in spec['cases']:
 for g in c['gold']:
  assert allowed[g['path']]==g['blob']
  assert lines(g['blob'])[g['line']-1].decode().rstrip('\r\n')==g['text']
identity=dict(utc_started=datetime.now(timezone.utc).isoformat(),repo=str(REPO),sha=sha,engine_sha=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ENGINE,text=True).strip(),engine_status=subprocess.check_output(['git','status','--porcelain'],cwd=ENGINE,text=True),python=sys.version,platform=platform.platform(),files=len(allowed),manifest_sha256=hashlib.sha256((ROOT/'frozen.json').read_bytes()).hexdigest(),rounds='one warm-up and three measured',session='Nexa_Code whole-repo baseline · 2026-11-03')
(ROOT/'identity.json').write_text(json.dumps(identity,indent=2)+'\n')
env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',NEXA_CODE_HALO='1',EVAL_SESSION=identity['session']);env.pop('NEXA_CODE_INDEX_PATH',None)
rows=[]
with (ROOT/'results.jsonl').open('x') as log,(ROOT/'server.stderr').open('w') as stderr,subprocess.Popen([str(REPO/'artifacts/agent-work/halo-live.5N4y3c/launch')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=stderr,env=env) as p:
 def rpc(i,method,params):
  p.stdin.write((json.dumps(dict(jsonrpc='2.0',id=i,method=method,params=params))+'\n').encode());p.stdin.flush()
  if not select.select([p.stdout],[],[],30)[0]: raise TimeoutError('MCP exceeded 30 seconds')
  response=json.loads(p.stdout.readline())
  if 'error' in response: raise RuntimeError(response['error'])
  if response['result'].get('isError'): raise RuntimeError(response['result'])
  return response['result']
 try:
  assert rpc(0,'initialize',{})['serverInfo']['name']=='Nexa_Code'
  assert 'evidence_workflow' in [t['name'] for t in rpc(0,'tools/list',{})['tools']]
  for iteration in range(4):
   cases=spec['cases'].copy();random.Random(1103+iteration).shuffle(cases)
   for n,c in enumerate(cases):
    for arm in (['mcp','git'] if (n+iteration)%2 else ['git','mcp']):
     row=dict(id=c['id'],family=c['family'],kind=c['kind'],round=iteration,arm=arm)
     try:
      args=dict(repo='nexa',sha=sha,question=c['question'],scope=c['scope'],max_bytes=8192)
      start=time.perf_counter()
      if arm=='mcp':
       response=rpc(n+1,'tools/call',dict(name='evidence_workflow',arguments=args));result=response['structuredContent']
      else:
       response=None;result=baseline.git_arm(revision,allowed,dict(c,scope=c['scope']))
      row['ms']=(time.perf_counter()-start)*1000
      assert (result['repo'],result['sha'],result['scope'])==('nexa',sha,c['scope'])
      if arm=='mcp': assert len(json.dumps(result,separators=(',',':')).encode())<=8192
      for h in result['excerpts']:
       assert allowed[h['path']]==h['blob']
       assert not c['scope'] or h['path'].startswith(c['scope']+'/')
       assert 1<=h['start_line']<=h['end_line']<=len(lines(h['blob']))
       actual=b''.join(lines(h['blob'])[h['start_line']-1:h['end_line']])
       if 'encoding' in h:
        assert actual==h['text'].encode(h['encoding']),(c['id'],h['path'],'source byte mismatch')
       else:
        raw=revision.git('cat-file','blob',h['blob'])
        navigation_bytes=b'\n'.join(raw.split(b'\n')[h['start_line']-1:h['end_line']])
        try: expected=navigation_bytes.decode('utf-8')
        except UnicodeDecodeError: expected=navigation_bytes.decode('latin-1')
        assert expected==h['text'],(c['id'],h['path'],'navigation source mismatch')
      def found(g,hits): return any(h['path']==g['path'] and h['blob']==g['blob'] and h['start_line']<=g['line']<=h['end_line'] for h in hits)
      top=result['excerpts'][:2];pair=[g for g in c['gold'] if g['role'] in ('implementation','test')]
      row.update(status=result['status'],found=[g['role'] for g in c['gold'] if found(g,result['excerpts'])],first_hit=any(found(g,top[:1]) for g in c['gold']),pair_top_two=bool(pair) and all(found(g,top) for g in pair),complete=bool(c['gold']) and all(found(g,result['excerpts']) for g in c['gold']),empty=not result['excerpts'],result=result,response=response,input=args)
     except Exception as exc: row['error']=repr(exc)
     rows.append(row);log.write(json.dumps(row)+'\n');log.flush()
   print('round',iteration,'complete',flush=True)
 finally:
  p.stdin.close()
  try:p.wait(timeout=10)
  except subprocess.TimeoutExpired:p.kill();p.wait()
measured=[r for r in rows if r['round']>0]
summary={}
for arm in ['mcp','git']:
 rr=[r for r in measured if r['arm']==arm];good=[r for r in rr if 'error' not in r];positives=[r for r in good if r['kind']=='positive'];negative=[r for r in good if r['kind']=='unsupported'];times=sorted(r['ms'] for r in good)
 summary[arm]=dict(calls=len(rr),errors=len(rr)-len(good),median_ms=statistics.median(times),p95_ms=times[math.ceil(.95*len(times))-1],positive_calls=len(positives),first_hit=sum(r['first_hit'] for r in positives),pair_top_two=sum(r['pair_top_two'] for r in positives),all_required=sum(r['complete'] for r in positives),negative_calls=len(negative),empty_controls=sum(r['empty'] for r in negative),negative_statuses=dict(collections.Counter(r['status'] for r in negative)))
summary['cases']=[dict(id=c['id'],group=c['group'],kind=c['kind'],gold_count=len(c['gold']),**{arm:[{k:r[k] for k in ('status','found','pair_top_two','complete','empty') if k in r} for r in rows if r['round']==1 and r['id']==c['id'] and r['arm']==arm][0] for arm in ('mcp','git')}) for c in spec['cases']]
summary['unstable']=[]
for c in spec['cases']:
 for arm in ['mcp','git']:
  signatures={json.dumps(dict(status=r.get('status'),excerpts=[(h['path'],h['start_line'],h['end_line']) for h in r.get('result',{}).get('excerpts',[])]),sort_keys=True) for r in measured if r['id']==c['id'] and r['arm']==arm}
  if len(signatures)>1:summary['unstable'].append([c['id'],arm])
(ROOT/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
identity['utc_completed']=datetime.now(timezone.utc).isoformat();(ROOT/'identity.json').write_text(json.dumps(identity,indent=2)+'\n')
print(json.dumps({k:v for k,v in summary.items() if k!='cases'},indent=2))
