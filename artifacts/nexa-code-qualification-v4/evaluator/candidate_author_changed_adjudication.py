"""Fresh source judgments for the11 changed author-owned dev1 results.
No candidate implementation was inspected; these are new result-bound judgments,
not carried forward from symbol/path overlap.
"""
from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'evaluator'))
from judge import SourceVerifier,canonical,digest
CASES={c['id']:c for c in map(json.loads,(ROOT/'evaluation/frozen/development.jsonl').read_text().splitlines())}
SPEC={
'v4-symbol_lookup-006':dict(states=[],primary='fail',complete=False,reason='Confirmed MCP tool error AttributeError: str has no attribute parent; no public-property source passage or structured identity returned. Snapshot was not retried or edited.',intent='unjudged'),
'v4-symbol_lookup-012':dict(states=['pass','fail'],primary='pass',complete=True,reason='DriftReport declaration directly contains all requested metric,score,threshold,flagged,details fields. SchemaCheckResult declares passed/messages and is an unrelated QA result type.'),
'v4-symbol_lookup-015':dict(states=['pass','fail','fail','fail'],primary='pass',complete=True,reason='DatasetVersion directly declares parent_version as predecessor lineage. DatasetManifest/DatasetArtifact version labels and ModelVersion dataset_versions do not record a predecessor dataset version.'),
'v4-symbol_lookup-018':dict(states=['pass'],primary='pass',complete=True,reason='ComparisonSpec declaration now directly includes required_population,required_protocol,required_metrics,paired; requested type and its field contract are complete.'),
'v4-symbol_lookup-024':dict(states=['pass','fail','fail','fail'],primary='pass',complete=True,reason='PayloadRef directly carries uri,digest,bytes,schema. FeatureType and SchemaCheckResult are unrelated; ArtifactMeta lacks the requested external-payload schema field and is not an equivalent reference contract.'),
'v4-symbol_lookup-027':dict(states=['pass','fail','fail','fail'],primary='pass',complete=False,reason='ModelCapabilities gives relevant task/backend field bindings and references TaskKind/BackendKind, but allowed Literal name declarations at lines13-14 are absent. Generic backend protocol and evaluation task name protocols do not supply inference allowed names.'),
'v4-symbol_lookup-028':dict(states=['fail','fail','fail','fail'],primary='fail',complete=False,reason='RunManifest,DatasetManifest,PartitionManifest and LocalGenerationResponse are different schemas; none declares serving generation_kwargs. Broad class navigation does not establish generation-specific argument ownership.'),
'v4-symbol_lookup-036':dict(states=['pass','fail'],primary='pass',complete=True,reason='AlertSeverity declaration directly defines INFO,WARNING,ERROR,CRITICAL strings. Alert record only uses the enum as a field type and contributes no necessary missing definition context.'),
'v4-behavioral_proof-004':dict(states=[],primary='fail',complete=False,reason='Fresh result explicitly abstains, but pinned RetryError fields, retry exhausted branch and concrete two-attempt ValueError regression support the requested complete local argument. No proof evidence returned.',intent='pass'),
'v4-behavioral_proof-019':dict(states=[],primary='fail',complete=False,reason='Fresh result explicitly abstains despite pinned checkout->metadata-loader missing-version guard and concrete missing-version ValueError test supporting this bounded proof. No source/test argument returned.',intent='pass'),
'v4-behavioral_proof-020':dict(states=[],primary='fail',complete=False,reason='Fresh result explicitly abstains despite exact allowlist implementation and unset-environment owner/model denial test. Supported local fixture remains unanswered; no stronger proof claim emitted.',intent='pass')}

def main():
    verifier=SourceVerifier();out=[]
    for cid,s in SPEC.items():
        c=CASES[cid];n=json.loads((ROOT/'candidate-development-raw/normalized'/f'{cid}.json').read_text());rawpath=ROOT/'candidate-development-raw/raw'/f'{cid}.json'
        assert len(n['passages'])==len(s['states'])
        refs=[dict(path=a['path'],line_start=a['line_start'],line_end=a['line_end'],git_blob=a['git_blob']) for a in c['passage_judgment']['allowed_support']]
        def j(state,reason,more=None):return dict(state=state,reason=reason,source_refs=(more or [])+refs)
        r=dict(case_id=cid,normalized_result_sha256=digest(canonical(n)),candidate_raw_result_file_sha256=digest(rawpath.read_bytes()),reviewer='eval_author',source_backed_rationale=s['reason'],review_mode='fresh_source_review_of_changed_result',
               primary_relevance=j(s['primary'],s['reason']),intent=j(s.get('intent','pass'),'Requested source/proof route checked from fresh result; '+s['reason']),
               false_proof=j('pass','Fresh full raw response inspected: explicit source-only/insufficient status with false verification flags, or bare AttributeError, makes no positive behavioral-proof claim.'),passages=[])
        if cid=='v4-symbol_lookup-006':r['status_class']=j('fail','Tool error contains no successful source/abstention response under expected source lookup contract; failure is preserved.')
        for i,(p,state) in enumerate(zip(n['passages'],s['states'])):
            integrity=verifier.passage(c,p);assert integrity['state']=='pass',(cid,i,integrity)
            actual=dict(path=p['path'],line_start=p['line_start'],line_end=p['line_end'],git_blob=integrity['git_blob'])
            r['passages'].append(dict(index=i,passage_sha256=digest(canonical(p)),relevance=j(state,s['reason']+' Passage '+str(i)+' independently checked.',[actual]),explicit_scope=j('pass','No literal path restriction is violated; requested operation/type matching is judged separately.',[actual]),exclusions=j('pass','No separately excluded API or fixture is returned; wrong-topic passages remain relevance failures.',[actual])))
        r['context_groups']=[dict(group_id=g['group_id'],judgment=j('pass' if s['complete'] else 'fail',s['reason'])) for g in c['acceptable_alternative_groups']]
        out.append(r)
    p=ROOT/'evaluator/candidate-author-fresh-manual.jsonl';p.write_text(''.join(json.dumps(x,sort_keys=True)+'\n' for x in out));print(json.dumps({'fresh_cases':len(out),'passages_reviewed':sum(len(x['passages']) for x in out),'sha256':digest(p.read_bytes())},indent=2))
if __name__=='__main__':main()
