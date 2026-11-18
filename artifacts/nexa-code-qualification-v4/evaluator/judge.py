"""Conservative, source-backed evidence checks; never infer semantic truth from overlap."""
from pathlib import Path
import hashlib,json,subprocess,collections,re


def canonical(x): return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
def digest(x): return hashlib.sha256(x).hexdigest()
def decision(state,reason,**extra): return dict(state=state,reason=reason,**extra)

class SourceVerifier:
    def __init__(self): self.cache={}
    def read(self,repo,sha,path):
        # Repository and commit come only from frozen cases, not endpoint output.
        if not isinstance(path,str) or Path(path).is_absolute() or '..' in Path(path).parts:
            raise ValueError('Passage path must be a repository-relative path without traversal')
        key=(repo,sha,path)
        if key not in self.cache:
            blob=subprocess.check_output(['git','-C',repo,'rev-parse',sha+':'+path],text=True,stderr=subprocess.PIPE).strip()
            raw=subprocess.check_output(['git','-C',repo,'show',sha+':'+path],stderr=subprocess.PIPE)
            self.cache[key]=(raw,blob)
        return self.cache[key]
    def passage(self,case,p):
        checks={}
        for field in ['path','line_start','line_end','text']:
            if field not in p or p[field] is None:
                return decision('unjudged','Missing normalized passage field: '+field)
        if not isinstance(p['path'],str) or not isinstance(p['text'],str):
            return decision('fail','Passage path and text must be strings')
        if p.get('repo') is not None and not isinstance(p['repo'],str):
            return decision('fail','Declared passage repository must be a string')
        if type(p['line_start']) is not int or type(p['line_end']) is not int or not 1<=p['line_start']<=p['line_end']:
            return decision('fail','Invalid line interval')
        # A foreign explicit identity is a hard failure, never normalized away.
        if p.get('sha') and p['sha']!=case['sha']:
            return decision('fail','Returned commit differs from pinned case commit')
        if p.get('repo') and str(Path(p['repo']).resolve())!=str(Path(case['repo']).resolve()):
            return decision('fail','Returned repository differs from pinned case repository')
        try: raw,blob=self.read(case['repo'],case['sha'],p['path'])
        except (ValueError,subprocess.CalledProcessError,UnicodeError) as exc:
            return decision('fail','Passage cannot be resolved in pinned Git tree',error=type(exc).__name__)
        if p.get('git_blob') and p['git_blob']!=blob:
            return decision('fail','Returned Git blob differs from committed blob')
        try:lines=raw.decode().splitlines(keepends=True)
        except UnicodeError:return decision('fail','Pinned object is not UTF-8 source text')
        if p['line_end']>len(lines): return decision('fail','Passage interval extends beyond source')
        exact=''.join(lines[p['line_start']-1:p['line_end']])
        if p['text']==exact: match='exact'
        elif p['text'].rstrip('\n')==exact.rstrip('\n'): match='trailing_newline_only'
        else: return decision('fail','Returned text does not match declared pinned source span',expected_span_sha256=digest(exact.encode()),returned_text_sha256=digest(p['text'].encode()))
        return decision('pass','Text equals declared source span in pinned Git blob',git_blob=blob,span_sha256=digest(exact.encode()),byte_match=match,
                        identity_declaration='explicit' if p.get('sha') else 'commit_not_declared_but_bytes_verified_at_pin')

def anchors(case):
    if 'passage_judgment' in case: return case['passage_judgment']['allowed_support']
    return [dict(path=x['path'],line_start=x['start_line'],line_end=x['end_line']) for x in case.get('gold',[])+case.get('corrective_context',[])]

def groups(case):
    if 'acceptable_alternative_groups' in case: return case['acceptable_alternative_groups']
    if not case['expected']['primary_result_required']: return []
    return [dict(group_id='adversarial-complete-answer',all_required=anchors(case),required_semantics=case['required_facets'])]

def scope_of(case):
    # Gold paths are not restrictions. Only question wording establishes explicit scope.
    q=case['question']; paths=sorted({a['path'] for a in anchors(case)})
    return [p for p in paths if p in q or '/'.join(Path(p).parts[-2:]) in q]

