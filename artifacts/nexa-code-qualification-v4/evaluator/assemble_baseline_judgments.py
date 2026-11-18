"""Identity-check and combine independently source-reviewed DEVELOPMENT receipts.
This script converts schema only; no question meaning is inferred and no
relevance/coverage state is promoted based on gold overlap.
"""
from pathlib import Path
import hashlib,json,sys
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'evaluator'))
from judge import SourceVerifier,canonical,digest

def main():
    cases={c['id']:c for c in map(json.loads,(ROOT/'evaluation/frozen/development.jsonl').read_text().splitlines())}
    author=[json.loads(l) for l in (ROOT/'evaluator/baseline-author-manual.jsonl').read_text().splitlines()]
    reviewer=[json.loads(l) for l in (ROOT/'evaluator/baseline-reviewer-manual.jsonl').read_text().splitlines()]
    assert len(author)==len(reviewer)==75
    verifier=SourceVerifier();converted=[]
    for r in reviewer:
        cid=r['case_id'];case=cases[cid]
        rawpath=ROOT/'baseline-development-raw/raw'/f'{cid}.json'
        assert digest(rawpath.read_bytes())==r['raw_result_sha256'],cid
        n=json.loads((ROOT/'baseline-development-normalized-final/normalized'/f'{cid}.json').read_text())
        assert len(n['passages'])==len(r['passages']),cid
        refs=r['independent_source_refs']
        for ref in refs:
            b,blob=verifier.read(case['repo'],case['sha'],ref['path']);assert blob==ref['git_blob']
        def wrap(j,extra=None):
            # Leave unadjudicated dimensions explicitly unresolved.
            return dict(state=j.get('state','manual_review_needed'),reason=j.get('reason','Reviewer has not resolved this dimension'),source_refs=(extra or [])+refs)
        source_reason=r['primary_relevance']['reason']+' Covered: '+r['context_completeness']['covered']+' Missing: '+r['context_completeness']['missing']
        q=dict(case_id=cid,normalized_result_sha256=digest(canonical(n)),reviewer=r['reviewer'],source_backed_rationale=source_reason,
               reviewer_visibility=r['reviewer_visibility'],raw_result_file_sha256=r['raw_result_sha256'],passages=[])
        for key in ['primary_relevance','abstention','intent','false_proof','status_class']:q[key]=wrap(r[key])
        for old,p in zip(r['passages'],n['passages']):
            actual=verifier.passage(case,p);assert actual['state']=='pass',(cid,old['index'])
            assert all(old['source_ref'][k]==p[k] for k in ['path','line_start','line_end'])
            assert old['source_ref']['git_blob']==actual['git_blob']
            scope=old.get('explicit_scope',{'state':'manual_review_needed','reason':'Independent scope review not yet supplied'})
            exclusions=old.get('exclusions',{'state':'manual_review_needed','reason':'Independent exclusions review not yet supplied'})
            q['passages'].append(dict(index=old['index'],passage_sha256=digest(canonical(p)),
                relevance=wrap({'state':old['relevance'],'reason':old['reason']},[old['source_ref']]),
                explicit_scope=wrap(scope,[old['source_ref']]),exclusions=wrap(exclusions,[old['source_ref']])))
        cc=r['context_completeness']
        q['context_groups']=[dict(group_id=g['group_id'],judgment=wrap({'state':cc['state'],'reason':source_reason})) for g in case['acceptable_alternative_groups']]
        converted.append(q)
    final=author+converted
    assert len({r['case_id'] for r in final})==150 and set(cases)=={r['case_id'] for r in final}
    for r in final:
        n=json.loads((ROOT/'baseline-development-normalized-final/normalized'/f"{r['case_id']}.json").read_text())
        assert r['normalized_result_sha256']==digest(canonical(n))
    final.sort(key=lambda r:r['case_id'])
    target=ROOT/'evaluator/baseline-development-manual.jsonl'
    target.write_text(''.join(json.dumps(r,sort_keys=True)+'\n' for r in final))
    print(json.dumps({'cases':150,'passages':sum(len(r['passages']) for r in final),'sha256':digest(target.read_bytes()),'output':str(target)},indent=2))
if __name__=='__main__':main()
