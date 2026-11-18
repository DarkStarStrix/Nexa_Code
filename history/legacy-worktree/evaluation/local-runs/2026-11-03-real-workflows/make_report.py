from pathlib import Path
import json,sys,platform,sqlite3,hashlib,datetime,math,subprocess,collections,difflib
p=Path.cwd(); root=Path('/Users/allanmurimiwandia/lab-memory-mcp'); out=p/'publication';out.mkdir(exist_ok=True)
b=json.loads((p/'baseline-workflows.summary.json').read_text());a=json.loads((p/'candidate-workflows.summary.json').read_text());spec=json.loads((p/'real_workflows_v1.json').read_text());diag={r['id']:r for r in json.loads((p/'lexical-diagnosis.json').read_text())}
metrics=dict(sha=spec['base_sha'],manifest_sha256=hashlib.sha256((p/'real_workflows_v1.json').read_bytes()).hexdigest(),baseline=b,candidate=a)
(out/'metrics.json').write_text(json.dumps(metrics,indent=2)+'\n')
changes=['nexa_code/receivers.py','nexa_code/owner_candidates.py','nexa_code/retrieval.py','nexa_code/obligations.py']
patch=''.join(''.join(difflib.unified_diff((p/'baseline'/f).read_text().splitlines(True),(p/'candidate'/f).read_text().splitlines(True),fromfile='a/'+f,tofile='b/'+f)) for f in changes)
(out/'candidate.patch').write_text(patch)
commands=['baseline and candidate: scale_eval.py (actual index0 only, 81 calls each)','baseline and candidate: large_all.py (actual index0 only, 76 calls each)','candidate: probe.py (21 exposed real-repository questions)','baseline and candidate: workflow_replay.py (19 cases, warm-up plus three repetitions, MCP and seeded Git)','diagnose_workflows.py (raw lexical shortlist at the pinned real SHA)']
identity=dict(created_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),engine_head=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD']).decode().strip(),corpus_sha=spec['base_sha'],corpus_checkout=str((p/'scale/repo').resolve()),eligible_lines=544677,eligible_files=2859,index_bytes=(p/'scale/index0/nexa-code-index/v1.sqlite').stat().st_size,python=sys.version,sqlite=sqlite3.sqlite_version,platform=platform.platform(),commands=commands,source_hashes={label:{f:hashlib.sha256((p/label/f).read_bytes()).hexdigest() for f in changes} for label in ['baseline','candidate']})
(out/'identity.json').write_text(json.dumps(identity,indent=2)+'\n')
summary=[]
for suite in ['scale','large-all']:
 before=[json.loads(s) for s in (p/f'baseline-{suite}.jsonl').read_text().splitlines()];after=[json.loads(s) for s in (p/f'candidate-{suite}.jsonl').read_text().splitlines()]
 key=lambda x:(x['id'],x['scale'],x['round']);bm={key(x):x for x in before};assert set(bm)=={key(x) for x in after}
 changed=[x['id'] for x in after if set(x['hits'])!=set(bm[key(x)]['hits']) or x['empty']!=bm[key(x)]['empty']]
 summary.append(dict(suite=suite,calls_each=len(before),changed_hits_or_emptiness=changed))
(out/'regression-comparison.json').write_text(json.dumps(summary,indent=2)+'\n')
rows=[]
for c in spec['cases']:
 old=b['mcp']['cases'][c['id']];new=a['mcp']['cases'][c['id']]
 detail=('yes' if new['documentation'] else 'no') if c['kind']=='workflow' else 'n/a'
 rows.append(f"| {c['id']} | {c['group']} | {'fresh' if c['fresh'] else 'exposed'} | {old['outcome']} | {new['outcome']} | {detail} |")
