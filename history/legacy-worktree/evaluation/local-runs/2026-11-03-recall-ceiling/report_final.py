import json
from pathlib import Path
s=json.loads(Path('outcome.json').read_text());f=s['frozen'];c=s['candidate_recall'];h=s['held_back']
q=json.loads(Path('identity.json').read_text())
lines=['# Nexa_Code candidate recall at the frozen benchmark ceiling','',
'The updated local engine retrieved both required source lines for all 26 frozen questions. The earlier version retrieved both for 12. On other phrasings of these families, quality remains substantially lower.','',
'## Goal and measurements','',
'The four-week goal was to reach the 26/26 ceiling by December 1, 2026, preserve the existing pairs and abstentions, and hold whole-repository warm p95 to 138 ms or less. The benchmark uses the committed Nexa_Compute snapshot at `'+q['corpus_sha']+'` and the existing index of 2,859 eligible files.','',
'| Local measurement | Previous | Updated |','| --- | ---: | ---: |']
for key,title in [('lexical12','Both anchors in first 12 lexical passages'),('routed12','Both anchors in bounded source candidates'),('cited2','Both anchors in first two returned excerpts')]:
 lines.append(f'| {title} | {c["old"][key]}/26 | {c["new"][key]}/26 |')
lines.append(f'| Requested documentation line returned | {s["documentation"]["old"]}/4 | {s["documentation"]["new"]}/4 |')
for k,name in [('broad','Whole repo'),('stress','Earlier stress')]:
    old,new=f[k]['old'],f[k]['new']
    if k=='stress':lines.append(f'| Earlier stress pairs | {old["pairs"]}/32 | {new["pairs"]}/32 |')
    lines.extend([f'| {name} warm median | {old["p50_ms"]:.1f} ms | {new["p50_ms"]:.1f} ms |',f'| {name} warm p95 | {old["p95_ms"]:.1f} ms | {new["p95_ms"]:.1f} ms |',f'| {name} empty unsupported controls | {old["abstained"] if "abstained" in old else old["empty_controls"]}/6 | {new["empty_controls"]}/6 |'])
lines+=['','The source-candidate count measures the passages entering final selection after the test, package and import lookups. Each candidate contributes at most its first twelve lines to that score. The ordinary lexical pool is also measured separately. The Git verification step then checks membership, scope, blob identity and source bytes. These three stages can give different scores.','',
'## What changed','',
'- In the native hardlink case, the test supplies the Python extension name and the function invoked under an expected exception. Retrieval checks for a matching PyO3 registration and a call into a Rust helper containing the diagnostic. It returns the test and candidate guard. This route supports plain declarations and can decline ambiguous layouts. No native code is loaded.',
'- For Unsloth, the package name narrows the test search. The test calls a launcher entry point, which imports the argument validator. The result contains the assertion that the workload was never called, the matching raise, and a separate training-documentation excerpt when requested.',
'- Other routes connect mutations to diagnostic text, returned dictionary values to the computations feeding them, and parametrized test names to explicit method lookups. A state assertion can identify the package whose diagnostic should be searched. Each route is bounded and returns candidate evidence with its limits. A source match alone cannot establish runtime causality.',
'- When a test checks several adjacent assertions in the same block, the indexer retains their bounded source range. Excerpts near the end of a file use available preceding lines. Optional navigation skips redundant work for an already traced route.',
'- Source parsing still checks snapshot membership before consulting the process-local cache. Its key includes path and exact content. The cache limits source-key storage to 1.5 MiB and 128 entries. Python ASTs take additional memory. Timing runs reuse no question-answer cache.','',
'## Transfer and remaining failures','',
'| Held-back check | Previous | Updated |','| --- | ---: | ---: |']
for k,title in [('positive','Different wording in known families'),('fresh','Three additional behavior families'),('unsupported','Empty response on additional controls')]:
    a,b=h['old'][k],h['new'][k];index='empty' if k=='unsupported' else 'pairs'
    lines.append(f'| {title} | {a[index]}/{a["n"]} | {b[index]}/{b["n"]} |')
lines+=['',
'The transfer set contains thirteen developer-authored phrasings of previously examined behaviors, plus three distinct behaviors and four unsupported or inverted controls. The questions and line labels were saved locally before their replay. An intermediate version was evaluated as well, so this is an internal transfer check, not a blind external benchmark.',
'',
'The raw JSONL retains every request and response. Treat unlinked results as candidates for verification. An empty result, counterevidence and an unrelated candidate have different meanings. The experiment does not qualify unseen repositories, working-tree edits, arbitrary Rust syntax, dynamic Python dispatch or scientific acceptance.','',
'## Reproduction and integrity','',
'- The full replay alternates the previous and updated stdio servers, shuffles questions with fixed seeds, excludes one warm-up round and times three rounds. There are 608 calls including warm-up. Each returned excerpt was checked against the requested Git revision. Repeated answers and scoped control statuses were checked for stability.',
'- The transfer replay uses the same stdio protocol with one warm-up and one scoring round. It is included for quality analysis; the latency comparison above uses the full frozen suites.',
'- The Git baseline is the previous local engine at '+q['engine_commit']+' plus preserved local changes. `identity.json` records the previous and updated source fingerprints and affected files. `baseline-source.tar.gz` and `change.diff` retain the exact source baseline and the change for this checkpoint.',
'- `comparison.jsonl`, `transfer-release.jsonl`, `previous-recall.json`, `updated-recall.json`, and `outcome.json` contain the evidence underlying the figure. Trial receipts are retained under `trials/`. `installed.json` records the calls through the installed executable.',
'- The current suite result is recorded in `tests.log`. The local source code and evaluation receipts are separate from the existing document store and code index.','']
Path('REPORT.md').write_text('\n'.join(lines))
