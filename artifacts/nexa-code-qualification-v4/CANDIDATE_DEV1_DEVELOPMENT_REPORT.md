# Candidate dev1 development results

**v4-0.5.5.dev1 passes 28/150 complete case gates, versus 27/150 for the baseline. Development qualification still fails.** A public-property lookup also returned a confirmed tool error; the frozen snapshot was not edited and that request was not retried.

| Gate | Baseline | Dev1 |
|---|---:|---:|
| Complete case gates |27/150 |28/150 |
| Relevant primary |45 |47 |
| Relevant / returned passages |92/311 (29.58%) |92/296 (31.08%) |
| Complete / incomplete context |36/75 |38/73 |
| Correct / incorrect abstention |106/44 |103/46; 1 unjudged tool error |
| Correct / incorrect status |101/49 |101/49 |
| Correct / incorrect intent |127/23 |129/20; 1 unjudged tool error |
| Stronger false-proof claims |0 |0 |

All 296 returned passages passed pinned Git blob/line/text integrity and received source-backed relevance judgments: 92 relevant and 204 irrelevant. Response repository/SHA identities passed for 149 structured results; the tool error returned no structured identity. These identity checks do not establish relevance.

The 13 changed results received fresh review (11 author, 2 reviewer). The remaining 137 judgments were rebound only after exact normalized-result equivalence excluding the single approved `/identity_metadata/server_version` metadata path. Each transformation records both result hashes and versions; no judgment was carried by symbol/path overlap.

Class declarations improve several field/type primaries, but unrelated class extras remain. ComparisonSpec now supplies the complete requested declaration. The inference capability class still omits the allowed TaskKind/BackendKind literal declarations; the generation-kwargs query still returns other manifest classes. A multiple-context request now returns MetricDefinition but still omits aggregation branches. Three proof requests now route strictly and abstain, improving intent classification while leaving supported source/test arguments unanswered.

The failed `v4-symbol_lookup-006` request returned MCP `isError=true` and `AttributeError: 'str' object has no attribute 'parent'`, with no structuredContent. Root independently reproduced the cause and is fixing the mutable candidate for a later snapshot; this dev1 evidence remains unchanged.

**Performance values are desktop observations, not controlled qualification.** Root reported CPU test/benchmark activity paused during these sequential calls. Nearest-rank percentiles preserve the first cold request.

| Request set | Median ms | p95 ms | p99 ms | Max ms |
|---|---:|---:|---:|---:|
| All 150 |228.998 |636.444 |1131.613 |6341.680 |
| Subsequent 149 |228.310 |634.900 |1013.483 |1131.613 |

Measured endpoint setup/schema phase: 78.066 ms. First retrieval: 6341.680 ms. Subsequent calls are not guaranteed warm for each per-query cache. Both reported p99 values exceed the 750 ms gate; these observations cannot establish controlled performance readiness.

The original 150 raw calls, timings, initialize/tool-list records and source/adapter fingerprints are in `candidate-development-raw/`. Final per-case judgments and summary are in `candidate-development-reviewed/`; receipt identities are in `candidate-dev1-development-receipt.json`. The package plus pyproject were copied into `candidate-dev-source`, verified before/after copy and pinned as 52 artifact hashes including config/module provenance. Explicit sys.path/cwd provenance binds imports to that snapshot. Installed code/config were untouched.

No acceptance or adversarial case was executed. A later dev2 replay requires separate authorization and its own snapshot; dev1 results are not relabeled as fixed.