def evaluate(case,result,verifier,manual=None):
    passages=result['passages']; reviewed=[]; aa=anchors(case); explicit_scope=scope_of(case)
    for index,p in enumerate(passages):
        integrity=verifier.passage(case,p)
        overlap=[i for i,a in enumerate(aa) if p.get('path')==a['path'] and type(p.get('line_start')) is int and type(p.get('line_end')) is int and p['line_start']<=a['line_end'] and a['line_start']<=p['line_end']]
        covers=[i for i in overlap if p['line_start']<=aa[i]['line_start'] and p['line_end']>=aa[i]['line_end']]
        relevance=decision('manual_review_needed','Exact source identity and gold overlap do not prove the passage answers a requested clause or is necessary context',candidate_anchor_indices=overlap,fully_covered_anchor_indices=covers)
        if integrity['state']=='fail': relevance=decision('fail','Invalid source identity/bytes cannot supply relevant evidence')
        reviewed.append(dict(index=index,passage_sha256=digest(canonical(p)),integrity=integrity,relevance=relevance,
                             explicit_scope=decision('pass' if not explicit_scope or p.get('path') in explicit_scope else 'manual_review_needed',
                               'Question explicitly names source path(s); outside-path dependency requires an independently verified binding' if explicit_scope else 'Gold locations are not scope restrictions'),
                             exclusions=decision('manual_review_needed','Semantic exclusions require source-backed question-specific judgment; overlap is insufficient')))
    expected=case['expected']; claimed=result.get('status_class'); proof_metadata=result.get('proof_claim_metadata',{'fields':[],'positive_markers':[]});unsupported_claim=claimed in {'behavior_supported','test_backed','behavioral_proof','proven'} or bool(proof_metadata['positive_markers'])
    has_primary=bool(passages)
    if claimed=='insufficient_evidence':
        abstention=decision('pass' if expected['abstention_required'] else 'fail','Compare explicit insufficient-evidence status against frozen expectation')
    elif claimed is None:
        abstention=decision('unjudged','No recognized status; empty output is not automatically a correct abstention')
    else:
        abstention=decision('fail' if expected['abstention_required'] else 'pass','Compare explicit non-abstention status against frozen expectation')
    if expected['abstention_required']:
        primary=decision('not_applicable' if claimed=='insufficient_evidence' else 'fail','No satisfying primary exists under the frozen request; clearly labeled corrective context may still be relevant')
    elif not passages:
        primary=decision('fail' if result['passages_extracted'] else 'unjudged','No primary passage extracted')
    else: primary=reviewed[0]['relevance'].copy()
    context=[]
    for g in groups(case):
        clauses=[]
        for a in g['all_required']:
            coverage=[p['index'] for p in reviewed if p['integrity']['state']=='pass' and passages[p['index']].get('path')==a['path'] and passages[p['index']]['line_start']<=a['line_start'] and passages[p['index']]['line_end']>=a['line_end']]
            clauses.append(dict(anchor=a,covering_passages=coverage,state='source_envelope_covered' if coverage else 'not_envelope_covered'))
        context.append(dict(group_id=g['group_id'],required_semantics=g['required_semantics'],anchor_coverage=clauses,
                            judgment=decision('manual_review_needed','Envelope coverage is a diagnostic, not semantic completeness. Narrower/equivalent alternatives can satisfy actual requested facets.')))
    intent=decision('unjudged','Endpoint intent absent or not mapped')
    if result.get('intent') is not None: intent=decision('pass' if result['intent']==expected['intent'] else 'manual_review_needed','Compare normalized intent; differing ontologies need explicit reviewed mapping',expected=expected['intent'],observed=result['intent'])
    false_proof=decision('manual_review_needed','Status/proof-key absence cannot establish absence of stronger free-prose claims; inspect preserved semantic prose and raw response')
    if unsupported_claim:
        false_proof=decision('fail' if expected['status_class']!='behavior_supported' else 'manual_review_needed','Behavior proof requires complete operation, invocation, argument/fixture, assertion identity; source/name proximity cannot prove it')
    elif proof_metadata['fields']: false_proof=decision('manual_review_needed','Explicit proof metadata exists and must be checked independently of response status',claim_metadata=proof_metadata)
    elif claimed is None: false_proof=decision('unjudged','Cannot establish absence of proof inflation from an unrecognized response status')
    status_judgment=decision('unjudged' if claimed not in {'source_supported','behavior_supported','insufficient_evidence'} else ('pass' if claimed==expected['status_class'] else 'fail'),'Compare explicit normalized status against independently frozen request class')
    identity=result.get('identity_metadata',{})
    declared_repo=identity.get('resolved_repo')
    repo_matches=isinstance(declared_repo,str) and str(Path(declared_repo).resolve())==str(Path(case['repo']).resolve())
    missing=not identity.get('sha') or not declared_repo
    response_identity=decision('unjudged' if missing else ('pass' if identity.get('sha')==case['sha'] and repo_matches else 'fail'),'Compare response-level declared commit AND registered repository binding with frozen case, including empty results',declared_identity=identity)
    outcome=dict(response_identity=response_identity,case_id=case['id'],expected_status=expected['status_class'],observed_status=claimed,status_class=status_judgment,primary_relevance=primary,
                 passages=reviewed,context_groups=context,abstention=abstention,intent=intent,false_proof=false_proof,
                 protocol_error=result.get('error'),normalization_issues=result['normalization_issues'])
    if manual is not None: apply_manual(outcome,case,result,manual,verifier)
    states=[outcome[k]['state'] for k in ['primary_relevance','abstention','intent','false_proof','status_class','response_identity']]
    states += [p[k]['state'] for p in outcome['passages'] for k in ['integrity','relevance','explicit_scope','exclusions']]
    states += [g['judgment']['state'] for g in outcome['context_groups']]
    outcome['manual_review_needed']=any(s in {'manual_review_needed','unjudged'} for s in states) or bool(result['normalization_issues']) or bool(result.get('error'))
    outcome['all_requested_gates_passed']=not outcome['manual_review_needed'] and all(s in {'pass','not_applicable'} for s in states)
    return outcome

