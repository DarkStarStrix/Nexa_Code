"""Version-only exact-result equivalence against source-adjudicated v4/dev2.
This file reads no candidate implementation and performs no endpoint calls.
"""
from pathlib import Path
import json,copy,sys,collections
ROOT=Path(__file__).resolve().parent.parent
V4=ROOT.parent/'nexa-code-qualification-v4'
sys.path.insert(0,str(V4/'evaluator'))
from judge import canonical,digest

def strip_version(value):
    x=copy.deepcopy(value)
    if isinstance(x.get('identity_metadata'),dict):x['identity_metadata'].pop('server_version',None)
    return x

def main():
    cases={x['id']:x for x in map(json.loads,(V4/'evaluation/frozen/development.jsonl').read_text().splitlines())}
    prior={x['case_id']:x for x in map(json.loads,(V4/'evaluator/dev2-development-manual.jsonl').read_text().splitlines())}
    transformations=[];rebound=[]
    for cid,c in cases.items():
        old=json.loads((V4/'candidate-dev2-development-raw/normalized'/f'{cid}.json').read_text());new=json.loads((ROOT/'development-raw/normalized'/f'{cid}.json').read_text())
        a=old.get('identity_metadata',{}).get('server_version');b=new.get('identity_metadata',{}).get('server_version')
        assert a=='0.5.5.dev2'
        assert b=='0.5.5.dev3' or new.get('error'),cid
        old_raw_path=V4/'candidate-dev2-development-raw/raw'/f'{cid}.json';new_raw_path=ROOT/'development-raw/raw'/f'{cid}.json'
        old_raw=json.loads(old_raw_path.read_text());new_raw=json.loads(new_raw_path.read_text())
        old_raw_cmp=copy.deepcopy(old_raw);new_raw_cmp=copy.deepcopy(new_raw)
        old_raw_cmp.get('structuredContent',{}).pop('server_version',None);new_raw_cmp.get('structuredContent',{}).pop('server_version',None)
        raw_equivalent=old_raw_cmp==new_raw_cmp
        eq=strip_version(old)==strip_version(new) and raw_equivalent
        t=dict(case_id=cid,category=c['category'],dev2_normalized_sha256=digest(canonical(old)),dev3_normalized_sha256=digest(canonical(new)),
               approved_transform='Delete ONLY /identity_metadata/server_version in normalized results AND /structuredContent/server_version in full raw results. Every other field, text block, source value, metadata and ordering must compare exactly.',
               raw_equivalence_beyond_version=raw_equivalent,dev2_raw_file_sha256=digest(old_raw_path.read_bytes()),dev3_raw_file_sha256=digest(new_raw_path.read_bytes()),
               dev2_version=a,dev3_version=b,exact_semantic_equivalence=eq,reviewer='eval_author',decision='exact_equivalence_rebind' if eq else 'fresh_source_review_required')
        transformations.append(t)
        if eq:
            old_receipt=prior[cid];assert old_receipt['normalized_result_sha256']==t['dev2_normalized_sha256']
            r=copy.deepcopy(old_receipt);r['prior_dev2_receipt_sha256']=digest(canonical(old_receipt));r['prior_dev2_normalized_sha256']=r['normalized_result_sha256'];r['normalized_result_sha256']=t['dev3_normalized_sha256']
            r['dev3_equivalence_transformation_receipt']=t;r['semantic_rebind_verified_by']='eval_author';r['source_backed_rationale']='Dev2-to-dev3 exact result equivalence excluding only explicit version metadata independently checked; '+r['source_backed_rationale']
            r['dev3_raw_result_file_sha256']=digest((ROOT/'development-raw/raw'/f'{cid}.json').read_bytes());rebound.append(r)
    support=ROOT/'evaluation-support'
    p=support/'semantic-equivalence.jsonl';p.write_text(''.join(json.dumps(t,sort_keys=True)+'\n' for t in transformations));q=support/'rebound-manual.jsonl';q.write_text(''.join(json.dumps(r,sort_keys=True)+'\n' for r in rebound))
    changed=[t for t in transformations if not t['exact_semantic_equivalence']]
    (support/'changed-cases.json').write_text(json.dumps({'candidate_id':'v5-0.5.5.dev3','changed_cases':changed},sort_keys=True,indent=2)+'\n')
    print(json.dumps({'exact_rebinds':len(rebound),'fresh_review_required':len(changed),'changed_by_category':dict(collections.Counter(x['category'] for x in changed)),'transformation_ledger_sha256':digest(p.read_bytes()),'rebound_ledger_sha256':digest(q.read_bytes())},indent=2))
if __name__=='__main__':main()
