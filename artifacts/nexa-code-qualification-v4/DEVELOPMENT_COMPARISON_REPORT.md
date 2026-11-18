# Development qualification comparison

**Dev2 passes 29/150 complete case gates. Development qualification has failed; acceptance and adversarial execution remain closed, and no promotion occurred.** All 297 returned passages were source-adjudicated, with no unresolved final judgments.

| Gate | Baseline | Dev1 | Dev2 |
|---|---:|---:|---:|
| Complete case gates | 27/150 | 28/150 | 29/150 |
| Relevant primary | 45/150 | 47/150 | 48/150 |
| Relevant / returned passages | 92/311 (29.58%) | 92/296 (31.08%) | 93/297 (31.31%) |
| Complete requested context | 36/111 | 38/111 | 39/111 |
| Correct abstention | 106/150 | 103/150;1 unjudged | 104/150 |
| Correct status class | 101/150 | 101/150 | 102/150 |
| Correct intent | 127/150 | 129/150;1 unjudged | 130/150 |
| Stronger false-proof claims | 0/150 | 0/150 | 0/150 |
| Tool errors | 0/150 | 1/150 | 0/150 |
| Repository/SHA identity | 150/150 | 149/150;1 unjudged | 150/150 |
| Passage Git blob/line/bytes | 311/311 | 296/296 | 297/297 |
| Explicit-scope failures | 1/311 | 1/296 | 1/297 |
| Operation/fixture exclusion failures | 10/311 | 10/296 | 10/297 |

Dev2 primary judgments comprise 48 relevant, 86 irrelevant/absent and 16 not applicable for correct abstentions. Context judgments comprise 39 complete and 72 incomplete answerable requests. Passage relevance comprises 93 relevant and 204 irrelevant; no unjudged passages were counted positive. Scope/exclusion denominators are returned passages, independently judged from semantic relevance.


## Exact case transitions

All transitions below compare final source-adjudicated states. Unjudged-to-pass transitions are explicitly labeled; they are not counted as prior semantic passes.

| Comparison / gate | Pass to fail | Fail or unjudged to pass |
|---|---|---|
| dev2_vs_baseline / primary_relevance | `v4-behavioral_proof-004` (pass → fail); `v4-behavioral_proof-019` (pass → fail) | `v4-multi_context-019` (fail → pass); `v4-symbol_lookup-006` (fail → pass); `v4-symbol_lookup-024` (fail → pass); `v4-symbol_lookup-027` (fail → pass); `v4-symbol_lookup-036` (fail → pass) |
| dev2_vs_baseline / abstention | `v4-behavioral_proof-004` (pass → fail); `v4-behavioral_proof-019` (pass → fail); `v4-behavioral_proof-020` (pass → fail) | `v4-multi_context-019` (fail → pass) |
| dev2_vs_baseline / intent | None | `v4-behavioral_proof-004` (fail → pass); `v4-behavioral_proof-019` (fail → pass); `v4-behavioral_proof-020` (fail → pass) |
| dev2_vs_baseline / status_class | None | `v4-multi_context-019` (fail → pass) |
| dev2_vs_baseline / response_identity | None | None |
| dev2_vs_baseline / context_completeness | None | `v4-symbol_lookup-018` (fail → pass); `v4-symbol_lookup-024` (fail → pass); `v4-symbol_lookup-036` (fail → pass) |
| dev2_vs_baseline / complete case | None | `v4-symbol_lookup-006` (fail → pass); `v4-symbol_lookup-018` (fail → pass) |
| dev2_vs_dev1 / primary_relevance | None | `v4-symbol_lookup-006` (fail → pass) |
| dev2_vs_dev1 / abstention | None | `v4-symbol_lookup-006` (unjudged → pass) |
| dev2_vs_dev1 / intent | None | `v4-symbol_lookup-006` (unjudged → pass) |
| dev2_vs_dev1 / status_class | None | `v4-symbol_lookup-006` (fail → pass) |
| dev2_vs_dev1 / response_identity | None | `v4-symbol_lookup-006` (unjudged → pass) |
| dev2_vs_dev1 / context_completeness | None | `v4-symbol_lookup-006` (fail → pass) |
| dev2_vs_dev1 / complete case | None | `v4-symbol_lookup-006` (fail → pass) |

The abstention decrease from 106 to 104 correct cases is exact: three baseline non-abstentions become incorrect abstentions for supported proof requests `004`, `019`, `020`, while `v4-multi_context-019` improves from incorrect abstention to a source response. Those three proof requests now use the correct proof route, but the required source/test arguments remain unretrieved. Net abstention change is therefore minus 2, with no false-proof claim added.

The scope and exclusion failures concern restrictions stated in the questions or requested fixtures/API variants. Calls supplied the registered `nexa` repository and pinned SHA; no narrower tool `scope` argument or custom Git exclusion policy was configured. All returned passages remained within the registered pinned Git repository and passed blob/line/byte verification. No configured Git-policy bypass was observed in these runs. These observations do not extend the separate bounded policy-safety receipt to untested policies.

