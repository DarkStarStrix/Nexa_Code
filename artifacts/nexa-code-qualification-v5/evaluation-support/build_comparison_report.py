"""Aggregate completed source judgments and preserve exact gate transitions."""
from pathlib import Path
import json,hashlib,collections
ROOT=Path(__file__).resolve().parent.parent
V4=ROOT.parent/'nexa-code-qualification-v4'

def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text())
def judgments(path):return {p.stem:load(p) for p in (path/'judgments').glob('*.json')}

def main():
    current=judgments(ROOT/'development-reviewed');old_runs={'baseline':V4/'baseline-development-final','v4_dev1':V4/'candidate-development-reviewed','v4_dev2':V4/'candidate-dev2-development-reviewed'}
    comparisons={}
    for name,path in old_runs.items():
        old=judgments(path);gates={}
        for gate in ['primary_relevance','abstention','intent','status_class','response_identity','false_proof']:
            gains=[];losses=[]
            for cid in sorted(current):
                before=old[cid][gate]['state'];after=current[cid][gate]['state'];row={'case_id':cid,'before':before,'after':after}
                if before=='pass' and after!='pass':losses.append(row)
                if before!='pass' and after=='pass':gains.append(row)
            gates[gate]={'losses':losses,'gains':gains}
        gates['complete_case']={'losses':[cid for cid in current if old[cid]['all_requested_gates_passed'] and not current[cid]['all_requested_gates_passed']],
                                'gains':[cid for cid in current if not old[cid]['all_requested_gates_passed'] and current[cid]['all_requested_gates_passed']]}
        gates['context_completeness']={'losses':[],'gains':[]}
        for cid in current:
            prior={g['group_id']:g['judgment']['state'] for g in old[cid]['context_groups']}
            for g in current[cid]['context_groups']:
                before=prior[g['group_id']];after=g['judgment']['state'];row={'case_id':cid,'group_id':g['group_id'],'before':before,'after':after}
                if before=='pass' and after!='pass':gates['context_completeness']['losses'].append(row)
                if before!='pass' and after=='pass':gates['context_completeness']['gains'].append(row)
        for gate in ['explicit_scope','exclusions']:
            before={cid:sum(p[gate]['state']=='fail' for p in j['passages']) for cid,j in old.items()}
            after={cid:sum(p[gate]['state']=='fail' for p in j['passages']) for cid,j in current.items()}
            gates[gate]={'increased_failure_cases':[{'case_id':cid,'before_failed_passages':before[cid],'after_failed_passages':after[cid]} for cid in sorted(current) if after[cid]>before[cid]],
                         'reduced_failure_cases':[{'case_id':cid,'before_failed_passages':before[cid],'after_failed_passages':after[cid]} for cid in sorted(current) if after[cid]<before[cid]]}
        comparisons['v5_vs_'+name]=gates
    failures=[]
    for cid,j in sorted(current.items()):
        normalized=load(ROOT/'development-raw/normalized'/f'{cid}.json')
        for passage in j['passages']:
            for gate in ['explicit_scope','exclusions']:
                if passage[gate]['state']=='fail':
                    p=normalized['passages'][passage['index']];failures.append({'case_id':cid,'passage_index':passage['index'],'gate':gate,'path':p['path'],'line_start':p['line_start'],'line_end':p['line_end'],'reason':passage[gate]['reason']})
    ledger={'candidate_id':'v5-0.5.5.dev3','comparisons':comparisons,'remaining_scope_exclusion_failures':failures,'interpretation':'Question/operation/fixture restrictions. Registered Git repo/commit/blob/line/bytes passed; no narrower tool scope or custom Git exclusion policy was configured and no configured Git-policy bypass was observed.'}
    write=ROOT/'development-regressions.json';write.write_text(json.dumps(ledger,sort_keys=True,indent=2)+'\n')
    summary=load(ROOT/'development-reviewed/summary.json')
    receipt={'state':'development_source_adjudication_complete_not_qualified','candidate_id':'v5-0.5.5.dev3','retrieval_calls':150,'acceptance_calls':0,'adversarial_calls':0,'tool_errors':0,'unresolved_judgments':0,'fresh_source_reviews':89,'strict_version_only_rebinds':61,
             'equivalence_rule':'Require both normalized equality after deleting ONLY /identity_metadata/server_version AND complete raw-result equality after deleting ONLY /structuredContent/server_version. No other field/ordering/text/metadata may change.',
             'summary_sha256':h(ROOT/'development-reviewed/summary.json'),'run_manifest_sha256':h(ROOT/'development-reviewed/manifest.json'),'manual_ledger_sha256':h(ROOT/'evaluation-support/development-manual.jsonl'),'transformation_ledger_sha256':h(ROOT/'evaluation-support/semantic-equivalence.jsonl'),'regression_ledger_sha256':h(write),'candidate_freeze_sha256':h(ROOT/'dev-freeze.json'),'authorization_receipt_sha256':h(ROOT/'dev-execution-authorization.json'),
             'all_requested_gates_passed':summary['all_requested_gates_passed'],'remaining_material_failures':['44/150 complete case gates; no qualification/promotion.','129/218 passages irrelevant;63/111 requested contexts incomplete.','31/150 abstention outcomes incorrect; no proof-positive request fulfilled.','Three operation/fixture exclusion failures persist.'],
             'performance_boundary':'Desktop observations only, with root reporting full suite complete and CPU testing stopped. Not controlled SLO qualification.',
             'scope_boundary':ledger['interpretation'],'source_review_visibility':'Author did not inspect candidate implementation; reviewer source judgments disclose prior implementation-safety visibility.'}
    lines=['# V5 development replay: independent source adjudication','', '**V5 dev3 passes 44/150 complete case gates, versus29/150 for v4 dev2 and27/150 for the baseline. The development gate remains failed; no acceptance/adversarial evaluation or promotion occurred.**','', '| Gate | Baseline | V4 dev2 | V5 dev3 |','|---|---:|---:|---:|',
           '| Complete case gates |27/150 |29/150 |44/150 |','| Relevant primary |45/150 |48/150 |59/150 |','| Relevant / returned passages |92/311 (29.58%) |93/297 (31.31%) |89/218 (40.83%) |','| Complete requested context |36/111 |39/111 |48/111 |','| Correct abstention |106/150 |104/150 |119/150 |','| Correct status class |101/150 |102/150 |116/150 |','| Correct intent |127/150 |130/150 |144/150 |','| False-proof claims |0/150 |0/150 |0/150 |','| Question-file scope failures |1/311 |1/297 |0/218 |','| Operation/fixture exclusion failures |10/311 |10/297 |3/218 |','',
           'All150 response repository/SHA identities and218 excerpt blob/line/text checks passed. Every returned passage received a source-backed judgment:89 relevant,129 irrelevant. Primary judgments are59 pass,75 fail and16 not applicable for correct abstentions. Required context judgments are48 complete and63 incomplete. There are no unresolved judgments or tool errors. Identity integrity does not establish relevance.','',
           'The same unchanged frozen150 development cases and evaluator were used.89 changed results received fresh review;61 judgments were rebound only after the documented single-version-field deletion yielded exact equality of both full raw responses and normalized results. One additional raw-metadata difference was caught beyond normalized equivalence and freshly reviewed; the earlier weaker equivalence ledger is preserved. No judgment was reused through gold/path overlap.','',
           'The independent mechanism suite is separately useful engineering evidence: five methods/seven calls passed on invented sources. It is not an expanded qualification set. Its authorship chronology states that v5 implementation began while fixtures were still authored; source semantics were specified without viewing v5 production code and frozen before the mechanism runs. The broader development replay remains unsuccessful.','','## Exact losses and gains against v4 dev2','','| Gate | Pass-to-fail losses | Fail-to-pass gains |','|---|---|---|']
    d=comparisons['v5_vs_v4_dev2']
    for gate in ['primary_relevance','context_completeness','abstention','intent','status_class']:
        fmt=lambda xs:'; '.join('`'+x['case_id']+'`' for x in xs) or 'None'
        lines.append('| '+gate+' | '+fmt(d[gate]['losses'])+' | '+fmt(d[gate]['gains'])+' |')
    lines.append('| Complete case | '+('; '.join('`'+x+'`' for x in d['complete_case']['losses']) or 'None')+' | '+('; '.join('`'+x+'`' for x in d['complete_case']['gains']) or 'None')+' |')
    lines +=['','All losses/gains against the original baseline and v4 dev1, and per-case scope/exclusion count changes, are recorded in `development-regressions.json`. Lower returned-passage count improves precision while the absolute number of relevant passages drops from93 to89 against dev2; this must not be described as improved recall.','','Persistent question-restriction misses:','']
    for f in failures:lines.append(f"- `{f['case_id']}` passage{f['passage_index']}: `{f['path']}:{f['line_start']}-{f['line_end']}` — {f['reason']}")
    lines +=['',ledger['interpretation'],'','## Desktop timing observations','','The root reported CPU testing complete before these150 sequential calls. This is not controlled SLO qualification. Nearest-rank percentiles preserve first-request cold preparation, and subsequent requests are not guaranteed warm for each query cache.','', '| Request set | Median ms | p95 ms | p99 ms | Max ms |','|---|---:|---:|---:|---:|']
    for label,key in [('All150','all_requests'),('Subsequent149','subsequent_requests')]:
        t=summary['timing_ms'][key];lines.append(f"| {label} |{t['median']:.3f} |{t['p95']:.3f} |{t['p99']:.3f} |{t['max']:.3f} |")
    lines +=['',f"Measured endpoint setup/schema: {summary['setup_timing']['endpoint_setup_and_schema_ms']:.3f}ms. First retrieval: {summary['timing_ms']['first_request_ms']:.3f}ms. Both observed p99 values are below750ms, while the cold maximum remains above4seconds; no controlled performance claim follows.",'',
             'Package,pyproject and README were copied into a new dev-source snapshot;50 source artifacts and53 total freeze artifacts were verified. Explicit sys.path/cwd import provenance points into that immutable snapshot. The refreshed independent receipt and its metadata receipt matched before root authorization. The sole public local stdio tool was read_evidence. Separate local config/cache were used; installed code/config and all earlier snapshots/results remained unchanged.','','The author never inspected v5 production implementation. Reviewer judgments are source-backed but disclose prior implementation-safety visibility. Evidence is in development-raw/,development-reviewed/,evaluation-support/development-manual.jsonl anddevelopment-regressions.json.']
    text='\n'.join(lines)+'\n'
    replacements=[('versus29','versus 29'),('and27','and 27'),('All150','All 150'),('and218','and 218'),('judgment:89','judgment: 89'),(',129',', 129'),('are59','are 59'),(',75',', 75'),('and16','and 16'),('are48','are 48'),('and63','and 63'),('frozen150','frozen 150'),('used.89','used. 89'),(';61','; 61'),('from93 to89','from 93 to 89'),('these150','these 150'),('Subsequent149','Subsequent 149'),('below750','below 750'),('above4seconds','above 4 seconds'),(';50','; 50'),('and53','and 53'),('Package,pyproject','Package, pyproject'),('source;50','source; 50'),('passage0','passage 0'),('passage1','passage 1'),('passage2','passage 2'),('passage3','passage 3'),('development-raw/,development-reviewed/','development-raw/, development-reviewed/'),('anddevelopment','and development')]
    for a,b in replacements:text=text.replace(a,b)
    report=ROOT/'DEVELOPMENT_REPORT.md';report.write_text(text);receipt['report_sha256']=h(report)
    (ROOT/'development-receipt.json').write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
    print(json.dumps({'summary_sha256':receipt['summary_sha256'],'manual_sha256':receipt['manual_ledger_sha256'],'transformation_sha256':receipt['transformation_ledger_sha256'],'regression_sha256':receipt['regression_ledger_sha256'],'report_sha256':receipt['report_sha256'],'receipt_sha256':h(ROOT/'development-receipt.json'),'dev2_comparison':d,'scope_exclusion_failures':[(x['case_id'],x['passage_index'],x['gate']) for x in failures]},indent=2))
if __name__=='__main__':main()
