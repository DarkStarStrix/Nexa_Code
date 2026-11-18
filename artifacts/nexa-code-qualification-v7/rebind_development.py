"""Transfer exact outputs only; disclose root's source review of the one delta."""
import hashlib
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
v5 = root.parent / 'nexa-code-qualification-v5/development-reviewed'
sys.path.insert(0, str(root.parent / 'nexa-code-qualification-v4/evaluator'))
from judge import canonical, digest

def load(path):
    return json.loads(path.read_text())

comparison = load(root / 'development-output-comparison.json')
eligible = {r['case_id'] for r in load(root / 'development-equivalence-ledger.json')
            if r['prior_semantic_judgment_reusable']}
assert len(eligible) == 149
assert [r['case_id'] for r in comparison['changed_cases']] == ['v4-behavior-050']
receipts = []
for file in sorted((v5 / 'judgments').glob('*.json')):
    case_id = file.stem
    previous = load(file)
    result = load(root / 'development-raw/normalized' / file.name)
    receipt = dict(case_id=case_id, normalized_result_sha256=digest(canonical(result)),
                   prior_judgment_file_sha256=hashlib.sha256(file.read_bytes()).hexdigest())
    if case_id in eligible:
        receipt.update(reviewer='root: exact-equivalence transfer of prior source review',
                       source_backed_rationale='Full raw AND normalized equality after deleting only server_version; see development-equivalence-ledger.json. Preserve every prior semantic success and failure.',
                       equivalence_ledger_sha256=hashlib.sha256((root / 'development-equivalence-ledger.json').read_bytes()).hexdigest())
        for key in ['primary_relevance', 'abstention', 'intent', 'false_proof', 'status_class']:
            if previous[key].get('source_refs'):
                receipt[key] = previous[key]
        receipt['passages'] = [{key: p[key] for key in ['index', 'passage_sha256', 'relevance', 'explicit_scope', 'exclusions']
                                if key in {'index', 'passage_sha256'} or p[key].get('source_refs')}
                               for p in previous['passages']]
        receipt['context_groups'] = [{key: g[key] for key in ['group_id', 'judgment']}
                                     for g in previous['context_groups']]
    else:
        ref = dict(path='nexa_data/distill/sample_gate.py', line_start=20, line_end=38,
                   git_blob='183877ee19bb52c5333127d6cf0679bc71798a78')
        def decision(reason):
            return dict(state='pass', reason=reason, source_refs=[ref])
        receipt.update(reviewer='root implementation agent: fresh source review, not independent',
                       source_backed_rationale='Pinned Git source lines20-38 read directly after replay. Two getters supply the empty-total branch and its complement. No new agent or independent-review claim.')
        receipt['primary_relevance'] = decision('rejection_rate is one of the two requested rates; it directly references acceptance_rate.')
        receipt['abstention'] = decision('Both requested empty-input rates are source-answerable; returning the two getters is appropriate.')
        receipt['intent'] = decision('Source behavior lookup, not a request to prove a test/implementation relationship.')
        receipt['status_class'] = decision('source_evidence preserves the source-only evidence level.')
        receipt['false_proof'] = decision('Full raw response inspected: link=null, runtime_verified=false, test_relationship_verified=false, coverage_complete=false; hint explicitly says runtime dispatch unverified.')
        receipt['passages'] = []
        for index, passage in enumerate(result['passages']):
            receipt['passages'].append(dict(index=index, passage_sha256=digest(canonical(passage)),
                relevance=decision('Getter body is directly needed for the requested acceptance/rejection fractions; acceptance_rate explicitly returns0.0 when total_samples==0, rejection_rate returns1.0 minus that rate.'),
                explicit_scope=decision('Question has no explicit file restriction; returned getters belong to the requested FilterStats class in pinned source.'),
                exclusions=decision('Question has no separate forbidden API or operation; both getter bodies answer the requested empty-input case.')))
        receipt['context_groups'] = [dict(group_id='complete-answer', judgment=decision(
            'Both complete getter bodies are returned. The zero-total branch yields acceptance0.0; the cited complement yields rejection1.0. No complete runtime or test proof is claimed.'))]
    receipts.append(receipt)
assert len(receipts) == 150
(root / 'manual-development.jsonl').write_text(''.join(json.dumps(r, sort_keys=True) + '\n' for r in receipts))
print('149 exact-equivalence transfers; 1 fresh root source review; no independent-review claim for the delta.')