The sole dev1-to-dev2 changed result is `v4-symbol_lookup-006`. It now returns the exact `@property` decorator and `CircuitBreaker.state` getter from committed `nexa_compute/core/circuit_breaker.py:64-66`, as its sole passage. This resolves the preserved dev1 AttributeError, adds one complete case, and introduces no regression against dev1. The other 149 result judgments were rebound only after exact normalized equivalence excluding `/identity_metadata/server_version`, with per-case before/after hashes and explicit transformation receipts.

Compared with baseline, complete-case gains are `v4-symbol_lookup-006` and `v4-symbol_lookup-018`; no formerly complete case regressed. Primary-relevance regressions are `v4-behavioral_proof-004` and `v4-behavioral_proof-019`: stricter proof routing now returns no passage where baseline supplied relevant partial source. Abstention regresses on those two and `v4-behavioral_proof-020`, because complete bounded source/test arguments exist at the pin but remain unretrieved. These three queries improve intent routing, not proof completion. Status/abstention improves on `v4-multi_context-019`, but the response still omits the requested aggregation branches. Exact per-case changes are preserved in `dev2-development-regressions.json`.

Persistent exclusion/scope failures occur in these development cases:

- `v4-abstention-007`: passage1 scripts/repo/python.py:8-15 (explicit_scope); passage1 scripts/repo/python.py:8-15 (exclusions).
- `v4-abstention-008`: passage0 nexa_compute/data/qa/dedup.py:23-37 (exclusions).
- `v4-multi_context-003`: passage1 nexa_compute/core/retry.py:135-166 (exclusions).
- `v4-multi_context-005`: passage1 nexa_compute/core/circuit_breaker.py:19-27 (exclusions).
- `v4-symbol_lookup-003`: passage1 nexa_compute/core/retry.py:197-222 (exclusions).
- `v4-test_discovery-015`: passage0 tests/core/test_core_units.py:336-342 (exclusions).
- `v4-test_discovery-017`: passage1 tests/core/test_core_units.py:330-334 (exclusions).
- `v4-test_discovery-020`: passage1 tests/core/test_core_units.py:441-447 (exclusions).
- `v4-test_discovery-044`: passage1 tests/coverage/test_coverage_boost_f.py:216-221 (exclusions); passage2 tests/coverage/test_coverage_boost_f.py:237-242 (exclusions).

Representative failures include an out-of-scope scripts project_root despite the explicit core/paths.py restriction; an excluded retry decorator; a MinHash stub despite explicit stub exclusion; and inverse fixture/operation snippets in test or multi-part requests. Exact source-backed reasons remain in per-case judgments.

**Timing is desktop observation, not controlled SLO qualification.** Baseline overlapped CPU tests; root reported tests stopped during dev1/dev2. These differing conditions prevent causal speedup or controlled-performance claims. All percentiles use nearest rank and preserve each first request.

| Run / request set | Median ms | p95 ms | p99 ms | Max ms |
|---|---:|---:|---:|---:|
| Baseline all 150 | 179.756 | 510.931 | 891.956 | 7392.329 |
| Baseline subsequent 149 | 178.574 | 508.315 | 647.523 | 891.956 |
| Dev1 all 150 | 228.998 | 636.444 | 1131.613 | 6341.680 |
| Dev1 subsequent 149 | 228.310 | 634.900 | 1013.483 | 1131.613 |
| Dev2 all 150 | 171.144 | 463.471 | 822.001 | 5511.517 |
| Dev2 subsequent 149 | 169.671 | 442.429 | 624.557 | 822.001 |

Dev2 measured endpoint setup/schema phase: 58.128ms; first request: 5511.517ms. Subsequent requests are not guaranteed warm for every per-query cache. All-request p99 822.001ms exceeds 750ms; subsequent-request p99 624.557ms is below it, without establishing controlled qualification.

The dev2 package, pyproject and README were copied to candidate-dev2-source, verified before/after copy, and frozen as 53 artifacts including config/module provenance. All 11 safety-receipt file hashes matched before cloning. Explicit sys.path/cwd module provenance and the MCP sole-tool handshake bind the local stdio run to this snapshot. A separate local cache/config was used; installed code/config were untouched. Root safety checks establish only their stated subset, not independent evaluation success.

Evidence: `candidate-dev2-development-raw/` preserves 150 original calls/timings and initialize/tools-list artifacts; `candidate-dev2-development-reviewed/` preserves final gates and judgments. `candidate-dev2-development-receipt.json` binds source freeze, manual ledger, transformation ledger and regression ledger hashes. No frozen questions or answer keys changed. The author did not inspect candidate implementation; separate reviewer judgments disclose prior implementation-safety visibility.
