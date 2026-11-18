from pathlib import Path
import sys,json,ast
p=Path.cwd();sys.path.insert(0,str(p/'candidate'))
from nexa_code.retrieval import snapshot
from nexa_code.pairing import Sources,tokens,bindings,local_nodes,dotted
from nexa_code.observed_candidates import registered_callback_guards
from nexa_code.guards import asserted_messages
from lab_memory_mcp.config import LabMemoryConfig,RegistrySource
cfg=LabMemoryConfig(db_path=p/'scale/index0/unused',sources=[RegistrySource('nexa',p/'scale/repo',kind='repository')]);spec=json.loads(Path('real_workflows_v1.json').read_text());c=next(c for c in spec['cases'] if c['id']=='eval-config')
with snapshot(cfg,'nexa',spec['base_sha'],'',8) as (db,params,r):
 sources=Sources(db,params);path=Path('tests/evals/test_llm_adapter.py');src=sources.load(path);test=next(n for n in ast.walk(src[2]) if isinstance(n,ast.FunctionDef) and n.name=='test_missing_config_key_raises')
 print('bindings',bindings(test,path));print('imports',src[3]);print('msgs',[(ast.unparse(a),b,c) for a,b,c in asserted_messages(test,lines=src[1])]);t=sources.resolve(src[3]['register_tasks']);print('data', sources.load(Path('nexa_evals/adapters/llm/tasks.py'))[4:]);print('resolved',None if not t else (t[0],t[3].name));print('candidates',list(registered_callback_guards(sources,path,src,test,tokens(c['q']))))
 if t:print('stable',sources.load(t[0])[4]);print('calls',[(ast.unparse(n)) for n in local_nodes(t[3]) if isinstance(n,ast.Call)])
