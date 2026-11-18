"""Persistent local worker, same retrieve interface for prior B and current B."""
import json,socket,sys,time
from dataclasses import replace
from pathlib import Path
from nexa_code.config import load_config,RegistrySource
from nexa_code.index import build_index
from nexa_code.service import retrieve
root=Path(__file__).parent;dataset=json.loads((root/'cases.json').read_text());config=load_config();config=replace(config,code_index_path=Path('/tmp/nexa-redesign-v3/cache.sqlite'),sources=[*config.sources,RegistrySource('fixture',Path(dataset['repositories']['fixture']))])
fixture=next(c for c in dataset['cases'] if c['repo']=='fixture');build_index(config,'fixture',fixture['sha'])
def deny(*args,**kwargs):raise RuntimeError('Network prohibited during evaluation')
socket.socket.connect=deny;socket.create_connection=deny
print(json.dumps({'ready':True}),flush=True)
for line in sys.stdin:
 try:
  request=json.loads(line);begin=time.perf_counter();result=retrieve(config,**request);print(json.dumps({'result':result,'elapsed_ms':(time.perf_counter()-begin)*1000}),flush=True)
 except Exception as e:print(json.dumps({'error':type(e).__name__+': '+str(e)}),flush=True)
