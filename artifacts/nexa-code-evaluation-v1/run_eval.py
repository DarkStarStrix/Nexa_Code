"""Frozen, deterministic Git-span retrieval evaluation. Preserves raw per-case results."""
import argparse,hashlib,json,subprocess,time
from pathlib import Path
from nexa_code.config import load_config,find_source
from nexa_code.service import retrieve


def run(directory, label, split):
 directory=Path(directory); freeze=json.loads((directory/'freeze.json').read_text())
 for name,digest in freeze['files'].items():
  assert hashlib.sha256((directory/name).read_bytes()).hexdigest()==digest, 'Frozen file changed: '+name
 frozen=json.loads((directory/'cases.json').read_text()); config=load_config(); root=find_source(config,frozen['repo']).path
 output=directory/'runs'/label/split; output.mkdir(parents=True,exist_ok=False)
 ledger=[]
 for case in frozen['cases']:
  if case['split']!=split: continue
  begin=time.perf_counter(); error=None
  try: result=retrieve(config,case['question'],repo=frozen['repo'],sha=frozen['sha'],scope=case['scope'])
  except Exception as exc: result={};error=f'{type(exc).__name__}: {exc}'
  elapsed=(time.perf_counter()-begin)*1000; excerpts=result.get('excerpts',[])
  def intersects(hit,gold):
   return hit['path']==gold['path'] and max(hit['start_line'],gold['start_line'])<=min(hit['end_line'],gold['end_line'])
  matched=[g['symbol'] for g in case['gold'] if any(intersects(h,g) for h in excerpts)]
  forbidden=[g['symbol'] for g in case['forbidden'] if any(intersects(h,g) for h in excerpts)]
  integrity=[]
  for h in excerpts:
   try:
    raw=subprocess.check_output(['git','show',frozen['sha']+':'+h['path']],cwd=root,stderr=subprocess.PIPE)
    oid=subprocess.check_output(['git','rev-parse',frozen['sha']+':'+h['path']],cwd=root,text=True).strip()
    wanted=b''.join(raw.splitlines(keepends=True)[h['start_line']-1:h['end_line']])
    # Legacy navigation excerpts omit their final newline; both representations
    # must otherwise have exactly the pinned Git bytes and declared coordinates.
    returned=h['text'].encode(h.get('encoding','utf-8'))
    if returned not in (wanted,wanted.removesuffix(b'\n')) or h['blob']!=oid: integrity.append(h['path'])
    if case['scope'] and not h['path'].startswith(case['scope']+'/'): integrity.append('scope:'+h['path'])
   except Exception as exc: integrity.append(str(exc))
  if case['kind'] in ('abstain','proof_abstain'):
   passed=not excerpts and result.get('status')=='insufficient_evidence'
  else:
   passed=bool(matched) and (not case['require_all_gold'] or len(matched)==len(case['gold']))
   if case['kind']=='proof': passed=passed and result.get('status')=='supported_relationship'
   if case['kind']=='definition': passed=passed and result.get('status')=='definition'
  passed=passed and not error and not integrity and not forbidden
  row=dict(id=case['id'],question=case['question'],kind=case['kind'],passed=passed,status=result.get('status'),matched_gold=matched,forbidden_hits=forbidden,citation_errors=integrity,error=error,elapsed_ms=round(elapsed,3),result=result)
  ledger.append(row);(output/(case['id']+'.json')).write_text(json.dumps(row,indent=2)+'\n')
 summary={'label':label,'split':split,'cases':len(ledger),'passed':sum(r['passed'] for r in ledger),'failures':[r['id'] for r in ledger if not r['passed']],'forbidden_hits':sum(len(r['forbidden_hits']) for r in ledger),'citation_errors':sum(len(r['citation_errors']) for r in ledger),'errors':sum(r['error'] is not None for r in ledger),'median_ms':sorted(r['elapsed_ms'] for r in ledger)[len(ledger)//2]}
 (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary))
 return summary

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--directory',default=str(Path(__file__).parent));p.add_argument('--label',required=True);p.add_argument('--split',choices=['development','holdout'],required=True);a=p.parse_args();run(a.directory,a.label,a.split)
