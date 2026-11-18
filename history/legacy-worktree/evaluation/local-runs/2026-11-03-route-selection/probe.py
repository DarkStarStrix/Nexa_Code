from pathlib import Path
import json,sys
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d/sys.argv[1]))
from nexa_code.workflow import evidence_workflow
from nexa_code.evidence import read_evidence
from lab_memory_mcp.config import LabMemoryConfig,RegistrySource
root=Path('/Users/allanmurimiwandia/lab-memory-mcp/evaluation')
cfg=LabMemoryConfig(db_path=d/'scale/index0/unused',sources=[RegistrySource('nexa',d/'scale/repo',kind='repository')])
for manifest in ['real_repo_development_v1.json','real_repo_acceptance_v1.json','real_repo_acceptance_v2.json']:
 spec=json.loads((root/manifest).read_text())
 for c in spec['cases']:
  r=read_evidence(cfg,'nexa',spec['base_sha'],c['q'],c['scope'])
  hits=[g['role'] for g in c['gold'] if any(x['path']==g['path'] and x['start_line']<=g['line']<=x['end_line'] for x in r['excerpts'][:2])]
  print(json.dumps(dict(id=c['id'],hits=hits,status=r['status'],anchors=[(x['path'],x['anchor_line']) for x in r['excerpts']])))
