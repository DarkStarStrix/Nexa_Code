from pathlib import Path
import json,sys
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d/sys.argv[1]))
from nexa_code.workflow import evidence_workflow
from nexa_code.evidence import read_evidence
from lab_memory_mcp.config import LabMemoryConfig,RegistrySource
root=Path('/Users/allanmurimiwandia/lab-memory-mcp/evaluation')
cfg=LabMemoryConfig(db_path=d/'scale/index0/unused',sources=[RegistrySource('nexa',d/'scale/repo',kind='repository')])
for manifest in ['real_repo_development_v1.json','real_repo_acceptance_v1.json']:
 spec=json.loads((root/manifest).read_text())
 for c in spec['cases']:
  if c['id'] != 'artifact-adoption': continue
  def trace(frame,event,arg):
   if frame.f_code.co_name=='mutation_candidates' and event=='return':
    for key in ['owners','topic','hits','choices','context','literals','specific','callee']:
     value=frame.f_locals.get(key)
     if key=='hits' and value:value=[(x[0],x[3],x[4]) for x in value]
     if key=='callee' and value:value=(value[0][0],value[0][2].name,value[1:])
     print(key,value)
   return trace
  sys.settrace(trace)
  r=read_evidence(cfg,'nexa',spec['base_sha'],c['q'],c['scope'])
  hits=[g['role'] for g in c['gold'] if any(x['path']==g['path'] and x['start_line']<=g['line']<=x['end_line'] for x in r['excerpts'][:2])]
  print(json.dumps(dict(id=c['id'],hits=hits,status=r['status'],anchors=[(x['path'],x['anchor_line']) for x in r['excerpts']])))
