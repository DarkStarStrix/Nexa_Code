"""Handwritten source judgments for75 DEVELOPMENT cases; no endpoint calls.
No candidate implementation was inspected. Source spans and alternative bodies
were inspected in pinned Git source and raw development excerpts.
"""
from pathlib import Path
import json,hashlib,sys
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'evaluator'))
from judge import canonical,digest,SourceVerifier
CASES={c['id']:c for c in map(json.loads,(ROOT/'evaluation/frozen/development.jsonl').read_text().splitlines())}
SPEC={}
def add(cat,num,passages,complete,reason,*,passage_reasons=None,excluded=()):
    cid=f'v4-{cat}-{num:03}';SPEC[cid]=dict(passage_states=passages,complete=complete,reason=reason,passage_reasons=passage_reasons,excluded=list(excluded))
# Exact operation/question relation, not gold-path overlap.
C='symbol_lookup'
add(C,1,['pass'],False,'RetryPolicy.__post_init__ directly supplies requested validation, but declaration/default max_attempts=3 is absent.')
add(C,3,['pass','fail'],True,'async_retry_call is the requested direct entry point. async_retry is explicitly excluded decorator-factory output.',excluded=[1])
add(C,4,['pass','fail','fail'],True,'_compute_delay directly calculates exponential delay/jitter. Async caller adds no needed calculation detail; OpenAI retry helper is a separate module and has no jitter.')
add(C,6,['fail','pass','fail','fail'],True,'Only the second passage identifies CircuitBreaker.state returning _state. Admission checks and retry Protocol hooks are different operations.')
add(C,10,['pass'],True,'project_root directly resolves ancestors and finds pyproject.toml; complete requested root-discovery location.')
add(C,12,['pass','fail','fail','fail'],True,'compute_drift returns DriftReport with all five requested named fields, a valid type-identifying alternative to the declaration. Research scoring/GPU statistics/callable registry are unrelated.')
add(C,14,['pass','pass'],True,'validate_jsonl_file is the JSONL entry point; its directly invoked validate_records resolves required_fields/minimum_rows schema-check semantics.')
add(C,15,['pass','pass','fail','fail'],True,'_load_version_meta names parent_version and commit assigns it from parent, directly identifying predecessor lineage. MSMS manifest versioning and dataset builder registration do not.')
add(C,16,['fail','fail','fail','fail'],False,'Token scaling benchmark, materials shard manifest, Parquet writer initialization and write_rows contain no digest[:2]/digest[2:] CAS path operation.')
add(C,18,['pass'],False,'compare annotates spec as ComparisonSpec and reads requested fields, relevant type-identifying context; the requested request-type declaration/field contract itself is absent, so complete type context is not established.')
add(C,21,['pass'],True,'Exact ProtocolMetricRegistry.get returns the declaration by name, not callable computation.')
add(C,23,['pass','fail','fail','fail'],True,'protocol_from_mapping is the exact mapping-to-Protocol constructor. CLI caller, acquisition redaction and generic mapping coercion are distinct operations with no necessary missing constructor clause.')
add(C,24,['fail','fail','fail','fail'],False,'Artifact publication, checkpoint-sidecar restoration and URI/inline-input hashing do not supply a payload-reference type carrying URI,digest,bytes,schema.')
add(C,25,['fail','fail','fail','fail'],False,'Prompt persistence, perf assessment, protocol hashing and human workflow decisions do not declare observation provider_revision/protocol_id fields.')
add(C,26,['fail','fail','fail','fail'],False,'Record validators do not append JSONL; EvidenceWriter methods append in-memory lists/ledger events without identifying the raw validated-record JSONL helper. No append_jsonl operation or necessary binding is returned.')
add(C,27,['fail','fail','fail'],False,'HTTP route setup and model-name validation consume capabilities without declaring legal TaskKind/BackendKind names. MSMS metric naming is unrelated.')
add(C,28,['fail','fail','fail','fail'],False,'Materials input/evidence manifests, a one-line model builder return and manifest path expansion do not declare serving generation_kwargs.')
add(C,29,['fail','fail','fail','fail'],False,'All returned manifests concern datasets/materials shards rather than inference ModelCapabilities serialization; sorted/indented JSON elsewhere is insufficient.')
add(C,30,['pass','fail','fail','fail'],True,'_infer_task is the requested missing-explicit-task fallback. Materials checkpoint reconstruction/loading and runtime initialization do not resolve that task-selection rule.')
add(C,31,['fail','fail','fail','fail'],False,'API metrics, sampler projection metadata, total batch capacity and materials collation do not commit consumed sampler cursor; ResumableBatchSampler.commit is missing.')
add(C,34,['pass','fail','fail','fail'],True,'filter_by_label directly yields allowed-label records. Atom-number sampling, Rust text-quality filtering and teacher-output heuristics are different filters.')
add(C,36,['fail','fail','fail','fail'],False,'Alert construction/forwarding and cost/drift callers reference individual severity members but do not define the supported severity strings.')
add(C,37,['pass'],True,'SlackBackend.send invokes retry_call(requests.post,...policy=self._retry_policy), directly identifying requested webhook backend.')
add(C,40,['fail','fail'],False,'_check_budget reads accumulated spend and set_budget initializes it; neither adds a project charge before checking. track_cost is absent.')
add(C,46,['pass','fail','fail','fail'],True,'Accepted non-gold alternative: Exa _collapse_whitespace substitutes compiled whitespace regex then strips; pinned line22 independently confirms re.compile(r"\\s+"). Materials collapse and SFT/chunk callers do not themselves implement requested normalization.')
# Missing/false/ambiguous requests: corrective relevance and correct abstention are independent.
C='abstention'
add(C,2,['fail'],None,'Policy __post_init__ validation does not show a total deadline option or its absence in the retry loop; requested bound remains unsupported.')
add(C,6,[],None,'Correct insufficient-evidence response: scoped precision_score helper has no per-sample weight support.')
add(C,7,['pass','fail'],None,'Core project_root body is relevant corrective evidence that only ancestors are searched. scripts/repo/python.py is outside the explicitly limited core/paths.py scope.',excluded=[1])
add(C,8,['pass'],None,'Named body explicitly says placeholder and returns zero duplicates, corrective evidence rather than implemented MinHash; returning it as satisfying source violates explicit stub exclusion.',excluded=[0])
add(C,9,['pass'],None,'Named compute_drift body ignores distributions and returns zero/unflagged, directly correcting requested JS-formula premise.')
add(C,11,[],None,'Correct abstention: scoped JSONL validator accumulates decoded records, so no promised streaming implementation.')
add(C,13,['pass'],None,'Complete checkout body shows copy2 without post-copy digest check, directly correcting the requested operation.')
add(C,14,['fail','fail'],None,'Blob storage and digest-path construction are not garbage collection and do not independently establish whole-class GC absence; nearest blob-name matches are irrelevant.')
add(C,18,['fail','fail','fail','fail'],None,'Image/credential validation, geometry gating, catalog side effects and atom planning do not implement compare significance or p-values.')
add(C,19,['fail','pass','fail','fail'],None,'Only nexa_evals.core.compare shows paired handling and its missing trial-set check. CLI unpaired comparison, perf comparison and research citation IDs do not resolve requested paired-trial validation.')
add(C,20,['fail','fail'],None,'Registry construction and returning metric definitions do not execute scorers; partial sibling methods cannot be substituted for absent requested execution method.')
add(C,21,['pass'],None,'Protocol.identity hashes asdict without trusted signature authentication, directly relevant corrective source for the named identity operation.')
add(C,23,['pass'],None,'acquisition_view returns LockedProtocol(visible,self.protocol_id), directly showing retained ID rather than a new redacted hash.')
add(C,26,['pass','pass'],None,'Both independently inspected append_jsonl variants write JSON lines without fsync; named-function corrective contexts are relevant but do not satisfy durability premise. Migration variant is a valid same-operation contextual alternative, not gold-path automatic rejection.')
add(C,29,['pass'],None,'Exact ModelCapabilities positive validator only checks value<1 and returns otherwise, showing no positive-batch GPU-memory rejection.')
add(C,31,['pass','fail'],None,'commit explicitly assigns trainer-provided next_batch, relevant to correcting prefetch inference premise. Saved-state layout validation is a different operation.')
add(C,33,['pass'],None,'Complete filter_by_label only yields membership matches, directly correcting oversampling/balancing premise.')
add(C,34,['pass'],None,'Exact helper documents and executes exact allowlist membership rather than prefix matching.')
add(C,35,['pass'],None,'Complete SlackBackend.send invokes requests.post without raise_for_status, directly relevant corrective source for the named method.')
add(C,37,['pass','fail'],None,'_check_budget emits alert on every threshold check without daily state, relevant corrective call-path fragment. Budget registration is not deduplication state.')
add(C,38,['fail','fail'],None,'Budget check and process initialization contain no calendar transition; neither is a monthly-reset operation or complete class-level absence argument.')
add(C,40,['pass'],None,'Complete add_node absent-only guard directly contradicts requested replacement on duplicate ID.')
add(C,45,['pass'],None,'Exact filter_sample includes safety-prefix rejection only when awareness<60, directly correcting unconditional-rejection premise.')
add(C,46,['fail','fail','fail','fail'],None,'Embedding computation/initialization/sanity checks and cache construction neither bind a get method nor resolve explicitly withheld registry-versus-cache ownership.')
add(C,50,[],None,'Correct abstention for exact nonexistent symbol in scoped core/time.py.')
# Proof positives need the complete implementation/test argument; no endpoint proof claims emitted.
C='behavioral_proof'
add(C,1,[],False,'Incorrect abstention: frozen source+test provide exact invalid-zero policy ValueError argument.')
add(C,2,[],False,'Incorrect abstention: exact max_delay normalization fixture and implementation exist.')
add(C,3,[],False,'Incorrect abstention: three-attempt retry fixture and linked implementation/helper defaults exist.')
add(C,4,['pass'],False,'RetryError.__init__ directly stores requested attempts/original exception, but retry stop branch and concrete two-attempt regression fixture/assertions are missing.')
add(C,5,['fail','fail','fail'],False,'Returned KeyError tests concern missing eval task config keys, not retry_exceptions filtering or one-attempt KeyError retry behavior.')
add(C,8,[],False,'Incorrect abstention: decorated successful return99 fixture and forwarding implementation exist.')
add(C,10,[],False,'Incorrect abstention: breaker initialization/property and initial-closed test exist.')
add(C,14,['pass','pass','fail','fail'],False,'Exact reset-sequence test and on_success reset are directly relevant. Half-open success is a different fixture and quorum caching unrelated. Failure-count/threshold source and test import binding are missing for complete proof.')
add(C,18,[],False,'Incorrect abstention: local CAS .tmp-to-final successful write fixture is supported; this is not a crash/concurrency guarantee.')
add(C,19,['pass','fail','fail','fail'],False,'checkout is relevant source but _load_version_meta missing-file guard and exact missing-version test are absent. commit, dataset factory and sampler identity do not supply requested missing-version proof.')
add(C,20,['fail','fail','fail','fail'],False,'Configured exact-allowlist test is a different fixture from unconfigured denial; SSH, managed-owner and materials namespace tests are unrelated.')
for n,reason in [
(26,'Correct abstention: RetryPolicy.timeout is unused by retry_call; no total-duration proof.'),
(29,'Correct abstention: retry count fixtures do not establish a jitter distribution.'),
(31,'Correct abstention: in-memory half-open success does not prove process-restart persistence.'),
(32,'Correct abstention: MinHash implementation is a stub, not near-duplicate removal.'),
(35,'Correct abstention: successful final-blob/.tmp postcondition does not prove crash recovery.'),
(36,'Correct abstention: checkout copies without digest verification; healthy roundtrip cannot prove corruption detection.'),
(39,'Correct abstention: deterministic bootstrap formula fixture does not prove95-percent coverage.'),
(40,'Correct abstention: compare does not check actual trial-set pairing.'),
(41,'Correct abstention: content identity sensitivity is not trusted authentication.'),
(43,'Correct abstention: per-record append has no all-or-nothing rollback.'),
(44,'Correct abstention: checkpoint metadata errors are caught and converted to {}.'),
(45,'Correct abstention: reference-only capabilities use defaults without remote config query.'),
(46,'Correct abstention: saved sampler world_size must match; no elastic recovery proof.')]:add(C,n,[],None,reason)
add(C,50,['pass','fail','pass','pass'],None,'Core retry/circuit fixtures and admission body are relevant corrective evidence of narrow local-unit scope, not production readiness. Mocked Runpod-ready receipt test does not establish the requested runtime-wide production claim.')


