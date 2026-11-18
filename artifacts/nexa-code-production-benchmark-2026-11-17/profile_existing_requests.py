"""Attribute current-runtime work for two existing requests, after timed replay."""
import cProfile
import json
import os
from pathlib import Path
import pstats

ROOT = Path(__file__).resolve().parent
os.environ['NEXA_CODE_CONFIG'] = str(ROOT / 'config.toml')
from nexa_code.config import load_config
from nexa_code.service import retrieve
import nexa_code.service

assert 'site-packages/nexa_code' in nexa_code.service.__file__
cases = {}
for split in ['development', 'acceptance', 'adversarial']:
    for line in (ROOT.parent / 'nexa-code-qualification-v4/evaluation/frozen' / (split+'.jsonl')).read_text().splitlines():
        case = json.loads(line)
        cases[case['id']] = case
repeatability = json.loads((ROOT / 'per-case-repeatability.json').read_text())
selected = [min(repeatability, key=lambda r:r['median_ms']), max(repeatability, key=lambda r:r['median_ms'])]
out = []
config = load_config()
for row in selected:
    case = cases[row['case_id']]
    profile = cProfile.Profile()
    result = profile.runcall(retrieve, config, case['question'], repo='nexa', sha=case['sha'], max_bytes=8192)
    expected = json.loads((ROOT / 'raw' / (case['id']+'.json')).read_text())['structuredContent']
    assert result == expected
    stats = pstats.Stats(profile).stats
    top = [dict(file=k[0],line=k[1],function=k[2],calls=v[1],self_ms=v[2]*1000,cumulative_ms=v[3]*1000)
           for k,v in sorted(stats.items(),key=lambda kv:kv[1][3],reverse=True)[:20]]
    profile.dump_stats(str(ROOT / (case['id']+'.pstats')))
    out.append(dict(case_id=case['id'],benchmark_median_ms=row['median_ms'],question=case['question'],
                    status=result['status'],output_equal=True,top=top))
(ROOT / 'profile-summary.json').write_text(json.dumps(dict(
    purpose='Causal diagnosis only: profiling adds overhead, fresh direct-API process, not MCP latency samples.',
    installed_service=nexa_code.service.__file__,cases=out),indent=2)+'\n')
print(json.dumps([dict(case_id=r['case_id'],benchmark_median_ms=r['benchmark_median_ms'],top=r['top'][:10]) for r in out],indent=2))
