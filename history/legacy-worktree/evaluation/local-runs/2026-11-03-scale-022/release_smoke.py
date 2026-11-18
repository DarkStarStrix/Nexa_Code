import subprocess,json,sys
from pathlib import Path
root=Path(sys.argv[1]).resolve()
sha='0671b821283ee2303c9cfcb250e1c27a05a61495'
q='Which guard catches a second observation with the same ID inside an evaluation bundle, and where is the duplicate constructed?'
for cli in ('nexa-code','lab-memory'):
 subprocess.run([root/cli,'--help'],cwd='/private/tmp',stdout=subprocess.DEVNULL,check=True)
for binary,identity in [('nexa-code-mcp','Nexa_Code'),('lab-memory-mcp','lab-memory')]:
 with subprocess.Popen([root/binary],cwd='/private/tmp',stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
  def rpc(method,params):
   proc.stdin.write(json.dumps(dict(jsonrpc='2.0',id=1,method=method,params=params))+'\n');proc.stdin.flush()
   result=json.loads(proc.stdout.readline())['result'];assert not result.get('isError'),result;return result
  try:
   info=rpc('initialize',{})['serverInfo'];name=info['name'];assert (name,info['version'])==(identity,'0.2.2'),info
   assert 'read_evidence' in {t['name'] for t in rpc('tools/list',{})['tools']}
   ev=rpc('tools/call',dict(name='read_evidence',arguments=dict(repo='nexa',sha=sha,question=q,compact=True)))['structuredContent']
   assert ev['sha']==sha
   print(name,ev)
   assert [(h['path'],h.get('anchor_line',h.get('line'))) for h in ev['excerpts']]==[('tests/evals/test_protocol_core.py',25),('nexa_evals/core/evidence.py',79)]
  finally:proc.stdin.close()
