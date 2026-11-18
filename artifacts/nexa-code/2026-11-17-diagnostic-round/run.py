"""Untuned fresh questions, repeated calls and independent Git citation checks."""
from pathlib import Path
import json
import statistics

ROOT = Path(__file__).parent
prior = ROOT.parent / '2026-11-17-hf-route/run_batch.py'
namespace = {'__file__': str(prior), '__name__': 'diagnostic_runner'}
# Reuse the established stdio and Git verification harness without running its
# entry points or rewriting earlier question evidence.
source = prior.read_text().split("run('before',", 1)[0]
source = source.replace("(ROOT/'questions.json').write_text(json.dumps(CASES,indent=2))", '')
exec(compile(source, str(prior), 'exec'), namespace)
namespace['ROOT'] = ROOT
CP = namespace['CP']
CLI = namespace['CLI']
cases = [
 ('fresh','Which test checks that checkpoint bytes stay intact after serialization failure?',CP),
 ('fresh','Which assertion verifies the previous checkpoint bytes after a failed save?',CP),
 ('fresh','Show the checkpoint regression test that checks unchanged bytes after serialization fails.',CP),
 ('fresh','Which test checks preserved checkpoint bytes following serialization failure?',CP),
 ('fresh','Which assertion proves the checkpoint destination remains unchanged when serialization fails?',CP),
 ('fresh','Which test checks that HF inspection is rejected?',CLI),
 ('fresh','Which test demonstrates an HF inspection error exits with code 2?',CLI),
 ('fresh','Which test confirms HF inspection errors have exit code 2?',CLI),
 ('fresh','Show the launcher regression test checking the error for unsupported backend inspection.',CLI),
 ('fresh','Which assertion checks stderr for an HF backend inspection failure?',CLI),
 ('boundary','Which test proves checkpoint bytes remain unchanged after serialization fails every time?',None),
 ('boundary','Which test proves HF inspection always fails?',None),
 ('boundary','Which test proves HF inspection accepts unsupported backends?',None),
 ('boundary','Which test confirms an HF inspection error exits with code 2 or 99?',None),
 ('boundary','Which test checks the HF inspection error on a GPU?',None),
 ('boundary','Which test confirms HF and ONNX inspection errors exit with code 2?',None),
 ('boundary','Which test confirms HF inspection errors exit with code 2 for all backends?',None),
 ('boundary','Which test checks an HF inspection error takes 2 milliseconds?',None),
 ('boundary','Which checkpoint test proves bytes are preserved after serialization fails twice?',None),
 ('boundary','Which test proves checkpoint bytes are unchanged after successful serialization?',None),
]
(ROOT/'questions.json').write_text(json.dumps(cases,indent=2))
namespace['CASES'] = cases
command = ['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp']
namespace['run']('fresh',command)
# Freeze the repeat mix without using fresh answers to select cases.
repeat = [
 ('repeat','Which test confirms an HF inspection error exits with code 2?',CLI),
 ('repeat','How does checkpoint saving preserve the old file after serialization fails, and which test reads the preserved bytes?',CP),
 ('repeat','Which test confirms an HF inspection error exits with code 99?',None),
 ('repeat','Which checkpoint test proves bytes are preserved after serialization fails using encryption?',None),
 ('repeat','Which test proves missing config validation happens before backend selection?',None),
]
(ROOT/'repeat-questions.json').write_text(json.dumps(repeat,indent=2))
namespace['CASES'] = repeat * 10
for index in range(3):
    namespace['run']('repeat-'+str(index+1),command)

summary = {}
for name in ['fresh','repeat-1','repeat-2','repeat-3']:
    data = json.loads((ROOT/(name+'.json')).read_text())
    records = data['records']
    positives = [row for row in records if row['expected'] is not None]
    negatives = [row for row in records if row['expected'] is None]
    times = sorted(row['ms'] for row in records)
    summary[name] = dict(calls=len(records),complete_answerable=sum(row['complete'] for row in positives),answerable=len(positives),required_abstentions=sum(row['complete'] for row in negatives),abstentions=len(negatives),median_ms=statistics.median(times),sample_p95_ms=times[__import__('math').ceil(.95*len(times))-1],max_ms=max(times),verified_excerpts=sum(len(row['response']['result']['structuredContent']['excerpts']) for row in records))
# Compare complete structured responses for the same repeat question across calls
# and processes, excluding timing observations.
responses = {}
for index in range(3):
    for record in json.loads((ROOT/('repeat-'+str(index+1)+'.json')).read_text())['records']:
        result = record['response']['result']['structuredContent']
        responses.setdefault(record['question'],set()).add(json.dumps(result,sort_keys=True))
summary['repeat_response_variants'] = {q:len(values) for q,values in responses.items()}
(ROOT/'summary.json').write_text(json.dumps(summary,indent=2))
print(json.dumps(summary,indent=2))
