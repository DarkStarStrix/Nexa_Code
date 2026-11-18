from pathlib import Path
import tempfile,json,subprocess,os,select,datetime,hashlib
root=Path('/Users/allanmurimiwandia/lab-memory-mcp');stage=Path('/private/tmp/nexa-fixture-UnzDzb')
spec=json.loads((root/'evaluation/real_repo_acceptance_v1.json').read_text());case=next(c for c in spec['cases'] if c['id']=='science-adoption')
receipts=[]
for binary,identity in [('nexa-code-mcp','Nexa_Code'),('lab-memory-mcp','lab-memory')]:
 with tempfile.TemporaryDirectory() as temp:
  cfg=Path(temp)/'.config/lab-memory-mcp';cfg.mkdir(parents=True)
  (cfg/'config.yml').write_text('db_path: /private/tmp/nexa-quality.lDCGih/scale/index0/unused\n')
  (cfg/'sources.yml').write_text('sources:\n  - name: nexa\n    path: /private/tmp/nexa-quality.lDCGih/scale/repo\n    kind: repository\n')
  (cfg/'nodes.yml').write_text('nodes:\n')
  env=dict(os.environ,HOME=temp,PYTHONDONTWRITEBYTECODE='1');env.pop('PYTHONPATH',None);env.pop('XDG_CONFIG_HOME',None)
  with subprocess.Popen([str(root/'.venv/bin'/binary)],cwd=temp,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as p:
   def rpc(method,params):
    request=dict(jsonrpc='2.0',id=1,method=method,params=params)
    p.stdin.write(json.dumps(request).encode()+b'\n');p.stdin.flush()
    assert select.select([p.stdout],[],[],15)[0], 'MCP timeout'
    result=json.loads(p.stdout.readline());assert 'error' not in result and not result['result'].get('isError'),result
    return request,result
   init=rpc('initialize',{})[1]['result']['serverInfo'];print(binary,init)
   tools=rpc('tools/list',{})[1]['result']['tools'];assert 'read_evidence' in {t['name'] for t in tools}
   req,res=rpc('tools/call',dict(name='read_evidence',arguments=dict(repo='nexa',sha=spec['base_sha'],question=case['q'],compact=True)))
   found=res['result']['structuredContent'];assert found['sha']==spec['base_sha']
   hits=[g['role'] for g in case['gold'] if any(h['path']==g['path'] and h['start_line']<=g['line']<=h['end_line'] for h in found['excerpts'])]
   assert set(hits)=={'test','implementation'},hits
   receipts.append(dict(entry_point=binary,server=init,request=req,response=res,hits=hits))
   p.stdin.close();p.wait(timeout=5);assert p.returncode==0
(stage/'installed-smoke.json').write_text(json.dumps(dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),receipts=receipts),indent=2)+'\n')
print('Both installed entry points returned the pinned test and helper guard.')
