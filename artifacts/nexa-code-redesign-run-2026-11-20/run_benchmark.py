"""Repeat the existing production corpus against the installed, unchanged server.

No new questions, candidate edits, runtime installation, goal updates or agents.
"""
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import sqlite3
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
V4 = ROOT.parent / 'nexa-code-qualification-v4'
INSTALLED = Path('/Users/allanmurimiwandia/nexa-code/.venv/lib/python3.14/site-packages/nexa_code')
PYTHON = '/Users/allanmurimiwandia/nexa-code/.venv/bin/python'
EXECUTABLE = '/Users/allanmurimiwandia/nexa-code/.venv/bin/nexa-code-mcp'
sys.path.insert(0, str(V4 / 'evaluator'))
from run import verify_frozen
from transports import MCP
from judge import SourceVerifier, canonical, digest
from normalize import normalize

def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')

def describe(values):
    values = sorted(values)
    return dict(n=len(values), median_ms=statistics.median(values),
                p95_ms=values[math.ceil(.95*len(values))-1],
                p99_ms=values[math.ceil(.99*len(values))-1],
                min_ms=values[0], max_ms=values[-1])

def inventory():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in INSTALLED.glob('*.py')}

def main():
    assert not (ROOT / 'summary.json').exists(), 'Refuse to overwrite a completed run'
    before = inventory()
    write(ROOT / 'installed-source-freeze.json', before)
    config_origin = Path.home() / '.config/nexa-code/config.toml'
    config_before = config_origin.read_bytes()
    old_cache = Path.home() / '.local/share/nexa-code/nexa-code-index/v1.sqlite'
    cache = ROOT / 'benchmark-cache.sqlite'
    assert not cache.exists(), 'Use a new run directory, not an old mutable cache'
    with sqlite3.connect(old_cache.as_uri() + '?mode=ro', uri=True) as origin:
        with sqlite3.connect(cache) as target:
            origin.backup(target)
    # Keep production policy and registry; isolate writes in a copied cache.
    config = ROOT / 'config.toml'
    config.write_text('code_index_path = ' + json.dumps(str(cache)) + '\n' + config_before.decode())
    endpoint = dict(transport='mcp-stdio', command=[
        '/usr/bin/env', 'NEXA_CODE_CONFIG=' + str(config), EXECUTABLE], tool='read_evidence')
    write(ROOT / 'endpoint.json', endpoint)
    adapter = json.loads((ROOT.parent / 'nexa-code-qualification-v5/dev-adapter.json').read_text())
    rows = []
    validation = {}
    for split in ['development', 'acceptance', 'adversarial']:
        cases, receipt = verify_frozen(V4 / 'evaluation', split)
        rows += cases
        validation[split] = receipt
    assert len(rows) == 400
    random.Random(173).shuffle(rows)
    write(ROOT / 'request-order.json', [r['id'] for r in rows])
    protocol = dict(server_version='0.5.4', corpus='existing frozen300 primary +100 adversarial',
                    questions_added=0, repo='nexa', sha=rows[0]['sha'], max_bytes=8192,
                    rounds=3, order_seed=173, concurrency=1,
                    round0='First pass in fresh process with copied production index; not a cold-index measurement.',
                    round1_and_2='Same requests and order in same process; index-warm, not a promise every internal query cache is warm.',
                    source_policy='Unchanged installed code, registry and exclusion policy; isolated copy of production cache.',
                    system=dict(platform=platform.platform(), cpu_count=os.cpu_count()),
                    timings='perf_counter around tools/call; initialization separate; no tests or other agent work launched.',
                    qualification='Repeatable desktop harness, not isolated-hardware performance qualification.',
                    dataset_validation=validation)
    write(ROOT / 'protocol.json', protocol)
    client = MCP(endpoint, 60, ROOT / 'server.stderr.log')
    records, hashes, first_results, quality = [], {}, {}, []
    verifier = SourceVerifier()
    started = time.perf_counter()
    try:
        init = client.initialize()
        tools = client.call('tools/list', {})
        assert init['serverInfo']['version'] == '0.5.4'
        assert [t['name'] for t in tools['tools']] == ['read_evidence'] and not tools.get('nextCursor')
        write(ROOT / 'initialize.json', init)
        write(ROOT / 'tools.json', tools)
        write(ROOT / 'setup.json', dict(elapsed_ms=(time.perf_counter()-started)*1000))
        for round_number in range(3):
            load_before = os.getloadavg()
            for index, case in enumerate(rows):
                start = time.perf_counter()
                raw = client.call('tools/call', dict(name='read_evidence', arguments=dict(
                    question=case['question'], repo='nexa', sha=case['sha'], max_bytes=8192)))
                elapsed = (time.perf_counter()-start)*1000
                payload = raw.get('structuredContent', {})
                result_hash = digest(canonical(raw))
                if round_number == 0:
                    (ROOT / 'raw').mkdir(exist_ok=True)
                    write(ROOT / 'raw' / (case['id']+'.json'), raw)
                    hashes[case['id']] = result_hash
                    first_results[case['id']] = raw
                    normal = normalize(raw, adapter)
                    integrity = [verifier.passage(case, p)['state'] for p in normal['passages']]
                    q = dict(case_id=case['id'], split=case['split'],
                             status_correct=normal['status_class'] == case['expected']['status_class'],
                             abstention_correct=(normal['status_class'] == 'insufficient_evidence') == case['expected']['abstention_required'],
                             passages=len(integrity), integrity=integrity,
                             response_identity_correct=payload.get('repo')=='nexa' and payload.get('sha')==case['sha'])
                    if case['split'] == 'development':
                        prior = json.loads((V4 / 'baseline-development-final/raw' / (case['id']+'.json')).read_text())
                        q['exact_match_to_reviewed_baseline'] = raw == prior
                    quality.append(q)
                row = dict(round=round_number, index=index, case_id=case['id'], split=case['split'],
                           category=case['category'], elapsed_ms=elapsed, status=payload.get('status'),
                           route=payload.get('retrieval_route'), server_version=payload.get('server_version'),
                           error=bool(raw.get('isError')), response_sha256=result_hash,
                           identical_to_first_pass=result_hash==hashes[case['id']])
                records.append(row)
                with (ROOT / 'measurements.jsonl').open('a') as handle:
                    handle.write(json.dumps(row)+'\n')
                if (index+1)%100 == 0:
                    print('round',round_number,'completed',index+1,'/400',flush=True)
            write(ROOT / ('round-'+str(round_number)+'.json'), dict(
                timing=describe([r['elapsed_ms'] for r in records if r['round']==round_number]),
                load_before=load_before,load_after=os.getloadavg()))
    finally:
        client.close()
    assert inventory() == before and config_origin.read_bytes() == config_before
    steady = [r for r in records if r['round']>0]
    per_case = []
    for case in rows:
        samples=[r['elapsed_ms'] for r in steady if r['case_id']==case['id']]
        per_case.append(dict(case_id=case['id'],category=case['category'],median_ms=statistics.median(samples),
                             min_ms=min(samples),max_ms=max(samples),repeat_ratio=max(samples)/min(samples)))
    write(ROOT / 'per-case-repeatability.json', per_case)
    summary = dict(server_version='0.5.4', calls=len(records), sole_tool='read_evidence',
                   rounds={str(n):describe([r['elapsed_ms'] for r in records if r['round']==n]) for n in range(3)},
                   index_warm_repeats=describe([r['elapsed_ms'] for r in steady]),
                   per_category={cat:describe([r['elapsed_ms'] for r in steady if r['category']==cat]) for cat in sorted({r['category'] for r in steady})},
                   same_query_repeat_ratio_median=statistics.median(r['repeat_ratio'] for r in per_case),
                   same_query_repeat_ratio_p95=sorted(r['repeat_ratio'] for r in per_case)[math.ceil(.95*len(per_case))-1],
                   output_changes=sum(not r['identical_to_first_pass'] for r in steady),
                   errors=sum(r['error'] for r in records),
                   versions=dict(Counter(r['server_version'] for r in records)),
                   reviewed_development_exact_matches=sum(q.get('exact_match_to_reviewed_baseline',False) for q in quality),
                   automated_quality={split:dict(cases=len([q for q in quality if q['split']==split]),
                       status_correct=sum(q['status_correct'] for q in quality if q['split']==split),
                       abstention_correct=sum(q['abstention_correct'] for q in quality if q['split']==split))
                       for split in ['development','acceptance','adversarial']},
                   passage_integrity=dict(Counter(s for q in quality for s in q['integrity'])),
                   response_identities_passed=sum(q['response_identity_correct'] for q in quality),
                   installed_source_and_config_unchanged=True,
                   connected_example_matches=first_results['v4-behavior-043']==json.loads((ROOT/'connected-example-global.json').read_text())['result'])
    write(ROOT / 'quality-checks.json',quality)
    write(ROOT / 'summary.json',summary)
    print(json.dumps(summary,indent=2),flush=True)

if __name__ == '__main__':
    main()
