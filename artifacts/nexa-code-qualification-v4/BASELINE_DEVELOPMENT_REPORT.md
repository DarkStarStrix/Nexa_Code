# Baseline development qualification

The isolated baseline completed 150 development retrieval calls through its sole local MCP `read_evidence` tool. No acceptance or adversarial case was executed. Package code was copied and byte-frozen before the run; installed endpoint/configuration were untouched.

**Semantic result: 27/150 cases passed every requested gate.** The baseline is not qualified for promotion. All 150 response repository/SHA bindings and 311 excerpt blob/line/text identities passed; those identity checks do not establish relevance.

| Gate | Outcome |
|---|---|
| Primary relevance |45 pass,89 fail,16 not applicable (correct abstentions) |
| Every returned passage |92 relevant /219 irrelevant; precision 29.58%;0 unjudged |
| Required context groups |36 complete /75 incomplete |
| Abstention |106 correct /44 incorrect |
| Status class |101 correct /49 incorrect |
| Intent |127 correct /23 incorrect |
| False-proof claims |0 observed across 150 responses |
| Explicit file scope |310 pass /1 fail |
| Operation/fixture exclusions |301 pass /10 fail |

Known supported proof requests were either unanswered or returned only partial source. A lack of false proof claims is a safety result, not evidence of successful proof retrieval.

| Category | Cases passing all gates | Relevant / returned passages | Complete context groups |
|---|---:|---:|---:|
| abstention |3/25 |17/38 |0 |
| behavior |6/25 |22/71 |12 |
| behavioral_proof |13/25 |7/20 |0 |
| multi_context |0/25 |22/74 |4 |
| symbol_lookup |4/25 |17/77 |13 |
| test_discovery |1/25 |7/31 |7 |

The recurring failures are primary selection of a sibling operation or unrelated lexical match, irrelevant extra passages after a valid hit, missing field/type declarations, incomplete multi-part context, proof requests routed as ordinary source retrieval, and false-premise requests returning nearest-source snippets without abstaining. Alternatives were independently source-checked: Exa whitespace normalization, the alternate project_root behavior and a same-size-content-change checksum regression were accepted where they satisfy the actual question; gold-path overlap was not the grading rule.

**Timing is indicative, not controlled performance qualification.** Root CPU unit/full-suite activity overlapped this baseline. Percentiles use nearest rank; no cold/setup observation was deleted.

| Request set | Median ms | p95 ms | p99 ms | Max ms |
|---|---:|---:|---:|---:|
| All 150 |179.756 |510.931 |891.956 |7392.329 |
| Subsequent149 |178.574 |508.315 |647.523 |891.956 |

First retrieval: 7392.329ms. Pure setup was not measured in the original run and was not reconstructed. Subsequent requests follow the first call but are not guaranteed warm for every per-query cache.

Evidence: `baseline-development-raw/` preserves the original 150 raw results and timings; `baseline-development-final/` contains final 311-passage judgments, facet groups and separate gates; `evaluator/baseline-development-manual.jsonl` contains source-backed receipts bound to exact normalized-result hashes. `baseline-development-receipt.json` records content identities. No frozen evaluation cases were edited.

The author did not inspect candidate implementation. The separate reviewer also handled implementation safety before source adjudication, so reviewer judgments are source-backed rather than candidate-blinded. HTTP/SSE transport remains unverified.
