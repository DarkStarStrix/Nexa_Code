"""Replay frozen requests locally; compare every raw field except version metadata."""
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parent
V5 = ROOT.parent / 'nexa-code-qualification-v5'
V4 = ROOT.parent / 'nexa-code-qualification-v4'
sys.path.insert(0, str(V4 / 'evaluator'))
from transports import MCP

def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')

def canonical_result(raw):
    # Preserve the entire human-readable text view byte-for-byte as well as
    # every structured field; the text view does not include server_version.
    value = json.loads(json.dumps(raw))
    structured = value['structuredContent']
    assert structured['server_version'] in {'0.5.5.dev3', '0.5.5.dev4'}
    structured.pop('server_version')
    return value

def inventory():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT / 'candidate-source').rglob('*')
            if p.is_file() and (p.suffix in {'.py', '.toml', '.md'})}

def main():
    out = ROOT / 'frozen-parity'
    out.mkdir(exist_ok=False)
    source = ROOT / 'candidate-source'
    config = json.loads((V5 / 'dev-endpoint.json').read_text())
    config['command'][2] = config['command'][2].replace(str(V5 / 'dev-source'), str(source))
    write(out / 'endpoint.json', config)
    before = inventory()
    write(out / 'source-freeze.json', before)
    client = MCP(config, 30, out / 'stderr.log')
    records = []
    try:
        initialize = client.initialize()
        assert initialize['serverInfo']['version'] == '0.5.5.dev4'
        tools = client.call('tools/list', {})
        assert [t['name'] for t in tools['tools']] == ['read_evidence']
        assert not tools.get('nextCursor')
        write(out / 'initialize.json', initialize)
        write(out / 'tools.json', tools)
        for split in ['development', 'acceptance', 'adversarial']:
            dest = out / split
            dest.mkdir()
            cases = [json.loads(line) for line in (V4 / 'evaluation/frozen' / (split + '.jsonl')).read_text().splitlines()]
            for case in cases:
                start = time.perf_counter()
                result = client.call('tools/call', {'name': 'read_evidence', 'arguments': {
                    'question': case['question'], 'repo': 'nexa', 'sha': case['sha']}})
                elapsed = (time.perf_counter() - start) * 1000
                baseline = json.loads((V5 / (split + '-raw') / 'raw' / (case['id'] + '.json')).read_text())
                equal = canonical_result(result) == canonical_result(baseline)
                write(dest / (case['id'] + '.json'), result)
                row = dict(split=split, case_id=case['id'], elapsed_ms=elapsed, exact_parity_except_version=equal)
                records.append(row)
                with (out / 'records.jsonl').open('a') as handle:
                    handle.write(json.dumps(row) + '\n')
            print(split, len(cases), 'parity', sum(r['exact_parity_except_version'] for r in records if r['split'] == split), flush=True)
    finally:
        client.close()
    assert inventory() == before, 'Candidate changed during replay'
    summary = {'candidate': '0.5.5.dev4', 'sole_tool': 'read_evidence',
               'compared_raw_fields': 'All fields; only explicit server_version metadata ignored. Human-readable text compared exactly.',
               'cases': len(records), 'parity': sum(r['exact_parity_except_version'] for r in records),
               'regressions': [r['case_id'] for r in records if not r['exact_parity_except_version']],
               'semantics': 'Output parity inherits both existing successes and failures. No new semantic grading or qualification.',
               'timing_scope': 'Sequential local MCP desktop observations; no overlapping tests; not controlled SLO qualification.',
               'splits': {}}
    for split in ['development', 'acceptance', 'adversarial']:
        rows = [r for r in records if r['split'] == split]
        values = sorted(r['elapsed_ms'] for r in rows[1:])
        summary['splits'][split] = dict(cases=len(rows), first_ms=rows[0]['elapsed_ms'],
            subsequent_median_ms=statistics.median(values), subsequent_p95_ms=values[__import__('math').ceil(.95*len(values))-1],
            subsequent_p99_ms=values[__import__('math').ceil(.99*len(values))-1])
    write(out / 'summary.json', summary)
    print(json.dumps(summary), flush=True)
    assert summary['parity'] == 400

if __name__ == '__main__':
    main()
