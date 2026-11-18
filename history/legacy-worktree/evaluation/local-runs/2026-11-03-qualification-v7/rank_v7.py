from pathlib import Path
import sys,json
p=Path(Path('/private/tmp/nexa-real-qualification-v7-current').read_text());sys.path.insert(0,str(p/'candidate'))
from nexa_code import retrieval as r
from nexa_code.evidence import read_evidence
from lab_memory_mcp.config import LabMemoryConfig,RegistrySource
cfg=LabMemoryConfig(db_path=Path('/private/tmp/nexa-quality.lDCGih/scale/index0/unused'),sources=[RegistrySource('nexa',Path('/private/tmp/nexa-quality.lDCGih/scale/repo'),kind='repository')]);spec=json.loads((p/'real_workflows_v7.json').read_text());current={}
fn=r.lexical_pool
def trace(*a,**kw):
 out=fn(*a,**kw);rows=out[0];current['lexical']=[{'role':g['role'],'path':g['path'],'line':g['line'],'exact_ranks':[i for i,row in enumerate(rows,1) if row[0].decode()==g['path'] and row[4]<=g['line']<=row[5]],'path_ranks':[i for i,row in enumerate(rows,1) if row[0].decode()==g['path']]} for g in current['gold']];return out
r.lexical_pool=trace
with (p/'rank-traces.jsonl').open('x') as f:
 for c in spec['cases'][:8]:
  current={'id':c['id'],'gold':c['gold']};
  from nexa_code.repository import Revision
  out=r.rank_revision(Revision(cfg,'nexa',spec['base_sha']),c['q'],c['scope'],8,evidence_only=True);current['status']=out['status'];current['selected']=[(h['path'],h['start_line'],len(h['preview'])) for h in out['matches']];print(json.dumps(current),file=f);print(c['id'],current.get('lexical','early route before lexical pool'))
