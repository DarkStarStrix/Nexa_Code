from pathlib import Path
import json,sys,re
sys.path.insert(0,str(Path.cwd()/'candidate'))
from lab_memory_mcp.config import LabMemoryConfig,RegistrySource
from nexa_code.retrieval import snapshot,lexical_pool,STOP
p=Path.cwd();cfg=LabMemoryConfig(db_path=p/'scale/index0/unused',sources=[RegistrySource('nexa',p/'scale/repo',kind='repository')])
spec=json.loads((p/'real_workflows_v1.json').read_text());out=[]
for c in spec['cases']:
 if c['kind'] not in ['pair','workflow']:continue
 words=list(dict.fromkeys(re.findall(r'[^\W_]+',c['q'].lower())));terms=[w for w in words if w not in STOP] or words;match=' OR '.join('"'+t+'"' for t in terms)
 with snapshot(cfg,'nexa',spec['base_sha'],c['scope'],2) as (db,params,meta):
  rows,_,_=lexical_pool(db,params,match,terms,2)
  ranks={g['role']:dict(file_ranks=[i for i,r in enumerate(rows,1) if r[0].decode()==g['path']],line_ranks=[i for i,r in enumerate(rows,1) if r[0].decode()==g['path'] and r[4]<=g['line']<=r[5]]) for g in c['gold']}
  out.append(dict(id=c['id'],initial_lexical_candidates=len(rows),ranks=ranks))
(p/'lexical-diagnosis.json').write_text(json.dumps(out,indent=2)+'\n')
for r in out:print(r['id'],{k:v['line_ranks'] for k,v in r['ranks'].items()})
