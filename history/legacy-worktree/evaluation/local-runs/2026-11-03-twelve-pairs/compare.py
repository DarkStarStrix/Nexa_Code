import json,subprocess,sys,os,time,random,statistics,math,hashlib,select
from pathlib import Path
from functools import lru_cache
base=Path('/Users/allanmurimiwandia/lab-memory-mcp'); trial=Path.cwd(); repo=Path('/Users/allanmurimiwandia/Nexa_compute')
data=json.loads((base/'evaluation/local-runs/2026-11-03-whole-repo/frozen.json').read_text());sha=data['sha'];cases=data['cases'];old=json.loads((base/'evaluation/stress_v1.json').read_text())
for c in old['cases']:
 cases.append(dict(id='old-'+c['id'],question=c['q'],scope=c['scope'],kind=c['kind'],gold=c['gold']))
servers={name:subprocess.Popen([sys.executable,'-c','from nexa_code.cli import serve;serve()'],cwd=path,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',NEXA_CODE_HALO='0'),stdin=subprocess.PIPE,stdout=subprocess.PIPE) for name,path in [('old',Path(os.environ.get('NEXA_BASE_ENGINE',base))),('new',trial)]}
def rpc(p,method,params):
 p.stdin.write((json.dumps(dict(id=1,jsonrpc='2.0',method=method,params=params))+'\n').encode());p.stdin.flush();assert select.select([p.stdout],[],[],15)[0];r=json.loads(p.stdout.readline())['result'];assert not r.get('isError'),r;return r
@lru_cache(None)
def source(path):
 oid=subprocess.check_output(['git','rev-parse',sha+':'+path],cwd=repo,text=True).strip()
 return oid,subprocess.check_output(['git','cat-file','blob',oid],cwd=repo)
for p in servers.values(): assert rpc(p,'initialize',{})['serverInfo']['name']=='Nexa_Code'
with open('comparison.jsonl','x') as out:
 for k in range(4):
  shuffled=cases.copy();random.Random(k+130).shuffle(shuffled)
  for n,c in enumerate(shuffled):
   for arm in (['old','new'] if (n+k)%2 else ['new','old']):
    args=dict(repo='nexa',sha=sha,scope=c['scope'],question=c['question'])
    t=time.perf_counter();r=rpc(servers[arm],'tools/call',dict(name='evidence_workflow',arguments=args))['structuredContent'];ms=(time.perf_counter()-t)*1000
    assert (r['repo'],r['sha'],r['scope'])==('nexa',sha,c['scope'])
    for h in r['excerpts']:
     assert not c['scope'] or h['path'].startswith(c['scope']+'/')
     oid,raw=source(h['path']);assert oid==h['blob']
     lo,hi=h['start_line']-1,h['end_line']
     if 'encoding' in h: assert b''.join(raw.splitlines(True)[lo:hi])==h['text'].encode(h['encoding'])
     else:
      cut=b'\n'.join(raw.split(b'\n')[lo:hi]);assert any(cut==h['text'].encode(enc,errors='replace') for enc in ['utf8','latin1'])
    hit=[g['role'] for g in c['gold'] if any(h['path']==g['path'] and h['blob']==g['blob'] and h['start_line']<=g['line']<=h['end_line'] for h in r['excerpts'][:2])]
    out.write(json.dumps(dict(id=c['id'],kind=c['kind'],round=k,arm=arm,ms=ms,hit=hit,status=r['status'],empty=not r['excerpts'],input=args,output=r))+'\n');out.flush()
  print('round',k,flush=True)
for p in servers.values():p.stdin.close();p.wait()
