# Nexa_Code 0.4.1: recovery excerpt context

Implemented and installed the generic excerpt-context fix. A fresh installed MCP process advertises exactly one tool, `read_evidence`, and answers the question-only checkpoint restoration request with the complete `restore_training_checkpoint` function, lines 371–496, at pinned repository commit `c5f2c31f70b754d02bdd2b0e257477e90018c90e`. The recovery passage now has `context_truncated: false` and includes validation, fork/exact policies, restoration, and the final progress return.

The already-running chat process was separately queried after installation and still returned version 0.4.0 and lines 381–398. Reopening the app is required to load the installed 0.4.1 package into this chat. Fresh-process verification is not presented as a successful refresh of the existing chat.

## Cause and change

The old window scored individual statements and selected an early checkpoint read. Its fixed 18–32-line slice began inside the multiline signature and ended inside the required-schema set literal. The complete 5,580-byte function fits within the existing default 8,192-byte serialized result budget; truncation was not necessary.

The new selector prefers complete functions when they fit. For larger functions, it scores executable operation calls and retains a contiguous run of complete sibling statements, preserving whole control blocks and literals. Incomplete excerpts remain marked as such. Short functions remain indivisible. The existing final serialized-result limit remains authoritative, including metadata and encoding overhead.

Each later passage is allocated against the remaining byte budget. An initial candidate expanded every function independently, causing one later relevant function to be discarded; the final allocator corrects that general packing problem. It can skip an oversized secondary passage and retain a smaller later one. A primary passage that cannot fit still returns `budget_exceeded`.

No question strings, repository paths, checkpoint keys, or domain-specific restoration templates were added to selection. Candidate discovery, relevance/operation checks, proof routing, scope, Git verification, and the single-tool schema are unchanged. Production changes are confined to `source_search.py`, version strings in `service.py`/`mcp_server.py`/`pyproject.toml`, and README context documentation. All existing tests are byte-identical; three generic context regression tests were added in `tests/test_source_context.py`.

## Frozen evaluation

The original cases, expected results, source manifest, protocol, and hashes are unchanged. Original runs are retained. The final candidate was hash-frozen before its final evaluation replay and checked unchanged afterward. These are regression replays of an already-used holdout, not new blind qualification; the initial candidate's H04 failure was inspected before fixing the generic budget allocator.

| Run | Development | Holdout/replay | Forbidden-operation hits | Invalid citations | Query errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Previous 0.4.0 | 19/20 | 8/10 | 0 | 0 | 0 |
| Initial context candidate, preserved | 19/20 | 7/10 | 0 | 0 | 0 |
| Final 0.4.1 | 19/20 | 8/10 | 0 | 0 | 0 |

The initial candidate regressed H04, the experiment/progress identity question: a full `ExperimentController.resume` passage crowded out `restore_training_checkpoint`. The final candidate retains the latter with a statement-aligned window under the remaining budget. Final pass-to-fail transitions: **zero**. Final fail-to-pass transitions: **zero**. The existing gold-span score does not measure context completeness; the new tests and direct recovery reproduction establish that improvement separately.

Final unresolved cases remain D17, H01, H08:

- D17 retains the previously audited incorrect abstention label despite a legitimate `nexa_evals` model-loading passage. The frozen label and raw failure were not rewritten.
- H01 still retrieves resume-path resolution rather than the requested model-weight restoration.
- H08 still abstains on the random-number-generator recovery question; acronym/entity coverage remains insufficient.

There is a real breadth tradeoff at the unchanged 8 KiB default: D02 and D15 no longer include the alternative gold `TorchTrainer.resume_from_checkpoint` passage when retaining the full recovery implementation. Both cases still satisfy the original any-gold rule, but this lost alternative hit is explicitly recorded in `evaluation-comparison.json`. Supplementary installed-server calls with `max_bytes=16384` retain both recovery APIs in both cases; these calls do not replace the frozen default-budget scores. Overall `coverage_complete` remains false.

Observed final medians: development 432.645 ms, holdout replay 536.761 ms. Tests overlapped the holdout replay; these are indicative observations, not a controlled performance qualification or latency SLO.

## Verification

- Original recovery reproduction failed on 0.4.0, omitting optimizer restoration; the same command passes on installed 0.4.1 and verifies compatibility checks, optimizer/RNG restoration, final progress return, and no recovery truncation.
- Two independent archive-domain context tests failed before the fix and pass after: full function within budget, and oversized function retaining its complete operation/control block.
- A third archive-domain test reproduced the packing regression using two relevant functions; it failed before the allocator correction and passes after.
- Focused run: **22/22 pass** (three new context, eleven source relevance, eight restoration retrieval).
- Full suite: **167 total, 153 pass, nine failures, five errors, zero skipped**. The exact inherited fourteen failure IDs remain; no new or resolved failure IDs. Existing tests were not changed or weakened.
- Ruff checks passed for changed Python modules/tests.
- Fresh installed stdio MCP initialization, tool list, restoration question, atomic-save question, exact definition question, and unprovable universal-test question passed. Only `read_evidence` is advertised; only `question` is required. The unprovable proof request abstains. No lab package or checkpoint-specific template module is installed.
- Frozen evaluation file hashes, final implementation hashes, installed source equality, and unchanged legacy gates/tests were checked after installation.

These checks establish retrieval behavior, source identity, context boundaries and proof separation. They do not execute ML checkpoint restoration or establish scientific/runtime correctness.

## Evidence and rollback

- `deployment-receipt.json`: full results from the fresh installed MCP process, including the complete recovery passage.
- `existing-chat-recheck.json`: separate stale live-chat observation.
- `evaluation-comparison.json`: all 30 case transitions, gold-hit differences, and passage counts.
- `../runs/context-fix-0.4.1/`: preserved initial candidate results.
- `../runs/context-fix-0.4.1-final/`: final per-case results and summaries.
- `suite-comparison-final.json` and `full-suite-final.log`: exact suite outcome and inherited failure IDs.
- `context-tests-red.log`, `budget-tests-red.log`, `context-tests-final.log`: regression evidence.
- `larger-budget-check.json`: installed-source 16 KiB supplementary calls, separate from frozen scoring.
- `final-implementation-freeze.json`, `install-receipt.json`, `change.patch`: exact implementation and installation provenance.

Installed wheel: `/Users/allanmurimiwandia/nexa-code/dist/nexa_code-0.4.1-py3-none-any.whl`. The previous 0.4.0 wheel remains in the same directory. Changed-source backups are under `/Users/allanmurimiwandia/nexa-code/verification/context-fix-0.4.1/before/`. No ML repository code, model/checkpoint behavior, cloud service, or app MCP configuration was changed.
