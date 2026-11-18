"""Persistent local experiment worker; public MCP schema is unchanged."""
import argparse,functools,json,sys,time,socket
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--approach',required=True,choices=['A','B','C']);a=p.parse_args()
from nexa_code.config import load_config
import nexa_code.service as service
from nexa_code.source_search import source_search
config=load_config();load_ms=0
if a.approach=='C':
 from local_semantic import LocalSemantic
 semantic=LocalSemantic();load_ms=semantic.load_ms;service.source_search=functools.partial(source_search,semantic=semantic)
def deny(*args,**kwargs):raise RuntimeError('Network prohibited during local retrieval experiment')
socket.socket.connect=deny;socket.create_connection=deny
print(json.dumps({'ready':True,'approach':a.approach,'model_load_ms':load_ms}),flush=True)
for line in sys.stdin:
 try:
  request=json.loads(line);start=time.perf_counter();r=service.retrieve(config,**request);elapsed=(time.perf_counter()-start)*1000
  print(json.dumps({'result':r,'elapsed_ms':elapsed}),flush=True)
 except Exception as exc:
  print(json.dumps({'error':type(exc).__name__+': '+str(exc)}),flush=True)
