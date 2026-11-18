"""Exact dev1->dev2 comparison; only server_version metadata may be deleted."""
from pathlib import Path
import json,copy,sys,collections
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'evaluator'))
from judge import canonical,digest

def without_version(value):
    v=copy.deepcopy(value)
    if isinstance(v.get('identity_metadata'),dict):v['identity_metadata'].pop('server_version',None)
    return v

def main():
    cases={c['id']:c for c in map(json.loads,(ROOT/'evaluation/frozen/development.jsonl').read_text().splitlines())}
    prior={r['case_id']:r for r in map(json.loads,(ROOT/'evaluator/candidate-development-manual.jsonl').read_text().splitlines())}
    receipts=[];rebound=[]
    for cid,c in cases.items():
        a=json.loads((ROOT/'candidate-development-raw/normalized'/f'{cid}.json').read_text());b=json.loads((ROOT/'candidate-dev2-development-raw/normalized'/f'{cid}.json').read_text())
        old=a.get('identity_metadata',{}).get('server_version');new=b.get('identity_metadata',{}).get('server_version')
        assert old=='0.5.5.dev1' or a.get('error'),cid
        assert new=='0.5.5.dev2' or b.get('error'),cid
        equivalent=without_version(a)==without_version(b)
        x=dict(case_id=cid,category=c['category'],dev1_normalized_sha256=digest(canonical(a)),dev2_normalized_sha256=digest(canonical(b)),
               allowed_transform='Delete ONLY /identity_metadata/server_version; exact equality required for all remaining normalized values, text, metadata and ordering.',
               dev1_version=old,dev2_version=new,exact_semantic_equivalence=equivalent,reviewer='eval_author',decision='exact_equivalence_rebind' if equivalent else 'fresh_source_review_required')
        receipts.append(x)
        if equivalent:
            old_receipt=prior[cid];assert old_receipt['normalized_result_sha256']==x['dev1_normalized_sha256']
            r=copy.deepcopy(old_receipt);r['prior_dev1_normalized_sha256']=r['normalized_result_sha256'];r['normalized_result_sha256']=x['dev2_normalized_sha256'];r['prior_dev1_receipt_sha256']=digest(canonical(old_receipt));r['dev2_equivalence_transformation_receipt']=x
            r['semantic_rebind_verified_by']='eval_author';r['source_backed_rationale']='Dev1-to-dev2 exact equivalence excluding only explicit version metadata independently checked; '+r['source_backed_rationale']
            r['dev2_raw_result_file_sha256']=digest((ROOT/'candidate-dev2-development-raw/raw'/f'{cid}.json').read_bytes());rebound.append(r)
    p=ROOT/'evaluator/dev2-semantic-equivalence.jsonl';p.write_text(''.join(json.dumps(x,sort_keys=True)+'\n' for x in receipts));q=ROOT/'evaluator/dev2-rebound-manual.jsonl';q.write_text(''.join(json.dumps(x,sort_keys=True)+'\n' for x in rebound))
    changed=[x for x in receipts if not x['exact_semantic_equivalence']]
    (ROOT/'evaluator/dev2-changed-cases.json').write_text(json.dumps({'candidate_id':'v4-0.5.5.dev2','changed_cases':changed},sort_keys=True,indent=2)+'\n')
    print(json.dumps({'exact_rebinds':len(rebound),'changed_cases':len(changed),'changed_ids':[x['case_id'] for x in changed],'changed_categories':dict(collections.Counter(x['category'] for x in changed)),'transformation_receipt_sha256':digest(p.read_bytes()),'rebound_sha256':digest(q.read_bytes())},indent=2))
if __name__=='__main__':main()
