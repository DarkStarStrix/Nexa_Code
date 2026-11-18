# Fresh cross-module retrieval — 2026-11-17

**Result: repository-wide usefulness fails this diagnostic.** Nine answerable questions across eight areas produced zero complete pairs: eight false abstentions and one repeatable tool error. Four negative questions correctly abstained. No tool implementation, index, configuration or local branch was changed.

## Identity and protocol

Remote main was verified with `git ls-remote origin refs/heads/main` at `ba09210c4385a6259c9b23dd65800cacad8029d0`; local main/infra were not used as authority. Registered repo `nexa`, actual local stdio executable `/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp`. Source identity and UTC finalization are captured in `manifest.json`.

Questions and exact implementation/test anchors were frozen in `questions.json` before calls. Ground truth was established by reading committed tests, imports and implementations directly via Git, without executing project code. `ground-truth.json` retains pinned snippets and blob identities. These are static ground truths, not fresh execution of the monorepo's behavioral tests. Every question asks for a bounded relationship, not an open-ended repo audit.

Three fresh MCP server processes each ran all 13 questions once, rotating the first question. Timings span request write through full JSON-RPC response read, excluding startup/discovery and subsequent independent Git verification. Small-sample nearest-rank p95 is descriptive, not production qualification. Errors are counted as failures and retained in latency; no retries replace them. The initial harness stopped on the first error; it was corrected to retain errors and continue, then all three complete rounds were run. No retrieval tuning occurred.

## Quality and latency

| Set | Answerable complete | Required abstentions | Errors | Median | p95 |
|---|---:|---:|---:|---:|---:|
| Fresh unique questions | 0/9 | 4/4 | 1/13 | — | — |
| Fresh, three processes / 39 calls | 0/27 | 12/12 | 3/39 | 53.7 ms | 137.3 ms |
| Retained unique cases / 47 calls | 28/28 | 19/19 | 0/47 | 26.2 ms | 79.3 ms |

Per-process fresh p95: 137.3, 133.9, 156.5 ms. Correct abstention on an answerable question is still a retrieval miss. The four negatives comprise three code-contradicting claims and one unsupported premise; only abstention was tested, not a contradiction verdict with guard citation. All 54 retained excerpts were independently verified against Git. Fresh cases published no excerpts, so citation integrity there is vacuous, not a quality success.

## Miss ledger

Ranks below describe required anchor containment in a separate diagnostic OR-token lexical top-100 list, not a claim that every production route uses that exact list.

| Area / request | Required implementation / test | Source ranks | Actual failure |
|---|---|---|---|
| Configuration: reject override missing equals | loader.py:66 / test_config_units.py:170 | implementation absent; test 4,6 | Final candidate uses the extra-equals test instead of required raises test; publication gate correctly abstains. |
| Configuration: retain extra equals in value | loader.py:67 / test_config_units.py:161 | implementation 22; test 1,2 | Final ranker selects a single implementation span, no proven pair. |
| Core storage: low disk guard | storage.py:52 / test_storage_disk_guard.py:18 | implementation 3,14; test 1,6 | Candidates exist; relevance gate rejects all. No supported behavioral witness. |
| Inference: embedding batch shape | serving/runtime.py:150 / test_scalar_batch_cardinality.py:30 | implementation absent; test 1,2 | Other routes recover test call and actual error line152, but final publication lacks a behavior proof and abstains. |
| Evaluation: weighted rate estimate/bootstrap | aggregate.py:78 / test_bootstrap_estimators.py:29 | implementation absent; test 1,2 | Final ranker returns no matches. Nested reducer/aggregate relation not established. |
| Shared models: unknown architecture | reference/base.py:23 / test_shared_model_registry.py:32 | implementation absent; test 5,8 | TypeError at relevance_gate.py:117; tuple passed to mutating rows[:] assignment. |
| Data runtime: changed input size | planner.py:34 / test_data_runtime.py:134 | implementation 1; test 7 | Candidate guard and test call are found, but publication has no behavioral witness. |
| Workflow ownership: late release | control_plane.py:266 / test_resource_lease_ownership.py:127 | implementation 11,18,20; test 1,4 | Final relevance gate discards candidates. State/filter/after-release assertion relation remains unsupported. |
| Infra: bounded priority outbox | outbox.py:460 / test_bounded_mirror.py:26 | implementation 24; test 18,29 | Final relevance gate discards candidates; ordered collection outcome not proven. |

Complete paths, outputs and candidate spans are in `questions.json`, `ground-truth.json`, `fresh-*.json`, and `traces.json`.

## Mechanisms established

1. **Bounded proof coverage, not just phrasing.** `parse_relationship_request` returns None for all nine new answerable questions. It intentionally supports only checkpoint preservation and launcher inspection. At `evidence.py:85–96`, a test-related answer without a recognized behavior proof is suppressed. Broader navigation paths therefore cannot publish useful pairs merely by finding authentic source. This safety boundary should remain.
2. **Candidate recall is independently deficient.** Four of nine required implementations are absent from lexical top100. Conversely, data and inference recover relevant spans through other routes; treating every failure as lexical recall would misdiagnose those cases.
3. **Runtime contract bug.** The shared-model question reproducibly reaches `relevance_gate.py:117`, which mutates `rows[:]` even when the caller has supplied a tuple. Full traceback in `traces.json`. This is a confirmed tool error, not an index availability or project-import error.
4. **Known-case stability is not generalization.** All retained answers and abstentions pass unchanged while the broader batch fails. Prior family-specific gains do not justify repository-wide readiness.

## Ordered next changes

- Fix the tuple/list contract at the relevance gate, with this real query and an isolated regression. Reproduce it before changing behavior; do not swallow the exception into success.
- Introduce reusable proof relations at the test/implementation seam: expected exception plus condition and diagnostic; input-to-output transformation plus assertion; state mutation/filter plus post-state assertion. Reuse import/call resolution and preserve negative mutations. Avoid a separate English allowlist or hand-coded witness per question.
- Use strong test imports and calls to retrieve implementations missing from lexical candidates, including nested helpers and shared-registry construction. Recover the candidate first, then prove the requested relation; never relax the gate to compensate for absent candidates.
- Keep this frozen batch as regression evidence. Evaluate any implementation gains on a new independent cross-module batch before rollout. Profile fallback latency after the quality mechanism is defensible.

This diagnostic sampled eight areas; it did not cover every module, Rust, distributed/GPU behavior, project adapters or docs-to-code tasks. No production-readiness claim, CI, PR, external provider calls, fixes or app reconnection were attempted. Direct stdio verification does not qualify the app-connected transport.
