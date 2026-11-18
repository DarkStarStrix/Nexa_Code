import hashlib,json,os,sqlite3,time
from pathlib import Path
os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',HF_HUB_DISABLE_IMPLICIT_TOKEN='1',TOKENIZERS_PARALLELISM='false')
import numpy as np
import torch
from transformers import AutoModel,AutoTokenizer
from nexa_code.config import load_config
from nexa_code.retrieval import revision_snapshot,MEMBERS,SCOPE
from nexa_code.repository import Revision
from nexa_code.source_search import words
out=Path('/Users/allanmurimiwandia/Documents/ChatGPT/Nexa_Local/artifacts/nexa-code-redesign-v2');corpus=Path('/tmp/nexa-redesign/semantic');corpus.mkdir(exist_ok=True)
frozen=json.loads((out/'cases.json').read_text());config=load_config();rev=Revision(config,'nexa',frozen['sha'])
with revision_snapshot(rev,'',1) as (db,params,_):
 rows=db.execute(f"SELECT v.path,v.oid,s.kind,s.name,s.start,s.end,s.doc,s.body FROM variants v {MEMBERS} JOIN spans s ON s.key=v.key WHERE {SCOPE} AND s.kind='definition' ORDER BY v.path,s.start",params).fetchall()
 passages=db.execute(f"SELECT v.path,s.name,s.start,s.body FROM variants v {MEMBERS} JOIN spans s ON s.key=v.key WHERE {SCOPE} AND s.kind='text' ORDER BY v.path,s.start",params).fetchall()
context={}
for path,name,lo,text in passages:
 key=(os.fsdecode(path),name)
 if len(context.get(key,''))<2400:context[key]=context.get(key,'')+'\n'+text
metadata=[];documents=[]
for path,oid,kind,name,lo,hi,doc,body in rows:
 path=os.fsdecode(path)
 if not path.endswith('.py') or '/tests/' in '/'+path or path.rsplit('/',1)[-1].startswith('test_'):continue
 metadata.append([path,oid,kind,name,lo,hi,body])
 documents.append(' '.join(words(path+' '+name))+'\n'+doc[:1600]+'\n'+context.get((path,name),'')[:1600])
start=time.perf_counter();torch.set_num_threads(2);torch.set_num_interop_threads(1)
modelpath='/tmp/nexa-redesign/embedding-model';tokenizer=AutoTokenizer.from_pretrained(modelpath,local_files_only=True);model=AutoModel.from_pretrained(modelpath,local_files_only=True,trust_remote_code=False,use_safetensors=True).eval();load=time.perf_counter()-start
vectors=[];start=time.perf_counter()
with torch.inference_mode():
 for i in range(0,len(documents),32):
  batch=tokenizer(documents[i:i+32],padding=True,truncation=True,max_length=192,return_tensors='pt');output=model(**batch).last_hidden_state;mask=batch['attention_mask'].unsqueeze(-1);pooled=(output*mask).sum(1)/mask.sum(1).clamp(min=1);vectors.append(torch.nn.functional.normalize(pooled,p=2,dim=1).numpy())
  if i%1024==0:print(i,'/',len(documents),flush=True)
np.save(corpus/'vectors.npy',np.concatenate(vectors));(corpus/'metadata.json').write_text(json.dumps(metadata));(corpus/'documents.json').write_text(json.dumps(documents));seconds=time.perf_counter()-start
receipt={'model_load_seconds':load,'corpus_encode_seconds':seconds,'documents':len(documents),'max_tokens':192,'cpu_threads':2,'sha':rev.sha,'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in corpus.iterdir() if p.is_file()},'model':json.loads((out/'model-receipt.json').read_text())}
(out/'semantic-preparation.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps({k:v for k,v in receipt.items() if k!='model'}),flush=True)