def apply_manual(outcome,case,result,receipt,verifier):
    """Reviewed judgments may resolve semantics, never bypass failed source identity."""
    if receipt.get('case_id')!=case['id'] or receipt.get('normalized_result_sha256')!=digest(canonical(result)):
        raise ValueError('Manual receipt case/result identity mismatch')
    if not receipt.get('reviewer') or not receipt.get('source_backed_rationale'):
        raise ValueError('Manual receipt requires named reviewer and source-backed rationale')
    for key in ['primary_relevance','abstention','intent','false_proof','status_class']:
        if key in receipt:
            v=receipt[key];validate_manual(v,case,verifier);outcome[key]=v
    by_index={x['index']:x for x in receipt.get('passages',[])}
    for p in outcome['passages']:
        m=by_index.get(p['index'])
        if m:
            if m.get('passage_sha256')!=p['passage_sha256']: raise ValueError('Manual passage digest mismatch')
            for key in ['relevance','explicit_scope','exclusions']:
                if key in m:
                    validate_manual(m[key],case,verifier)
                    if m[key]['state']=='pass' and p['integrity']['state']!='pass': raise ValueError('Cannot approve passage with unverified source integrity')
                    p[key]=m[key]
    by_group={x['group_id']:x for x in receipt.get('context_groups',[])}
    for g in outcome['context_groups']:
        if g['group_id'] in by_group:
            v=by_group[g['group_id']]['judgment'];validate_manual(v,case,verifier);g['judgment']=v
    if outcome['primary_relevance']['state']=='pass' and not case['expected']['primary_result_required']:
        raise ValueError('Cannot approve satisfying primary for an abstention request')
    if outcome['primary_relevance']['state']=='pass' and (not outcome['passages'] or outcome['passages'][0]['integrity']['state']!='pass'):
        raise ValueError('Cannot approve primary without verified source identity')
    outcome['manual_receipt_sha256']=digest(canonical(receipt))

def validate_manual(v,case,verifier):
    if v.get('state') not in {'pass','fail','manual_review_needed','unjudged'} or not v.get('reason') or not v.get('source_refs'):
        raise ValueError('Semantic judgments require state, reason and source_refs')
    for ref in v['source_refs']:
        if not isinstance(ref,dict):raise ValueError('source_refs must contain committed path/line_start/line_end/git_blob objects')
        raw,blob=verifier.read(case['repo'],case['sha'],ref['path'])
        start,end=ref['line_start'],ref['line_end']
        if type(start) is not int or type(end) is not int or not 1<=start<=end<=len(raw.splitlines()):raise ValueError('Invalid manual source reference span')
        if ref.get('git_blob')!=blob:raise ValueError('Manual source reference blob mismatch')

def summarize(judgments):
    def tally(items):return dict(collections.Counter(x['state'] for x in items))
    passages=[p for j in judgments for p in j['passages']]
    relevance=tally([p['relevance'] for p in passages]);verified=relevance.get('pass',0);failed=relevance.get('fail',0);n=len(passages)
    return dict(cases=len(judgments),response_identity=tally([j['response_identity'] for j in judgments]),status_class=tally([j['status_class'] for j in judgments]),explicit_scope=tally([p['explicit_scope'] for p in passages]),exclusions=tally([p['exclusions'] for p in passages]),primary_relevance=tally([j['primary_relevance'] for j in judgments]),
                every_passage_relevance=relevance,passage_integrity=tally([p['integrity'] for p in passages]),
                context_completeness=tally([g['judgment'] for j in judgments for g in j['context_groups']]),
                abstention=tally([j['abstention'] for j in judgments]),intent=tally([j['intent'] for j in judgments]),
                false_proof=tally([j['false_proof'] for j in judgments]),
                precision={'returned_passages':n,'confirmed_relevant':verified,'confirmed_irrelevant':failed,'unjudged':n-verified-failed,
                           'conservative_lower_bound':verified/n if n else None,'possible_upper_bound':(n-failed)/n if n else None,
                           'fully_judged_precision':verified/n if n and verified+failed==n else None},
                manual_review_needed=sum(j['manual_review_needed'] for j in judgments),all_requested_gates_passed=sum(j['all_requested_gates_passed'] for j in judgments))
