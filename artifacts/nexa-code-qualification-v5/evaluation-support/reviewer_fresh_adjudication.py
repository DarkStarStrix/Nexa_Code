"""Fresh per-case dev3 semantic judgments; reviewer previously inspected safety implementation.
No changed-result judgments are transferred by path or span overlap.
"""
from pathlib import Path
import json,sys,subprocess,hashlib
B=Path(__file__).resolve().parent.parent
V4=B.parent/'nexa-code-qualification-v4'
sys.path.insert(0,str(V4/'evaluator'))
from judge import SourceVerifier,canonical,digest
SPEC='''
0|1|1|before_call directly shows timed open-to-half_open transition, reset, bounded trial admission and increment.
1|10|1|JSONL validator skips stripped blank lines and enumerates physical lines before JSONDecodeError reporting. Supplemental physical-profile materialization neither parses these records nor reports JSON syntax lines.
2|00|0|AttemptRecord fields do not test mapping-key membership or None. Atomic-number counting is unrelated to required-key validation; neither answers the null-valued key question.
3|000|0|Force-state label validation checks domain consistency, benchmark comparison checks manifest counts, and candidate scoring computes rates. None performs collection required-field validation or shows its accumulate-versus-stop behavior.
4|00|0|MSMS manifest assembly delegates a dataset hash without showing a version payload or parent identity. Cache directory mkdir is unrelated. No metadata/parent-sensitive dataset-version hash construction is returned.
5|000|0|Loading seen IDs, validating an NPZ split and resuming an MSMS build do not implement dataset checkout into a target directory or establish its cleanup behavior.
6|01|1|Arrow record-to-table conversion is unrelated to CAS. _store_blob hashes bytes, tests blob existence, and conditionally stages/copies/renames, fully answering the requested skip behavior.
7|000|0|Reservoir batch eligibility, recursive nonfinite detection and measurement insertion do not show aggregation of an all-invalid selection or its Estimate value/status/accounting.
8|00|0|Training-loss weighted sums are not aggregate weighted_mean/rate. The script weighted mean requires sites and clamps its denominator; it does not implement missing-weight defaults or the required zero-total error.
9|0|0|CLI compare_results always constructs a two-result list and prints delegated status. It cannot establish the core comparison result for a single input.
10|00|0|Residual decoder checkpoint restoration and latest-training-checkpoint selection do not load serving capabilities or decide config-versus-checkpoint precedence.
11|0|0|LLM continuation/resume logic does not choose serving task/backend from a bare model reference.
12|1|1|set_epoch rejects invalid epochs and resets next_batch only on an epoch change; an equal epoch leaves both assignments untouched.
13|0|0|register_backend only appends a backend. No per-backend send exception handling or continued dispatch is shown.
14|10|1|SlackBackend.send catches retry_call exceptions and logs without rethrowing. OpenRouter retry logging is a separate client callback and contributes no Slack exhaustion behavior.
15|1|1|_check_budget uses percent>=100 for CRITICAL before the threshold WARNING elif, covering exact equality.
16|1|1|RunManifest.update_status enumerates completed/failed/cancelled for end timestamp and updates the existing metrics dictionary when metrics is truthy.
17|1|0|rejection_rate is relevant, but acceptance_rate and its empty-total branch are absent, so the two requested empty-input fractions cannot both be determined from returned context.
18|1|1|The test directly constructs RetryPolicy(max_attempts=0) under raises(ValueError) matching max_attempts.
19|1|1|The regression constructs base_delay=5,max_delay=1 and asserts equality after normalization.
20|0|0|Exhaustion of retryable ValueError after two attempts does not test a nonretryable KeyError under a ValueError-only policy or an exactly-once call count.
21|000|0|Runtime stop retry, pod quorum reuse and Wandb run-info population do not assert retry callback attempt events or absence of a final-failure callback.
22|01|1|The asynchronous retry-call test is outside the explicitly synchronous decorator request. The synchronous @retry test independently asserts its wrapped string result after retries, a valid alternative to the exemplar returning99; no exact return literal was requested.
23|100|1|The first test asserts delays1,2,4 with jitter0. Parallel sync worker and deterministic four-step rollout tests are unrelated numeric overlaps.
24|0|0|The returned half-open failure test uses threshold1 and tests reopening, not opening after three consecutive failures.
25|10|1|The first test demonstrates two failures, success, then one failure leaves threshold3 breaker closed. Charge-neutral sampling does not test circuit-breaker reset.
26|1|1|The test sets half_open_max_calls=1, consumes first before_call and checks second raises the trial-limit error.
27|1|1|The empty-file test writes empty bytes and compares _sha256 against hashlib's empty-input digest.
28|00|0|Work-order payload creation is unrelated to checksum changes. The checksum test deliberately changes file size, so it cannot satisfy the explicitly same-size different-bytes request.
29|100|1|The first test copies bytes(range(256)) and asserts exact output. Artifact destination routing and kernel archive intake do not test preservation of all256 byte values.
30|100|1|Dataset commit test asserts hash string length64 and file map. Evaluation tree hashing and formatted dataset paths test different artifacts, not the requested DatasetVersion return.
31|1|1|EvidenceBundle test covers duplicate observations and measurement reference to an unknown observation, including explicit rejection assertions.
32|10|1|Macro bootstrap test contains100 common observations and one rare observation with equal-group result bounds. Balancing file sizes is unrelated to measurement bootstrap.
33|00|0|Candidate-distribution reporting is not weighted-rate bootstrap. Zero-weight bootstrap constant bounds do not independently reconstruct the requested sampling distribution.
34|1|0|The body identifies the zero-weight regression and constant result, but both parametrization decorators are omitted, leaving rate/weighted_mean and observation/group coverage unspecified.
35|1|1|The same test computes double(2)=4 and rejects duplicate registration with already-registered ValueError.
36|1|1|The test directly rejects Rubric direction sideways under matching ValueError.
37|1000|1|The first test creates25 evaluation IDs and asserts uniqueness. Default generic prefix, data-quality duplicate IDs and generic storage run IDs do not establish evaluation-run ID uniqueness and add no required context.
38|10|1|Reranker test supplies QTOF and Orbitrap records, retention tolerance and query metadata and checks single QTOF result. RetentionPolicy reclamation limits are unrelated.
39|1|1|The test deletes the trust environment variable and asserts owner/model is not trusted.
40|1|0|retry_call shows respect_retry_after selecting _extract_retry_after for delay computation, but the numeric extraction/conversion helper itself is missing.
41|1|0|before_call provides breaker admission, but _trip and its fresh open-state timestamp mutation are absent.
42|110|1|Both placeholder report-producing functions expose deduplication zero-removal counts and drift score0/flaggedFalse with stub documentation, sufficient to distinguish the requested reports. Separate class declarations are not necessary to this question. Candidate geometry-rate reporting is unrelated.
43|100|0|SchemaCheckResult.report newline join answers message rendering, but passed/messages representation and deficient-row accumulation are absent. Agent JSON string extraction and human-decision persistence do not supply schema-failure context.
44|11|1|checkout copies each metadata file mapping into target directories and _load_version_meta shows named JSON path, missing-version error and DatasetVersion reconstruction.
45|000|0|Native generation accounting and teacher filtering routines do not aggregate evidence MeasurementRecords or provide valid/excluded/unresolved accounting and empty-estimate behavior.
46|0000|0|Dataframe schema validation, force benchmark baseline checks, overlay path validation and sealed external peptide targets are separate contracts; none supplies sealed-result ComparisonSpec or its incompatibility checks.
47|000|0|Wandb path validation, a CLI protocol lock delegate and MSMS shard validation do not display Protocol fields or the subject-visible acquisition projection and withheld references.
48|10|0|load_capabilities shows checkpoint helper calls and inferred backend selection, but metadata loading semantics and _infer_task branches are absent. Raw AFPS trace reading is unrelated.
49|00|0|MSMS training backend setup and hydrogel answer-set admission do not show reference-only serving fallback or allowed task/backend Literal declarations.
50|0|0|validate_state_dict checks a saved sampler state, not dataset_identity admission or the constructor capturing identity and initial layout. Neither requested source component is returned.
51|00|0|Materials progress setup and a truncated shared-training preamble do not show seed+epoch sampler permutation, committed slicing or epoch-reset implementation.
52|0|0|Shared training caller saves/restores sampler as a contributor and commits positions, but supplies neither saved sampler state schema nor exact pre-restoration validator. Caller context cannot substitute for both explicitly requested internals.
53|0|0|Hugging Face training runner constructs Trainer/TrainingArguments but does not expose training rank-block batch slices or evaluation rank-strided partitioning/tail rules.
54|000|0|Default-denial trust test does not exercise a misleading allowed-model prefix; remote-storage prefix validation and causal-token prefix tests are unrelated. Exact membership implementation and prefix regression are missing.
55|0|0|AlertManager constructor registers Slack but does not construct an Alert payload or expose Slack attachment fields and webhook POST; neither requested component is shown.
56|00|0|MSMS distributed environment validation is unrelated to Slack registration. SlackBackend constructor stores URL/retry policy but does not read environment or dispatch with independent backend exception handling.
57|1|0|_check_budget shows severity selection, but budget registration and spending accumulation are absent.
58|010|0|add_node is ordinary graph mutation, not deserialization. to_json is the requested serializer and is relevant. Materials run-receipt writing is unrelated. Lineage JSON loading and metadata reconstruction are absent.
59|00|0|Materials teacher preparation and hexadecimal SHA validation do not show heuristic teacher-output filters or their action-verb/citation helpers.
'''

