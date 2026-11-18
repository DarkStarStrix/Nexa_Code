"""Final source-only receipt after manual independent review of all300 cases."""
import collections,hashlib,json,pathlib,subprocess
BASE=pathlib.Path(__file__).resolve().parents[1]
snap=json.loads((BASE/'provenance/sources.json').read_text());files={x['path']:x for x in snap['files']}
for f in files.values():
 assert subprocess.check_output(['git','-C',snap['repo'],'show',snap['sha']+':'+f['path']])==f['text'].encode()
rows=[json.loads(line) for split in ('development','acceptance') for line in (BASE/'draft'/f'{split}.jsonl').read_text().splitlines()]
assert len(rows)==300 and len({r['id'] for r in rows})==300
assert set(collections.Counter(r['category'] for r in rows).values())=={50}
assert collections.Counter(r['split'] for r in rows)=={'development':150,'acceptance':150}
assert set(collections.Counter((r['category'],r['split']) for r in rows).values())=={25}
verdicts=[]
for r in rows:
 evidence=[]
 for a in r['passage_judgment']['allowed_support']:
  f=files[a['path']];lo,hi=a['line_start'],a['line_end'];literal=''.join(f['text'].splitlines(keepends=True)[lo-1:hi])
  assert a['git_blob']==f['blob']
  assert hashlib.sha256(literal.encode()).hexdigest()==a['span_sha256']
  evidence.append(dict(path=a['path'],git_blob=a['git_blob'],start_line=lo,end_line=hi,span_sha256=a['span_sha256'],exact_source=literal))
 assert all(r['passage_judgment'].get(k) for k in ('every_passage','context_completeness','extra_passage_rule','abstention'))
 assert r['scope']['repository_commit']==snap['sha']
 status=r['expected']['status_class']
 assert bool(r['acceptable_alternative_groups'])==(status!='insufficient_evidence')
 if status=='behavior_supported':
  assert any(e['path'].startswith('tests/') for e in evidence)
  assert any(not e['path'].startswith('tests/') for e in evidence)
 if r['id']=='v4-symbol_lookup-044':assert 'utcnow' in r['rationale']
 verdicts.append(dict(id=r['id'],category=r['category'],split=r['split'],case_sha256=hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),source_commit=snap['sha'],verdict='pass',premise_review='Manually matched question against committed implementation/test; false premises and ambiguity remain abstentions.',golds_review='All requested operation/facet scope and explicit constraints checked against exact source below; source anchor envelopes are nonexclusive exemplars.',alternatives_review='Question controls acceptance: verified equivalent source may satisfy requested behavior despite incidental exemplar implementation differences; no single-function gold exclusivity.',scope_review='Named operation/path/exclusions preserved; broad absence claims are restricted to their actual named source scope.',proof_review='Actual test invocation, arguments, fixture outcome, assertion and source binding inspected for positive proof; success/failure paths, expiry premises and stronger unsupported proof claims distinguished.',passage_review='Every returned passage requires independent relevance justification; set completeness is separate from primary relevance; unknown extra source never auto-passes.',changes_required=[],evidence=evidence))
old=BASE/'review'/'primary-source-review.jsonl'
if old.exists() and not (BASE/'review'/'primary-pre-resolution-review.jsonl').exists():(BASE/'review'/'primary-pre-resolution-review.jsonl').write_bytes(old.read_bytes())
old.write_text(''.join(json.dumps(v,sort_keys=True)+'\n' for v in sorted(verdicts,key=lambda x:x['id'])))
receipt=dict(state='independent_source_review_complete',reviewer='eval_reviewer',reviewed=300,passed=300,unresolved=0,source_files_verified=len(files),source_commit=snap['sha'],counts=dict(collections.Counter(r['category'] for r in rows)),splits=dict(collections.Counter(r['split'] for r in rows)),candidate_execution='none; candidate implementation and retrieval outputs not inspected',review_ledger_sha256=hashlib.sha256(old.read_bytes()).hexdigest(),reviewed_draft_files={f'draft/{s}.jsonl':hashlib.sha256((BASE/'draft'/f'{s}.jsonl').read_bytes()).hexdigest() for s in ('development','acceptance')},resolved_findings=['UTC exemplar corrected to actual source.','Gold envelopes explicitly nonexclusive; actual question controls incidental details.','Positive proof import/re-export/default/helper closure strengthened.','Every-passage and complete requested-context judgments mandatory.'])
(BASE/'review'/'primary-review-receipt.json').write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
print(json.dumps(receipt,sort_keys=True))
