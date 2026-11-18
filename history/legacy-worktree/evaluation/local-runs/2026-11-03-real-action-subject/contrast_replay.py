from pathlib import Path
import sys,json
p=Path(__file__).resolve().parent;arm=sys.argv[1];sys.path.insert(0,str(p/arm))
from lab_memory_mcp.config import LabMemoryConfig,RegistrySource
from nexa_code.workflow import evidence_workflow
spec=json.loads((p/'contrast-frozen.json').read_text());cfg=LabMemoryConfig(db_path=Path('/private/tmp/nexa-quality.lDCGih/scale/index0/unused'),sources=[RegistrySource('nexa',Path('/private/tmp/nexa-quality.lDCGih/scale/repo'),kind='repository')]);out=[]
for c in spec['cases']:
 r=evidence_workflow(cfg,'nexa',spec['sha'],c['question'],scope=c['scope']);passed=any(h['path']==c['path'] and h['start_line']<=c['line']<=h['end_line'] and c['text'] in h['text'] for h in r['excerpts']);out.append({'case':c,'response':r,'passed':passed});assert passed,r
(p/f'{arm}-contrast.json').write_text(json.dumps(out,indent=2));print(arm,'positive contrast passed')
