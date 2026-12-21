# Decisions from dev1 through dev237

The [inventory](history.csv) has one row for every revision number. We found named artifacts for 225 revisions. No matching record was found for 58, 102, 103, 109, 113, 114, 116, 119, 121, 125, 126 or 197. A blank is unknown. The audit used existing aggregate receipts. It did not rerun 237 builds.

The earlier 101 coverage records use a different control. Keep them separate. The later 57 share the dev237 manifest, commit, count and 8,192 byte cap. Only 29 revisions have matching historical comparisons. Absence of a regression report gives no clearance.

| Later experiments | Result | Decision |
| --- | --- | --- |
| dev183 | Fastest warm p95 at 169.09 ms, 16/40 complete | Measure first discovery separately from every subsequent read. |
| dev195 and other tied runs | Highest excerpt relevance of 57.1% | Keep final citation precision as a separate engineering gate. |
| dev230 | Peak 22/40 complete, lost 477 protected lines across 30 cases | Reject as a replacement. Compare losses per case even when totals rise. |
| dev237 | 21/40 complete, 6/22 multi-hop, 2/9 cross-module, 55/99 relevant, warm p95 295.34 ms | Reuse name and body search. Retire single-answer assembly in the experimental path. |

No later result exceeded 6/22 multi-hop or 2/9 cross-module. Forty-two of 57 returned zero complete cross-module decisions. Selecting among past versions would retain too many of the same misses.

## What survived

- **Source integrity.** Keep 0.5.7 worktree resolution, explicit pins, filtering, transactional SQLite membership, incremental blob extraction, batched Git reads and verification. Re-resolve links at the committed path. The same file in another package may import another helper.
- **Discovery.** Keep exact names, weighted name, owner, module and body hits, text fallback, deterministic tie breaking and competing definitions. A candidate has a path and span. A preview is a lead. Only selected source can support the final claim.
- **Navigation.** Keep call sites, aliases and caller direction. Use a name match to suggest possible callers, then resolve the actual call before showing a static edge. Mark incomplete indexing. Let the client inspect a subrange even after a larger read was omitted.
- **Evaluation.** Keep protected lines, adversarial checks and historical controls. Score time to useful evidence and verified edits separately. Count unsupported claims even if the rest of the answer is right.

## What left the experimental path

- The embedding experiment in the early redesign added latency without recovering complete cases. The native lexical prototype accelerated a lookup without establishing cross-module accuracy. Neither justifies a backend migration yet.
- Broad caller expansion, mandatory dependency bundles and question-specific selectors competed for the same fixed message. dev146 recovered four known dropped answers while reaching only 18/40 overall. Keep alternatives addressable and let Codex follow the call that matters.
- Reject irreversible selection, forced inclusion of earlier citations, and a single allocation between discovery and reading. A session has a total allowance. The client can spend less on each page or read.
- Do not equate a static edge with an executed test. The experimental server makes no test or runtime proof claims.

## The 37/40 result

The offline evaluator used the answer key to choose among eight starts and their expansions. Definitions alone allowed 22 complete line sets. Adding bindings and dependencies made 30 possible, declarations and helpers 31, statement slices 33, and surrounding context 37. The 37 are an upper bound under those choices. dev237 actually delivered 21. Releasing more candidates only helps if the client can locate, inspect and correctly interpret the missing code.

## Reproduction

From this worktree, run the following against the local research archive.

```sh
experimental/run -m experimental.history ../Nexa_Code/artifacts/context-quality /tmp/nexa-history.csv
diff -u experimental/history.csv /tmp/nexa-history.csv
```

Relevant archive paths under `artifacts/` include `nexa-code-redesign-v2/DECISION.txt`, `nexa-code-qualification-v8/CHECKPOINT.md`, and `context-quality/research/{selection-guards,selection-pressure,global-trace,plateau,usage-contract}.md`. Raw questions and private source remain outside this directory.
