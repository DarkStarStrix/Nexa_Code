"""Verify evidence from the installed entry point outside both repositories."""
from pathlib import Path
from datetime import datetime,timezone
import subprocess,json,select,os
base=Path('/Users/allanmurimiwandia/lab-memory-mcp')
spec=json.loads((base/'evaluation/local-runs/2026-11-03-whole-repo/frozen.json').read_text())
git_root='/Users/allanmurimiwandia/Nexa_compute'
rows=[]
with subprocess.Popen([base/'.venv/bin/nexa-code-mcp'],cwd='/private/tmp',env=dict(os.environ,NEXA_CODE_HALO='0',PYTHONDONTWRITEBYTECODE='1'),stdin=subprocess.PIPE,stdout=subprocess.PIPE) as p:
    def rpc(i,m,params):
        p.stdin.write((json.dumps(dict(jsonrpc='2.0',id=i,method=m,params=params))+'\n').encode());p.stdin.flush()
        if not select.select([p.stdout],[],[],30)[0]:raise TimeoutError(m)
        out=json.loads(p.stdout.readline())['result']
        if out.get('isError'):raise RuntimeError(out)
        return out
    try:
        assert rpc(0,'initialize',{})['serverInfo']['name']=='Nexa_Code'
        assert 'evidence_workflow' in [t['name'] for t in rpc(1,'tools/list',{})['tools']]
        for i,c in enumerate(spec['cases'],2):
            args=dict(repo='nexa',sha=spec['sha'],question=c['question'],scope=c['scope'])
            result=rpc(i,'tools/call',dict(name='evidence_workflow',arguments=args))['structuredContent']
            assert (result['repo'],result['sha'],result['scope'])==('nexa',spec['sha'],c['scope'])
            for h in result['excerpts']:
                assert not c['scope'] or h['path'].startswith(c['scope']+'/')
                oid=subprocess.check_output(['git','rev-parse',spec['sha']+':'+h['path']],cwd=git_root,text=True).strip()
                assert oid==h['blob']
            for g in c['gold']:
                excerpts=result['excerpts'] if g['role']=='documentation' else result['excerpts'][:2]
                assert any(h['blob']==g['blob'] and h['path']==g['path'] and h['start_line']<=g['line']<=h['end_line'] for h in excerpts),c['id']
            rows.append(dict(id=c['id'],status=result['status'],input=args,excerpts=result['excerpts']))
    finally:p.stdin.close();p.wait(timeout=10)
Path('installed.json').write_text(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),cases=rows),indent=2)+'\n')
print('installed stdio verified:',len(rows),'questions')
