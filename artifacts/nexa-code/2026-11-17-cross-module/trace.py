from pathlib import Path
import json,traceback,re
from lab_memory_mcp.config import load_config
from nexa_code.repository import Revision
from nexa_code.retrieval import revision_snapshot,ranked_candidates,rank_revision,STOP
from nexa_code.request_claims import parse_relationship_request
ROOT=Path(__file__).parent
sha='ba09210c4385a6259c9b23dd65800cacad8029d0'
rev=Revision(load_config(),'nexa',sha)
results=[]
for group,q,expected in json.loads((ROOT/'questions.json').read_text()):
 if expected is None:continue
 record=dict(group=group,question=q,request_claim=repr(parse_relationship_request(q)))
 try:
  terms=[w for w in dict.fromkeys(re.findall(r'[^\W_]+',q.lower())) if w not in STOP]
  with revision_snapshot(rev,'',100) as (db,params,meta):
   rows=ranked_candidates(db,params,' OR '.join('"'+w+'"' for w in terms),100)
   record['lexical_top100']=[dict(rank=i,path=__import__('os').fsdecode(row[0]),start=row[4],end=row[5],symbol=row[3]) for i,row in enumerate(rows,1)]
   record['required_source_ranks']={path:[i for i,row in enumerate(rows,1) if __import__('os').fsdecode(row[0])==path and row[4]<=line<=row[5]] for path,line in expected}
  ranked=rank_revision(rev,q,'',8,evidence_only=True)
  record['ranked_before_publication']=ranked
 except Exception:
  record['exception']=traceback.format_exc()
 results.append(record)
(ROOT/'traces.json').write_text(json.dumps(results,indent=2,default=str))
print(json.dumps([{k:v for k,v in r.items() if k in ['group','request_claim','required_source_ranks','exception']} for r in results],indent=2))
