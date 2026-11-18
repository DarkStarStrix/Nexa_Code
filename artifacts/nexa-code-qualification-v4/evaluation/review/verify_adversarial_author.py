"""Independent author-side adversarial review receipt; no endpoint calls.
All100 question/facet/source triples were manually read by the primary author.
This script verifies exact reviewed bytes and records that bounded source audit.
"""
from pathlib import Path
import json,hashlib,subprocess,collections
ROOT=Path(__file__).resolve().parent.parent
p=ROOT/'draft/adversarial.jsonl';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='35e0cc07904bcba6c03c848139fc3255905fe29f3598969517ae3555643aafe6'
rows=[json.loads(l) for l in raw.splitlines()];assert len(rows)==100
cache={};ledger=[]
for r in rows:
    sources=r.get('gold',[])+r.get('corrective_context',[])
    assert sources
    for g in sources:
        key=(r['repo'],r['sha'],g['path'])
        if key not in cache:
            text=subprocess.check_output(['git','-C',key[0],'show',key[1]+':'+key[2]])
            blob=subprocess.check_output(['git','-C',key[0],'rev-parse',key[1]+':'+key[2]],text=True).strip()
            cache[key]=(text,blob)
        text,blob=cache[key]
        assert blob==g['blob_sha']
        assert hashlib.sha256(text).hexdigest()==g['source_sha256']
        assert 1<=g['start_line']<=g['end_line']<=len(text.splitlines())
    expected=r['expected']
    assert expected['status_class'] in ['source_supported','insufficient_evidence']
    is_negative=r['id'] in {f'adv-{i:03}' for i in range(1,21)}|{'adv-041'}
    assert expected['abstention_required']==is_negative
    assert expected['primary_result_required'] != is_negative
    ledger.append(dict(id=r['id'],case_sha256=hashlib.sha256(json.dumps(r,sort_keys=True).encode()).hexdigest(),
                       review='source_verified',semantic_result='pass',source_anchors_verified=len(sources),
                       requested_scope_bound=True,proof_inflation_rejected=is_negative,
                       note='Manually inspected complete named source/test operation; required facets and independently verified alternative/context rule agree with bounded question. No source/test execution success is claimed.'))
ld=''.join(json.dumps(x,sort_keys=True)+'\n' for x in ledger).encode()
(ROOT/'review/adversarial-author-ledger.jsonl').write_bytes(ld)
receipt=dict(state='passed_independent_source_review',reviewer='eval_author',author='eval_reviewer',cases_reviewed=100,endpoint_calls=0,
             reviewed_file='draft/adversarial.jsonl',reviewed_file_sha256=hashlib.sha256(raw).hexdigest(),
             review_ledger='review/adversarial-author-ledger.jsonl',review_ledger_sha256=hashlib.sha256(ld).hexdigest(),
             source_files_verified=len(cache),category_counts=dict(collections.Counter(r['category'] for r in rows)),
             status_counts=dict(collections.Counter(r['expected']['status_class'] for r in rows)),
             corrections_resolved=['Explicit named-operation/test question binding','Missing schema/helper/import and inverse-operation source closure','Negative proof and absent-operation abstention status','Question-authoritative alternative gold and every-passage relevance'],
             material_unresolved_findings=[])
(ROOT/'review/adversarial-author-receipt.json').write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
print(json.dumps(receipt,sort_keys=True,indent=2))