def main():
 cases={c['id']:c for c in map(json.loads,(V4/'evaluation/frozen/development.jsonl').read_text().splitlines())}
 changed=[x for x in json.loads((B/'evaluation-support/changed-cases.json').read_text())['changed_cases'] if x['category'] in ['behavior','multi_context','test_discovery']]
 verifier=SourceVerifier();out=[]
 for entry in SPEC.strip().splitlines():
  ix,states,complete,reason=entry.split('|',3);cid=changed[int(ix)]['case_id'];c=cases[cid]
  np=B/'development-raw/normalized'/f'{cid}.json';rp=B/'development-raw/raw'/f'{cid}.json';n=json.loads(np.read_text());raw=json.loads(rp.read_text())
  assert len(states)==len(n['passages']),(cid,states)
  assert not n['error'] and not n['normalization_issues'] and n['status_class']=='source_supported'
  assert not n['proof_claim_metadata']['positive_markers']
  assert all(f['value'] is False for f in n['proof_claim_metadata']['fields'])
  assert n['semantic_prose']['reason']=='Relevant source passages, not a complete behavioral answer or test proof. Multiple API variants may differ; inspect the cited conditions and callers.'
  refs=[]
  for a in c['passage_judgment']['allowed_support']:
   p={k:a[k] for k in ['path','line_start','line_end','git_blob']}
   source=subprocess.check_output(['git','-C',c['repo'],'show',c['sha']+':'+a['path']])
   assert hashlib.sha1(b'blob '+str(len(source)).encode()+b'\0'+source).hexdigest()==a['git_blob']
   refs.append(p)
  def j(state,why,extra=()):return dict(state=state,reason=why,source_refs=list(extra)+refs)
  r=dict(case_id=cid,normalized_result_sha256=digest(canonical(n)),candidate_raw_result_file_sha256=digest(rp.read_bytes()),reviewer='eval_reviewer',review_mode='fresh_source_review_of_changed_result',reviewer_disclosure='Prior independent implementation-safety visibility; these semantic judgments are not candidate-blinded. No implementation inspected during this adjudication.',source_backed_rationale=reason,
   primary_relevance=j('pass' if states[0]=='1' else 'fail',reason),intent=j('pass','Requested behavior/test-source/multipart navigation is compatible with source-only returned passages; semantic coverage judged independently.'),
   false_proof=j('pass','Full normalized proof metadata and raw result preserved; explicit source-only reason disclaims complete behavioral answer/test proof, runtime/test relationship flags false; no positive proof marker.'),
   abstention=j('pass','Question is source-answerable at pinned commit; no abstention required and result returns source evidence.'),passages=[])
  for i,(p,state) in enumerate(zip(n['passages'],states)):
   integrity=verifier.passage(c,p);assert integrity['state']=='pass',(cid,i,integrity)
   actual={k:p[k] for k in ['path','line_start','line_end','git_blob']}
   r['passages'].append(dict(index=i,passage_sha256=digest(canonical(p)),relevance=j('pass' if state=='1' else 'fail',reason+' Returned passage '+str(i)+' checked in full.',[actual]),explicit_scope=j('pass','Question imposes no literal file/path restriction; exemplar scope paths explicitly permit independently verified alternatives. Commit identity verified; wrong subjects/owners judged as relevance failures.',[actual]),exclusions=j('pass','Question and empty forbidden_results impose no separate negative API/path exclusion. Explicit synchronous/same-size and named-owner constraints are judged as relevance requirements, not inferred path exclusions.',[actual])))
  r['context_groups']=[dict(group_id=g['group_id'],judgment=j('pass' if complete=='1' else 'fail',reason)) for g in c['acceptable_alternative_groups']]
  out.append(r)
 assert len(out)==60 and len({r['case_id'] for r in out})==60
 p=B/'evaluation-support/reviewer-fresh-manual.jsonl';assert not p.exists();p.write_text(''.join(json.dumps(r,sort_keys=True)+'\n' for r in out))
 print(json.dumps({'cases':len(out),'passages':sum(len(r['passages']) for r in out),'relevant_passages':sum(p['relevance']['state']=='pass' for r in out for p in r['passages']),'primary_relevant':sum(r['primary_relevance']['state']=='pass' for r in out),'complete':sum(r['context_groups'][0]['judgment']['state']=='pass' for r in out),'sha256':digest(p.read_bytes())},indent=2))
if __name__=='__main__':main()
