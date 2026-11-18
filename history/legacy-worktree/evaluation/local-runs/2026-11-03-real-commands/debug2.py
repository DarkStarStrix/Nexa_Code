import sys,json,re
from pathlib import Path
p=Path(__file__).resolve().parent;sys.path.insert(0,str(p/sys.argv[1]))
from nexa_code import retrieval as r
from nexa_code.evidence import read_evidence
from lab_memory_mcp.config import LabMemoryConfig,RegistrySource
cfg=LabMemoryConfig(db_path=p/'scale/index0/unused',sources=[RegistrySource('nexa',p/'scale/repo',kind='repository')])
spec=json.loads((p/'real_workflows_v4.json').read_text())
def compact(x):
 if x is None:return None
 if isinstance(x,(list,tuple)):
  if len(x)>=7 and isinstance(x[0],bytes):return [x[0].decode(),x[3],x[4]]
  return [compact(v) for v in x[:12]]
 if isinstance(x,set):return 'set:'+str(len(x))
 if isinstance(x,dict):return x
 return x
for name in ['lexical_pool','independent_route','shortlist_route','observation_candidates','rank_passages','best_evidence_pair','select_assertion','constructor_diagnostic','receiver_assertion','key_assertion','fixture_pair','named_method_pair','branch_result']:
 fn=getattr(r,name)
 def wrap(*args,_fn=fn,_name=name,**kw):
  out=_fn(*args,**kw);print(_name,json.dumps(compact(out)));return out
 setattr(r,name,wrap)
extra=Path('/Users/allanmurimiwandia/lab-memory-mcp/evaluation')
for f in ['local-runs/2026-11-03-recall-ceiling/heldback.json','stress_v1.json','local-runs/2026-11-03-whole-repo/frozen.json']:
 for c in json.loads((extra/f).read_text())['cases']:
  if c['id'] in ['unknown-model','scalar-direct','override-conflict-paraphrase']:
   c['q']=c.get('q',c.get('question'));spec['cases'].append(c)
def debug(frame,event,arg):
 if event == 'line' and frame.f_code.co_name in {'captured_command_options','observation_candidates'}:
  v=frame.f_locals
  if str(v.get('p',v.get('path',''))).endswith('test_resolve_deps.py'):
   print('DEBUG',frame.f_lineno,{k:str(v[k])[:200] for k in ['shared','src','options','patches','target','matches','topic'] if k in v})
 return debug
sys.settrace(debug)
for c in spec['cases']:
 if c['id'] not in sys.argv[2:]:continue
 print('\nCASE',c['id'],c['q'])
 out=read_evidence(cfg,'nexa',spec['base_sha'],c['q'],c['scope'])
 print('RESULT',out['status'],[(h['path'],h['anchor_line']) for h in out['excerpts']])
