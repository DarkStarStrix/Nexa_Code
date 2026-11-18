"""Exact per-case comparison with one explicitly authorized metadata transform.
No semantic state is transferred from overlap, path identity, or code similarity.
"""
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
    prior={r['case_id']:r for r in map(json.loads,(ROOT/'evaluator/baseline-development-manual.jsonl').read_text().splitlines())}
    rows=[];rebound=[]
    for cid,c in cases.items():
        a=json.loads((ROOT/'baseline-development-normalized-final/normalized'/f'{cid}.json').read_text())
        b=json.loads((ROOT/'candidate-development-raw/normalized'/f'{cid}.json').read_text())
        old_version=a.get('identity_metadata',{}).get('server_version');new_version=b.get('identity_metadata',{}).get('server_version')
        assert old_version=='0.5.4'
        equivalent=new_version=='0.5.5.dev1' and without_version(a)==without_version(b)
        entry=dict(case_id=cid,category=c['category'],baseline_normalized_sha256=digest(canonical(a)),candidate_normalized_sha256=digest(canonical(b)),
                   allowed_transform='Remove ONLY /identity_metadata/server_version from both normalized objects; all remaining keys/values/list ordering/text/metadata must compare exactly.',
                   baseline_version=old_version,candidate_version=new_version,semantic_equivalence=equivalent,
                   reviewer='eval_author',decision='exact_equivalence_rebind' if equivalent else 'fresh_source_review_required')
        rows.append(entry)
        if equivalent:
            old=prior[cid];assert old['normalized_result_sha256']==entry['baseline_normalized_sha256']
            r=copy.deepcopy(old);r['prior_normalized_result_sha256']=r['normalized_result_sha256'];r['normalized_result_sha256']=entry['candidate_normalized_sha256']
            r['prior_review_receipt_sha256']=digest(canonical(old));r['equivalence_transformation_receipt']=entry
            r['source_backed_rationale']='Version-only exact equivalence independently verified by eval_author; '+r['source_backed_rationale']
            r['semantic_rebind_verified_by']='eval_author';r['candidate_raw_result_file_sha256']=digest((ROOT/'candidate-development-raw/raw'/f'{cid}.json').read_bytes())
            rebound.append(r)
    path=ROOT/'evaluator/candidate-semantic-equivalence.jsonl';path.write_text(''.join(json.dumps(r,sort_keys=True)+'\n' for r in rows))
    target=ROOT/'evaluator/candidate-rebound-manual.jsonl';target.write_text(''.join(json.dumps(r,sort_keys=True)+'\n' for r in rebound))
    changed=[r for r in rows if not r['semantic_equivalence']]
    (ROOT/'evaluator/candidate-changed-cases.json').write_text(json.dumps({'candidate_id':'v4-0.5.5.dev1','changed_cases':changed},sort_keys=True,indent=2)+'\n')
    print(json.dumps({'exact_equivalent_rebound':len(rebound),'changed_fresh_review':len(changed),'changed_by_category':dict(collections.Counter(r['category'] for r in changed)),'equivalence_receipt_sha256':digest(path.read_bytes()),'rebound_ledger_sha256':digest(target.read_bytes())},indent=2))
if __name__=='__main__':main()
