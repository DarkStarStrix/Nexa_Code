"""Freeze only independently source-reviewed exact bytes. No endpoint calls."""
from pathlib import Path
import hashlib,json,datetime,collections
ROOT=Path(__file__).resolve().parent
h=lambda b:hashlib.sha256(b).hexdigest()

def main():
    primary=json.loads((ROOT/'review/primary-review-receipt.json').read_text())
    adversarial=json.loads((ROOT/'review/adversarial-author-receipt.json').read_text())
    assert primary['reviewed']==primary['passed']==300 and primary['unresolved']==0
    assert adversarial['state']=='passed_independent_source_review' and adversarial['cases_reviewed']==100
    assert h((ROOT/'review/primary-source-review.jsonl').read_bytes())==primary['review_ledger_sha256']
    frozen=ROOT/'frozen';frozen.mkdir(exist_ok=True)
    assert not (frozen/'manifest.json').exists(),'A frozen release already exists; never overwrite it.'
    files={}
    for name in ['development','acceptance','adversarial']:
        src=f'draft/{name}.jsonl';data=(ROOT/src).read_bytes()
        expected=primary['reviewed_draft_files'][src] if name!='adversarial' else adversarial['reviewed_file_sha256']
        assert h(data)==expected
        target=frozen/f'{name}.jsonl'
        if target.exists(): assert target.read_bytes()==data
        else: target.write_bytes(data)
        target.chmod(0o444)
        rows=[json.loads(l) for l in data.splitlines()]
        files[f'frozen/{name}.jsonl']={'sha256':h(data),'count':len(rows),
                                    'categories':dict(collections.Counter(r['category'] for r in rows)),
                                    'cases':[{'id':r['id'],'content_sha256':h(json.dumps(r,sort_keys=True,ensure_ascii=False).encode())} for r in rows]}
    manifest=dict(state='frozen_source_reviewed_before_candidate_execution',schema_version=1,
                  frozen_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  source_repo='/Users/allanmurimiwandia/Nexa_compute',source_commit=primary['source_commit'],
                  primary_cases=300,development_cases=150,acceptance_cases=150,adversarial_cases=100,
                  endpoint_calls_before_freeze=0,candidate_implementation_inspected=False,previous_evaluation_questions_inspected=False,
                  acceptance_visibility='Evaluation author/reviewer only; implementation agent receives development cases and aggregate inventories.',
                  files=files,
                  provenance={p:h((ROOT/p).read_bytes()) for p in ['provenance/sources.json','review/adversarial-sources.json','review/primary-review-receipt.json','review/primary-source-review.jsonl','review/adversarial-author-receipt.json','review/adversarial-author-ledger.jsonl','draft/identity-validation.json','acceptance-authoring/author_cases.py']})
    dest=frozen/'manifest.json';dest.write_text(json.dumps(manifest,sort_keys=True,indent=2)+'\n');dest.chmod(0o444)
    print(json.dumps({'state':manifest['state'],'source_commit':manifest['source_commit'],'files':{p:{k:v[k] for k in ['sha256','count']} for p,v in files.items()},'manifest_sha256':h(dest.read_bytes())},indent=2))
if __name__=='__main__':main()
