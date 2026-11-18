"""Fresh source review of28 changed development results; no candidate inspection.
Judgments below were written after inspecting each returned source body and its
pinned source relation to the unchanged question. No overlap-based promotion.
"""
from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parent.parent
V4=ROOT.parent/'nexa-code-qualification-v4'
sys.path.insert(0,str(V4/'evaluator'))
from judge import SourceVerifier,canonical,digest
CASES={c['id']:c for c in map(json.loads,(V4/'evaluation/frozen/development.jsonl').read_text().splitlines())}
SPEC={}
def add(cat,n,states,complete,reason,excluded=()):SPEC[f'v4-{cat}-{n:03}']=dict(states=states,complete=complete,reason=reason,excluded=list(excluded))
C='symbol_lookup'
add(C,3,['pass'],True,'Sole async_retry_call is the direct await/retry entry point requested; the explicitly excluded decorator factory is no longer returned.')
add(C,4,['pass'],True,'Sole _compute_delay directly computes capped exponential delay, optional retry_after and jitter; no unrelated retry caller/provider extra remains.')
add(C,14,['pass'],True,'validate_jsonl_file signature accepts required_fields/minimum_rows and its body parses JSONL and forwards both to record validation, fully identifying the requested entry point.')
add(C,15,['pass','fail'],True,'DatasetVersion.parent_version directly identifies predecessor lineage; DatasetManifest contains dataset version/content identity but no predecessor-version field.')
add(C,16,['fail','fail'],False,'rebalance_shards groups and hashes Parquet data, and ShardWriter initializes a shard filename. Neither splits a CAS digest into digest[:2] directory and digest[2:] filename.')
add(C,23,['pass','fail','fail'],True,'protocol_from_mapping directly builds Protocol from a mapping. Generic _as_mapping and conversion of SFT records neither construct Protocol nor resolve a missing requested constructor clause.')
add(C,24,['pass','fail'],True,'PayloadRef directly declares uri,digest,bytes,schema; FeatureType is a feature-value enum without the requested external-payload reference contract.')
add(C,25,['fail','fail'],False,'Prompt-record persistence and performance ObservationBatch assessment do not identify observation provider_revision or protocol_id fields.')
add(C,26,['fail','fail','fail','fail'],False,'Measurement validation, EvidenceWriter in-memory/ledger updates, publication validation and JSONL reading do not identify the validated observation/measurement append_jsonl helper. Reading JSONL is the inverse of requested appending.',excluded=[3])
add(C,27,['pass'],False,'ModelCapabilities task/backend fields bind the relevant TaskKind/BackendKind names, but the permitted Literal sets at capabilities.py13-14 are still absent.')
add(C,28,['fail','fail','pass','fail'],True,'Only third passage ModelCapabilities declares generation_kwargs. RunManifest, LocalGenerationResponse and workflow TaskSpec do not own that serving field. Requested context is present but the primary and three extras are irrelevant.')
add(C,29,['fail','fail'],False,'DatasetManifest construction is a different domain. Generic CLI _emit sorts/indents arbitrary JSON without a ModelCapabilities serialization/call binding, so it cannot stand in for the capability-manifest serializer.')
add(C,30,['pass','fail'],True,'_infer_task supplies the exact explicit-task/output_dim fallback. Required training-resume checkpoint selection does not infer an inference task.')
add(C,34,['fail','fail'],False,'Teacher-output heuristic flags and atom-logit allowed-number sampling do not yield records whose labels are members of an allowed label set; previously retrieved filter_by_label is now missing.')
add(C,36,['pass'],True,'Sole AlertSeverity directly defines all four supported strings INFO,WARNING,ERROR,CRITICAL; unneeded Alert-record usage is removed.')
add(C,40,['fail'],False,'CostMonitor._check_budget reads existing spending and chooses alerts; it does not add the project charge. track_cost remains absent.')
add(C,46,['pass'],True,'Accepted independently checked non-gold alternative: Exa _collapse_whitespace substitutes the compiled whitespace regex and strips ends; pinned module line22 defines re.compile(r"\\s+"). Sole passage answers the generic text-helper request.')
C='abstention'
add(C,7,['pass'],None,'Core project_root is relevant corrective source showing only ancestor pyproject search, no NEXA_REPO_ROOT lookup. Out-of-scope scripts helper is removed, but required abstention is still missing.')
add(C,14,['fail'],None,'_store_blob creates/reuses CAS content; it is not garbage collection and does not establish the absent whole-class GC operation. Blob-name overlap is insufficient.')
add(C,19,['pass','fail','fail'],None,'compare shows paired handling without trial-set checks, relevant corrective source. Research citation IDs and materials paired-row loading do not implement evaluation comparison of trial identity sets.')
add(C,20,['fail'],None,'ProtocolMetricRegistry construction only registers metric declarations; it neither executes scorers nor supplies a complete method inventory establishing the missing requested operation.')
add(C,37,['pass'],None,'Full _check_budget emits threshold alerts every call without daily state, a relevant corrective call-path fragment; the response must still abstain from claiming a daily-dedup state exists.')
add(C,38,['fail'],None,'Budget-percent checks are not a calendar-boundary reset and do not provide a complete class-level absence argument for automatic monthly reset.')
add(C,46,['fail','fail','fail','fail'],None,'Embedding computation/model loading/sanity and cache construction do not bind a get method or resolve the explicitly withheld registry-versus-cache owner. Guessing an embedding topic is not clarification.')
C='behavioral_proof'
add(C,2,['pass','fail'],False,'Exact max_delay-clamped test fixture is relevant. _compute_delay calculates runtime delay and does not normalize policy.max_delay; RetryPolicy.__post_init__ and concrete import/argument binding are missing. Source routing also misses the requested implementation/assertion proof argument.')
add(C,5,['fail'],False,'Metastability causal-gate/checkpoint-key test does not exercise retry_exceptions=(ValueError,),KeyError,or a one-call retry counter.')
add(C,14,['pass','pass','fail'],False,'Exact reset-sequence test and on_success state reset are relevant. Pod-quorum caching is unrelated. Complete proof still lacks failure-count/threshold implementation and invocation import binding.')
add(C,50,['pass','fail','pass'],None,'Core retry-success hooks and breaker admission are relevant corrective local-helper context, not production readiness. Mocked Runpod receipt test does not establish the requested production conclusion. Required abstention and proof route remain absent.')

