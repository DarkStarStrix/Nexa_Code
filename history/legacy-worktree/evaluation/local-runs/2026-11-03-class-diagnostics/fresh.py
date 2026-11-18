import json,sys
from pathlib import Path
root=Path(__file__).resolve().parent
arm=sys.argv[1]
sys.path.insert(0,str(root/arm))
from lab_memory_mcp.config import LabMemoryConfig,RegistrySource
from nexa_code.workflow import evidence_workflow
from subprocess import check_output
cases=[
 ("receipt","When a performance campaign records an attempt twice, which test passes the duplicate receipt and which line rejects its identity?",[("tests/perf/test_workbench.py",187),("nexa_perf/core/research.py",146)]),
 ("paraphrase","Which evaluation pipeline test submits two stages sharing a name and where is the name collision rejected?",[("tests/evals/test_pipeline.py",123),("nexa_evals/core/pipeline.py",158)]),
 ("unsupported","Which evaluation pipeline exception silently teleports two stages sharing a name to another GPU?",[])]
for j,v in enumerate(json.load(open(root/'scale/fixture.json'))):
 cfg=LabMemoryConfig(db_path=root/'scale'/f'index{j}'/'unused',sources=[RegistrySource('nexa',root/'scale/repo',kind='repository')])
 for name,q,gold in cases:
  r=evidence_workflow(cfg,'nexa',v['sha'],q)
  ex=r['excerpts'][:2]
  for x in ex:
   oid=check_output(['git','-C',root/'scale/repo','rev-parse',v['sha']+':'+x['path']]).decode().strip()
   assert oid==x['blob']
  print(json.dumps([arm,v['lines'],name,r['status'],sum(any(x['path']==p and x['start_line']<=n<=x['end_line'] for x in ex) for p,n in gold),[(x['path'],x['anchor_line']) for x in ex]]))
