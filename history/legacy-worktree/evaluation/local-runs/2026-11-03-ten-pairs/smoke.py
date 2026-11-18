import json, subprocess
from pathlib import Path
base=Path('/Users/allanmurimiwandia/lab-memory-mcp')
frozen=json.loads((base/'evaluation/local-runs/2026-11-03-whole-repo/frozen.json').read_text())
p=subprocess.Popen([base/'.venv/bin/nexa-code-mcp'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,cwd='/private/tmp')
def rpc(i,method,params):
    p.stdin.write((json.dumps(dict(jsonrpc='2.0',id=i,method=method,params=params))+'\n').encode());p.stdin.flush()
    v=json.loads(p.stdout.readline())['result'];assert not v.get('isError'),v
    return v
try:
    assert rpc(1,'initialize',{})['serverInfo']['name']=='Nexa_Code'
    for c in frozen['cases']:
        if c['family']!='unknown-model':continue
        args={'repo':'nexa','sha':frozen['sha'],'question':c['question']}
        r=rpc(2,'tools/call',dict(name='evidence_workflow',arguments=args))['structuredContent']
        assert r['status']=='unlinked_candidates' and r['first']['assertion_match']['kind']=='constructor_diagnostic'
        for g in c['gold']:
            assert any(h['blob']==g['blob'] and h['path']==g['path'] and h['start_line']<=g['line']<=h['end_line'] for h in r['excerpts'][:2])
        print(c['id'],r['status'],[(h['path'],h['start_line'],h['end_line']) for h in r['excerpts'][:2]])
finally:
    p.stdin.close();p.wait(timeout=10)