failures={
'remote-cache':'The right test is found, but the returned implementation window is later in artifact validation; it misses the URI-scheme rejection.',
'legacy-array':'The correct test and implementation are in the raw shortlist (ranks 1 and 10), but a Materials model pair is selected.',
'launcher-inspection':'The required test, launcher branch and documentation are present at raw ranks 1/4, 11 and 33. Selection returns a different test window, argument resolver and ADR index.',
'legacy-checkpoint':'The required source and test are in the raw shortlist; selection lands on distributed checkpoint state rather than the version-one rejection.',
'eval-extension':'The adapter registration and layering documentation are in the raw shortlist, but the integration test is missing. Selection returns a NexaSci router and the generic task decorator.',
'performance-staleness':'Both anchors appear in the raw shortlist, at ranks 28 and 31; selection switches to project continuation code.',
'rust-config':'Neither required Rust span is in the raw shortlist. A Python retention-policy pair wins instead. Python navigation cannot compensate for this missing native evidence.',
'ci-slice':'Both gold spans occur in the raw shortlist, but the output chooses test documentation and another classification test window.',
'materials-resume-lr':'The test and optimizer update appear at raw ranks 1/5 and 6/15. Selection returns NexaSci continuation rather than Materials scheduler positioning.',
'eval-config':'The required test and implementation occur at raw ranks 1/18 and 6/20; selection chooses a router intervention and generic task declaration.',
'foreign-vector':'The explicit data-only scope is respected, but unrelated in-scope passages are returned instead of abstaining.'}
text=f'''# Real repository workflow qualification — 2026-11-03

## Decision

Use the full committed Nexa_Compute corpus for ongoing development. Stop new synthetic scale runs; retain their history. This run establishes a real workflow baseline, not general release qualification. The candidate remains isolated and is not installed into the active MCP. Existing commands, source work, document storage, code indexes and registry remain untouched.

The installed baseline completes **4/16** code/test pairs; the isolated candidate completes **6/16**. On the eight independently frozen positive tasks, both complete **2/8**, below the **7/8** acceptance gate. Empty-answer controls improve **1/3 to 2/3**; documentation is **0/2** in both. Six candidate results link a test to code while containing neither required anchor. A static link is not semantic relevance.

## Corpus, scope and protocol

Remote main was resolved as `{spec['base_sha']}`. The local main checkout has preexisting uncommitted work; it was preserved and excluded from committed-SHA retrieval. Queries use a separate already-indexed checkout at that exact revision, 544,677 eligible lines and 2,859 files. All six module groups are sampled; this is not exhaustive verification of every module or code path.

The 19 frozen tasks comprise 16 positive workflows and three empty-answer controls. Eight positives are fresh; eight are prior exposed cases or known questions. All controls are exposed. The manifest was pinned against Git before either version was queried. Its SHA-256 is `{metrics['manifest_sha256']}`. After this run the fresh tasks must be treated as exposed for any subsequent tuning. A new untouched set is required for another independent qualification.

Each MCP task is one `evidence_workflow` call with an 8 KiB structured-response ceiling. Primary scoring requires the pinned implementation and test lines in the first two excerpts, each at most 12 lines. Supplemental documentation is scored separately. All excerpts are checked byte-for-byte against their Git blob and revision, and against any explicit scope. Full request/response envelopes are retained in the JSONL files. Calls are local, with no external models or project imports.

The Git comparison receives a preselected literal, performs case-insensitive fixed-string Git search, and reads the first two distinct eligible paths under the same line budget. It is a seeded mechanical baseline, not a human or agent conducting adaptive Git investigation. It does not have a documentation follow-up. Neither retrieval arm executes the underlying ML or infrastructure test; these scores measure whether evidence is supplied, not whether the underlying software is correct.

## Results

| Measurement | Installed baseline | Isolated candidate | Seeded Git, candidate run |
|---|---:|---:|---:|
| Complete primary pairs | 4/16 | 6/16 | 2/16 |
| Fresh primary pairs | 2/8 | 2/8 | 2/8 |
| Empty-answer controls | 1/3 | 2/3 | 3/3 |
| Requested documentation | 0/2 | 0/2 | 0/2 |
| Warm MCP/Git p50, ms | {b['mcp']['p50_ms']:.1f} | {a['mcp']['p50_ms']:.1f} | {a['git']['p50_ms']:.1f} |
| Warm MCP/Git p95, ms | {b['mcp']['p95_ms']:.1f} | {a['mcp']['p95_ms']:.1f} | {a['git']['p95_ms']:.1f} |
| Linked pairs with neither gold anchor | 8 | 6 | 0 |
| Tool/citation errors, including warm-up | 0 | 0 | 0 |
| Unstable answers across repetitions | 0 | 0 | 0 |

There are 57 measured calls per version/arm, after 19 warm-up calls. P95 is the nearest-rank empirical percentile over those 57 calls; there is no confidence interval or claim of perfect reliability. The candidate reduces measured p95 by {(1-a['mcp']['p95_ms']/b['mcp']['p95_ms'])*100:.1f}% but remains above the earlier 115 ms target. This broader task mix is different from the old 23-pair timing workload. No synthetic-size inference is made.

![Real workflow coverage and latency](real-workflows.png)

## Task dispositions

| Task | Module group | Exposure at freeze | Baseline | Candidate | Candidate docs |
|---|---|---|---|---|---|
'''+'\n'.join(rows)+'''

## What was improved, and why it is isolated

The candidate follows a literal lazy export table and package re-exports to the inference cache class, resolves `object.__new__` receivers used by a real scheduler fixture, and selects a uniquely matching negated diagnostic. A bounded method-state check rejects the unsupported cache TTL-reset premise. These changes recover cache expiry and cancellation ownership and fix one empty-answer control.

Initial regression checks exposed two mistakes: a writer-restart narrative triggered the state-write filter, and a broad negated-action route displaced the CFD objective. The filter now requires the method to be the grammatical subject of the write claim; the diagnostic route requires the same negated action in the selected source diagnostic. Those failed receipts remain preserved under `pre-fix-*`.

The final real-corpus regression replay preserves every prior gold hit and empty state: 23/23 known pairs, 26/26 whole-repo pairs, the existing stress coverage, and the existing controls. `regression-comparison.json` records the per-observation comparison for 81 scale-protocol calls and 76 whole/stress calls per version, all on the actual corpus only. The exposed acceptance-v2 probe reaches 5/5 and 2/2 controls. These are regression gains, not independent qualification.

## Why the broader workflows fail

The raw lexical-shortlist diagnostic changes the priority. Of ten incomplete positive workflows, seven already contain both required lines somewhere in the raw lexical shortlist. Three lack at least one anchor. Candidate selection and branch localization are therefore major problems on this set, alongside native-source recall. This observation does not establish that every shortcut route visits that shortlist: some bypass it. It shows that more indexing or a wider excerpt budget alone is insufficient.

'''+ '\n\n'.join(f'**{k}.** {v}' for k,v in failures.items())+'''

## Next bounded engineering work

1. Preserve the strongest named-owner/test candidate when later routes propose a different module. Compare alternatives against the requested behavior rather than accepting the first plausible static pair. Start with Materials resume and evaluation configuration, whose correct anchors are already highly ranked.
2. Localize the branch and assertion for the stated trigger. The remote-artifact and version-one checkpoint tasks distinguish neighboring branches in the right module.
3. Retrieve native implementation and same-file Rust tests without requiring a Python wrapper test. Keep textual Rust evidence distinct from a proven call chain.
4. Tie documentation selection to the chosen owner and contract. A general ADR index or project README does not satisfy a launcher-limit or adapter-layering request.
5. Require an explicit in-scope subject before returning evidence for the remaining vector negative. Preserve successful real pairs while testing this filter.

Before adopting a further candidate, replay this now-exposed suite, preserve per-case hits, all existing negative successes and exact citations, then freeze a new independent task sample. Target at least 80% complete fresh pairs and all independent negative controls; report documentation and end-to-end latency separately. Do not count a manual gold-guided read as retrieval improvement.

## Reproduce and retained evidence

`workflow_replay.py` reuses the existing MCP client lifecycle and seeded Git reader from `stress_replay.py`. It writes a new output file and refuses an altered manifest. Run from the Nexa_Code installation with the registered isolated checkout and its matching index path:

```sh
.venv/bin/python evaluation/workflow_replay.py \\
  --repo /private/tmp/nexa-quality.lDCGih/scale/repo \\
  --db-path /private/tmp/nexa-quality.lDCGih/scale/index0/unused \\
  --manifest evaluation/real_workflows_v1.json \\
  --binary /Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp \\
  --output /private/tmp/nexa-workflow-new-run.jsonl
```

The temporary checkout and index are local dependencies, not portable fixtures. If they are unavailable, create an isolated checkout of the pinned real commit, explicitly build its index, and use that same path. Do not replace it with a larger generated repository. The preserved baseline/candidate source snapshots and their launchers allow replay of the exact compared code; `identity.json` records hashes and environment details.

No project workload, GPU, training launch, CI, PR, push, live index rebuild, app-server restart, or external export was performed. Unexecuted integration paths remain unqualified. Local Python source tests were not rerun in this phase; the executed regression and qualification workloads use actual committed repository source. No production-readiness claim is made.
'''
(out/'REPORT.md').write_text(text)
canonical=(root/'evaluation/REAL_REPO_EVAL.md').read_text();(out/'REAL_REPO_EVAL.before.md').write_text(canonical)
prefix='''> Current phase, November 3: the operator has moved evaluation to real repository workflows. Do not launch further synthetic 1M/2M runs. Retain the historical goals and receipts below. The active protocol and first results are in [the real workflow report](local-runs/2026-11-03-real-workflows/REPORT.md), with frozen tasks in `real_workflows_v1.json` and the on-demand `workflow_replay.py` runner. The broader candidate is isolated because independent coverage and abstention gates failed.\n\n'''
(out/'REAL_REPO_EVAL.md').write_text(canonical.replace('\n\n','\n\n'+prefix,1))
print('prepared',out)