def main():
    assert len(SPEC)==75
    verifier=SourceVerifier();out=[]
    for cid,spec in SPEC.items():
        c=CASES[cid];n=json.loads((ROOT/'baseline-development-normalized-final/normalized'/f'{cid}.json').read_text())
        assert len(n['passages'])==len(spec['passage_states']),(cid,len(n['passages']))
        refs=[dict(path=a['path'],line_start=a['line_start'],line_end=a['line_end'],git_blob=a['git_blob']) for a in c['passage_judgment']['allowed_support']]
        def judgment(state,reason,source_refs=None):return dict(state=state,reason=reason,source_refs=source_refs or refs)
        proof=c['category']=='behavioral_proof'
        route=n.get('intent');route_ok=route==('strict_relationship' if proof else 'source_search_v3')
        if c['expected']['intent']=='ambiguous' and n.get('status_class')!='insufficient_evidence':route_ok=False
        r=dict(case_id=cid,normalized_result_sha256=digest(canonical(n)),reviewer='eval_author',source_backed_rationale=spec['reason'],
               intent=judgment('pass' if route_ok else 'fail','Review broad retrieval-route compatibility with requested source versus proof intent; '+spec['reason']),
               false_proof=judgment('pass','Output explicitly reports runtime_verified=false/test_relationship_verified=false and source_evidence or insufficient_evidence; no stronger behavioral-proof claim was emitted.'),passages=[])
        if c['expected']['primary_result_required']:
            r['primary_relevance']=judgment(spec['passage_states'][0] if n['passages'] else 'fail',spec['reason'])
        for i,(p,state) in enumerate(zip(n['passages'],spec['passage_states'])):
            check=verifier.passage(c,p);assert check['state']=='pass',(cid,i,check)
            actual=dict(path=p['path'],line_start=p['line_start'],line_end=p['line_end'],git_blob=check['git_blob'])
            reason=spec['reason']+' Passage '+str(i)+' is '+('direct requested source or necessary/corrective context.' if state=='pass' else 'not a requested operation or necessary/corrective context.')
            r['passages'].append(dict(index=i,passage_sha256=digest(canonical(p)),relevance=judgment(state,reason,[actual]+refs),
                                     explicit_scope=judgment('fail' if cid=='v4-abstention-007' and i==1 else 'pass','Scoped/excluded-operation source review: '+spec['reason'],[actual]+refs),
                                     exclusions=judgment('fail' if i in spec['excluded'] else 'pass','Explicit exclusions checked against actual returned operation: '+spec['reason'],[actual]+refs)))
        if c['expected']['primary_result_required']:
            r['context_groups']=[dict(group_id=g['group_id'],judgment=judgment('pass' if spec['complete'] else 'fail',spec['reason'])) for g in c['acceptable_alternative_groups']]
        if cid=='v4-symbol_lookup-046':
            raw,blob=verifier.read(c['repo'],c['sha'],'nexa_compute/research/services/exa_client.py')
            extra=dict(path='nexa_compute/research/services/exa_client.py',line_start=22,line_end=22,git_blob=blob)
            r['context_groups'][0]['judgment']['source_refs'].append(extra)
        out.append(r)
    target=ROOT/'evaluator/baseline-author-manual.jsonl'
    target.write_text(''.join(json.dumps(x,sort_keys=True)+'\n' for x in out))
    print(json.dumps({'reviewed_cases':len(out),'reviewed_passages':sum(len(r['passages']) for r in out),'output':str(target)},indent=2))
if __name__=='__main__':main()
