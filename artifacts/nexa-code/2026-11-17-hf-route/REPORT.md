# HF paraphrase route and fresh qualification

17 November 2026. Remote main was verified directly at `ba09210c4385a6259c9b23dd65800cacad8029d0`.

## Result

The original HF question now returns the existing launcher assertion and guard, at `tests/training/test_unsloth_preview.py:94` and `nexa_train/launcher.py:90`. The regression failed before the change and passed afterward. Checkpoint and launcher witnesses remain unchanged. The code still requires the existing assertion, path, call-binding, diagnostic and implementation checks.

The two earlier batches passed all 27 recorded expectations on final replay. They include the preserved checkpoint and launcher pairs, class locations and nine expected abstentions. Cases used to guide a fix are regression evidence, not independent qualification.

## Root cause and bounded changes

The general tokenizer discards two-letter words. The HF route therefore lacked the backend anchor required to reach the launcher witness. The new route recognizes the literal HF identifier without changing the general tokenizer. Short technical identifiers in the question must also exist in the selected evidence, including lowercase identifiers, so adding TF or ONNX cannot silently broaden the claim.

The first fresh batch additionally exposed an omitted failure-intent variant and an inflected prose mismatch. Failure wording now reaches the same launcher witness. The evidence vocabulary check accepts ordinary inflections only when the normalized base is already supported by its vocabulary. Extra requirements such as encryption, unrelated backends, alternate exit codes and missing-config ordering still abstain.

## Latest independent batch

`final-independent-questions.json` froze ten questions and expected anchors before the final change. Six questions were answerable within the targeted families. Four returned both required spans. Two abstained despite valid evidence being available. Both failures were retained without further tuning.

- “Which test checks that an HF inspection error is reported?” was blocked by the uncovered word `reported`.
- “Where is the unsupported backend inspection error checked by the launcher test?” was blocked by `checked`. Its base `check` is removed by the general tokenizer as filler, so the inflection matcher cannot recognize it as supported prose.

All four expected abstentions remained empty. Across the final 27 regression calls and ten independent calls, every returned citation was checked against Git by SHA, blob digest, line range and text. These results establish a targeted HF recovery and preserved conservative behavior. They do not establish broad retrieval readiness.

## Tests and latency

Twenty-eight relationship regression tests, two strict-response tests, two literal-search tests and four assertion-helper tests passed, for 36 focused tests. `git diff --check` passed. New tests include the original HF question, failure wording, guarded/saved wording, unsupported upper/lowercase short backend identifiers, alternate exit codes and an absent stderr assertion.

Latency observations are recorded in `summary.json` and complete response files. Each question was timed once per process. The runs include startup, OS cache and ordering effects, so they do not qualify p95 or establish consistent latency.

## App connection

The user reported reconnecting Nexa_Code. A connected `read_evidence` call still returned `Transport closed`. No additional server processes were terminated during this task. The installed MCP executable was exercised through real stdio initialization, tool discovery and calls. Verification through the current app connector remains blocked by its closed transport. A client session with a refreshed MCP connection is still required.

## Preservation and evidence

The targeted changes are in `/Users/allanmurimiwandia/lab-memory-mcp/nexa_code/behavior_relationships.py` and `tests/test_behavior_relationships.py`. Existing unrelated local edits were retained. The previous source, targeted patch and digest manifest are saved here. No snapshot rebuild was needed for a query-routing change.

`before.json` and `after.json` preserve the initial comparison. `independent-after.json` retains the next batch before its discovered inflection miss was used as a regression. `final-regression-first.json`, `final-regression-second.json` and `final-independent.json` contain final complete inputs and outputs. Question files identify each batch before execution.

## Remaining work

The vocabulary filter continues to confuse ordinary phrasing with additional technical obligations. It needs a contract that separates claim terms from request prose while keeping the assertion witness mandatory. The retained independent failures should become regressions before another independently frozen evaluation. App-connected verification remains outstanding.