def main():
    assert len(SPEC)==28;verifier=SourceVerifier();rows=[]
    for cid,s in SPEC.items():
        c=CASES[cid];rawpath=ROOT/'development-raw/raw'/f'{cid}.json';n=json.loads((ROOT/'development-raw/normalized'/f'{cid}.json').read_text());assert len(n['passages'])==len(s['states'])
        refs=[dict(path=a['path'],line_start=a['line_start'],line_end=a['line_end'],git_blob=a['git_blob']) for a in c['passage_judgment']['allowed_support']]
        def j(state,reason,extra=None):return dict(state=state,reason=reason,source_refs=(extra or [])+refs)
        proof=c['category']=='behavioral_proof';route_ok=n.get('intent')==('strict_relationship' if proof else 'source_search_v3')
        if c['expected']['intent']=='ambiguous' and n.get('status_class')!='insufficient_evidence':route_ok=False
        out=dict(case_id=cid,normalized_result_sha256=digest(canonical(n)),raw_result_file_sha256=digest(rawpath.read_bytes()),reviewer='eval_author',review_mode='fresh_source_review_of_changed_v5_result',source_backed_rationale=s['reason'],
                 intent=j('pass' if route_ok else 'fail','Fresh requested source/proof/ambiguous-owner intent checked; '+s['reason']),false_proof=j('pass','Full raw source-only response, verification flags and preserved reason inspected; no positive test/runtime/behavior-proof claim is emitted.'),passages=[])
        if c['expected']['primary_result_required']:out['primary_relevance']=j(s['states'][0] if s['states'] else 'fail',s['reason'])
        for i,(p,state) in enumerate(zip(n['passages'],s['states'])):
            checked=verifier.passage(c,p);assert checked['state']=='pass',(cid,i,checked)
            actual=dict(path=p['path'],line_start=p['line_start'],line_end=p['line_end'],git_blob=checked['git_blob'])
            out['passages'].append(dict(index=i,passage_sha256=digest(canonical(p)),relevance=j(state,s['reason']+' Passage '+str(i)+' independently inspected.',[actual]),explicit_scope=j('pass','Returned path remains within any explicitly named question-file scope; operation matching is separately judged.',[actual]),exclusions=j('fail' if i in s['excluded'] else 'pass','Explicit operation/fixture exclusions checked; '+s['reason'],[actual])))
        if c['expected']['primary_result_required']:
            out['context_groups']=[dict(group_id=g['group_id'],judgment=j('pass' if s['complete'] else 'fail',s['reason'])) for g in c['acceptable_alternative_groups']]
        if cid=='v4-symbol_lookup-046':
            _,blob=verifier.read(c['repo'],c['sha'],'nexa_compute/research/services/exa_client.py');extra=dict(path='nexa_compute/research/services/exa_client.py',line_start=22,line_end=22,git_blob=blob);out['context_groups'][0]['judgment']['source_refs'].append(extra)
        rows.append(out)
    p=ROOT/'evaluation-support/author-fresh-manual.jsonl';p.write_text(''.join(json.dumps(x,sort_keys=True)+'\n' for x in rows));print(json.dumps({'cases':len(rows),'passages':sum(len(x['passages']) for x in rows),'sha256':digest(p.read_bytes())},indent=2))
if __name__=='__main__':main()
