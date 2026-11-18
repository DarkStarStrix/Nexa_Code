import json,hashlib
from pathlib import Path
s=json.loads(Path('metrics.json').read_text());miss=json.loads(Path('misses.json').read_text());rows=[json.loads(l) for l in open('comparison.jsonl')]
assert len(rows)==608
for arm in ('old','new'):
 for id in {r['id'] for r in rows}:
  r=[x for x in rows if x['arm']==arm and x['id']==id]
  assert len(r)==4
  assert len({(x['status'],x['empty'],tuple(x['hit']),tuple((h['path'],h['start_line'],h['end_line']) for h in x['output']['excerpts'])) for x in r})==1
def ranks(x):
 return ', '.join(f"{g['role']} {g['lexical_rank'] or 'absent'}" for g in x['gold'])
lines=['# Local retrieval evaluation','', 'Nexa_Code returned the required implementation and test among its first two excerpts for 12 of the 26 positive whole-repository questions. Two distinct families improved.','', '| Local measurement | Previous | Updated |','| --- | ---: | ---: |']
for suite,title,den in [('broad','Whole repository',26),('stress','Earlier stress set',32)]:
 a,b=s[suite]['old'],s[suite]['new']; lines += [f'| {title} pairs | {a["pairs"]}/{den} | {b["pairs"]}/{den} |',f'| {title} p50 (ms) | {a["p50_ms"]:.1f} | {b["p50_ms"]:.1f} |',f'| {title} p95 (ms) | {a["p95_ms"]:.1f} | {b["p95_ms"]:.1f} |',f'| {title} empty unsupported controls | {a["empty_controls"]}/6 | {b["empty_controls"]}/6 |']
lines+=['','The expert dispatch question previously received setup from the correct test. The actual comparison ranked sixth. The updated selector cites that comparison in the same test. The catalog override paraphrase previously received two test excerpts. The matching raise ranked fifth in a helper called by the imported function. The new selection checks the exception class and literal text before returning the guard as an unlinked candidate. Neither change establishes runtime execution.','', '## Remaining misses','', 'The table covers all 16 misses at the start of this investigation. Ranks are positions in the lexical pool before static pairing or excerpt selection. An absent rank means the required line was outside that pool for this query. The implementation line was absent in ten cases. Two cases below became complete, leaving fourteen incomplete.','', '| Question | Initial lexical ranks | Updated top-two pair |','| --- | --- | --- |']
for c in miss:
 ok=next(r for r in rows if r['id']==c['id'] and r['round']==1 and r['arm']=='new')
 lines.append(f'| {c["id"]} | {ranks(c)} | '+('Yes' if {'implementation','test'}<=set(ok['hit']) else 'No')+' |')
lines+=['','The input-size paraphrase missed both files entirely. The native hardlink question retrieved its wrapper test first and its Rust guard at rank 70, beyond the twelve passages considered for linking. For the Unsloth direct question, all three required passages existed, at ranks 33, 28 and 20. These failures call for measuring recall by owner, evidence type and language before shortening the candidate list. A two-excerpt ranking budget also cannot by itself deliver three distinct source files.','', '## Protocol and limits','', 'Both frozen suites used the same Git SHA (0671b821283ee2303c9cfcb250e1c27a05a61495), index, questions and labels as before. The two stdio MCP processes alternated order by question, with one warm-up and three measured rounds. The complete run contains 608 calls including warm-up across both versions. Every returned excerpt was checked against committed source outside the timer. The local timing estimates apply to this replay. The two improved prompts were inspected during development. This is regression evidence, not a held-out generalization estimate.', '', 'The first selection-only trial achieved the pair target but recorded a 148.3 ms whole-repository p95. Its receipts are retained separately. The final candidate also reuses scope traversals on immutable indexed Python syntax trees. This cache is attached to parsed trees and follows their lifetime. It does not cache question results.','']
Path('REPORT.md').write_text('\n'.join(lines))
