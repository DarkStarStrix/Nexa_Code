"""Development-only causal instrumentation; anchor reachability is not relevance."""
from collections import Counter
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
V4 = ROOT.parent / 'nexa-code-qualification-v4'
sys.path.insert(0, str(ROOT / 'candidate-source'))
from nexa_code.config import load_config
from nexa_code.service import retrieve

OUT = ROOT / 'stage-audit'
OUT.mkdir(exist_ok=False)
config = load_config(ROOT.parent / 'nexa-code-qualification-v5/dev-config.toml')
cases = [json.loads(line) for line in (V4 / 'evaluation/frozen/development.jsonl').read_text().splitlines()]
active = []

def rows(items):
    return [dict(path=os.fsdecode(row[0]), name=row[3], start=row[4], end=row[5]) for row in items]

def observe(frame, event, arg):
    if event != 'return' or frame.f_code.co_name != 'source_search':
        return
    local = frame.f_locals
    active.append(dict(
        operations=sorted(local.get('operations', [])),
        topics=sorted(local.get('topics', [])), identifiers=local.get('identifiers', []),
        known_identifiers=local.get('known_identifiers', []),
        discovery=rows(local.get('rows', [])),
        verification_pool=rows(local.get('expanded_rows', [])),
        eligible=[dict(path=key[0], name=key[1], start=value[2].lineno, end=value[2].end_lineno)
                  for key, value in local.get('candidates', {}).items()],
        selected=[dict(path=h['path'], name=h['symbol'], start=h['start_line'], end=h['end_line'])
                  for h in arg['excerpts']],
    ))

def hits(stage, anchors):
    # Diagnostic only: metadata cannot establish semantic relevance/completeness.
    return any(row['path'] == anchor['path'] and any(
        row['name'].rsplit('.', 1)[-1] == symbol['symbol'].rsplit('.', 1)[-1]
        for symbol in anchor.get('symbols', [])) for row in stage for anchor in anchors)

records = []
for case in cases:
    active.clear()
    sys.setprofile(observe)
    try:
        result = retrieve(config, case['question'], repo='nexa', sha=case['sha'])
    finally:
        sys.setprofile(None)
    original = json.loads((ROOT / 'development-raw/raw' / (case['id'] + '.json')).read_text())['structuredContent']
    assert result == original, 'Instrumented output drift: ' + case['id']
    judgment = json.loads((ROOT / 'development-reviewed-final/judgments' / (case['id'] + '.json')).read_text())
    anchors = case['passage_judgment']['allowed_support']
    trace = active[-1] if active else None
    record = dict(case_id=case['id'], category=case['category'],
                  primary_state=judgment['primary_relevance']['state'],
                  abstention_required=case['expected']['abstention_required'],
                  trace=trace)
    if not trace:
        stage = 'strict_route_or_other_early_route'
    elif case['expected']['abstention_required']:
        stage = 'false_premise_or_abstention'
    else:
        stages = ['discovery', 'verification_pool', 'eligible', 'selected']
        reachable = {name: hits(trace[name], anchors) for name in stages}
        record['declared_anchor_reachability'] = reachable
        if not reachable['discovery']:
            stage = 'declared_anchor_absent_from_discovery'
        elif not reachable['verification_pool']:
            stage = 'declared_anchor_dropped_before_verification'
        elif not reachable['eligible']:
            stage = 'declared_anchor_rejected_by_candidate_filters'
        elif not reachable['selected']:
            stage = 'declared_anchor_lost_during_selection'
        else:
            stage = 'declared_anchor_selected_semantics_still_require_review'
    record['diagnostic_stage'] = stage
    records.append(record)
    (OUT / (case['id'] + '.json')).write_text(json.dumps(record, indent=2) + '\n')
summary = dict(cases=len(records), exact_instrumented_output_parity=True,
               diagnostic_only='Named exemplar symbol reachability, not a semantic score. Valid alternatives can exist outside exemplar symbols.',
               primary_failures= dict(Counter(r['diagnostic_stage'] for r in records if r['primary_state'] == 'fail')),
               answerable_primary_failures=dict(Counter(r['diagnostic_stage'] for r in records if r['primary_state'] == 'fail' and not r['abstention_required'])))
(OUT / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
print(json.dumps(summary, indent=2))
