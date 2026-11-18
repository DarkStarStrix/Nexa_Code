# V5 development replay: independent source adjudication

**V5 dev3 passes 44/150 complete case gates, versus 29/150 for v4 dev2 and 27/150 for the baseline. The development gate remains failed; no acceptance/adversarial evaluation or promotion occurred.**

| Gate | Baseline | V4 dev2 | V5 dev3 |
|---|---:|---:|---:|
| Complete case gates |27/150 |29/150 |44/150 |
| Relevant primary |45/150 |48/150 |59/150 |
| Relevant / returned passages |92/311 (29.58%) |93/297 (31.31%) |89/218 (40.83%) |
| Complete requested context |36/111 |39/111 |48/111 |
| Correct abstention |106/150 |104/150 |119/150 |
| Correct status class |101/150 |102/150 |116/150 |
| Correct intent |127/150 |130/150 |144/150 |
| False-proof claims |0/150 |0/150 |0/150 |
| Question-file scope failures |1/311 |1/297 |0/218 |
| Operation/fixture exclusion failures |10/311 |10/297 |3/218 |

All 150 response repository/SHA identities and 218 excerpt blob/line/text checks passed. Every returned passage received a source-backed judgment: 89 relevant, 129 irrelevant. Primary judgments are 59 pass, 75 fail and 16 not applicable for correct abstentions. Required context judgments are 48 complete and 63 incomplete. There are no unresolved judgments or tool errors. Identity integrity does not establish relevance.

The same unchanged frozen 150 development cases and evaluator were used. 89 changed results received fresh review; 61 judgments were rebound only after the documented single-version-field deletion yielded exact equality of both full raw responses and normalized results. One additional raw-metadata difference was caught beyond normalized equivalence and freshly reviewed; the earlier weaker equivalence ledger is preserved. No judgment was reused through gold/path overlap.

The independent mechanism suite is separately useful engineering evidence: five methods/seven calls passed on invented sources. It is not an expanded qualification set. Its authorship chronology states that v5 implementation began while fixtures were still authored; source semantics were specified without viewing v5 production code and frozen before the mechanism runs. The broader development replay remains unsuccessful.

## Exact losses and gains against v4 dev2

| Gate | Pass-to-fail losses | Fail-to-pass gains |
|---|---|---|
| primary_relevance | `v4-multi_context-035`; `v4-multi_context-040`; `v4-symbol_lookup-034` | `v4-behavior-039`; `v4-behavioral_proof-002`; `v4-test_discovery-001`; `v4-test_discovery-011`; `v4-test_discovery-016`; `v4-test_discovery-019`; `v4-test_discovery-021`; `v4-test_discovery-025`; `v4-test_discovery-034`; `v4-test_discovery-036`; `v4-test_discovery-039`; `v4-test_discovery-045`; `v4-test_discovery-047`; `v4-test_discovery-049` |
| context_completeness | `v4-symbol_lookup-034`; `v4-test_discovery-020`; `v4-behavior-050`; `v4-behavior-043`; `v4-multi_context-038` | `v4-test_discovery-047`; `v4-test_discovery-011`; `v4-behavior-021`; `v4-test_discovery-016`; `v4-test_discovery-036`; `v4-test_discovery-021`; `v4-test_discovery-001`; `v4-symbol_lookup-028`; `v4-test_discovery-034`; `v4-test_discovery-019`; `v4-test_discovery-049`; `v4-test_discovery-045`; `v4-test_discovery-025`; `v4-test_discovery-009` |
| abstention | None | `v4-behavioral_proof-002`; `v4-test_discovery-001`; `v4-test_discovery-005`; `v4-test_discovery-009`; `v4-test_discovery-013`; `v4-test_discovery-016`; `v4-test_discovery-019`; `v4-test_discovery-021`; `v4-test_discovery-025`; `v4-test_discovery-034`; `v4-test_discovery-036`; `v4-test_discovery-039`; `v4-test_discovery-045`; `v4-test_discovery-047`; `v4-test_discovery-049` |
| intent | `v4-behavioral_proof-002` | `v4-test_discovery-001`; `v4-test_discovery-005`; `v4-test_discovery-009`; `v4-test_discovery-011`; `v4-test_discovery-013`; `v4-test_discovery-016`; `v4-test_discovery-019`; `v4-test_discovery-021`; `v4-test_discovery-025`; `v4-test_discovery-034`; `v4-test_discovery-036`; `v4-test_discovery-039`; `v4-test_discovery-045`; `v4-test_discovery-047`; `v4-test_discovery-049` |
| status_class | None | `v4-test_discovery-001`; `v4-test_discovery-005`; `v4-test_discovery-009`; `v4-test_discovery-013`; `v4-test_discovery-016`; `v4-test_discovery-019`; `v4-test_discovery-021`; `v4-test_discovery-025`; `v4-test_discovery-034`; `v4-test_discovery-036`; `v4-test_discovery-039`; `v4-test_discovery-045`; `v4-test_discovery-047`; `v4-test_discovery-049` |
| Complete case | `v4-behavior-050` | `v4-symbol_lookup-003`; `v4-behavior-047`; `v4-test_discovery-001`; `v4-test_discovery-040`; `v4-test_discovery-017`; `v4-symbol_lookup-004`; `v4-test_discovery-002`; `v4-symbol_lookup-046`; `v4-behavior-008`; `v4-test_discovery-034`; `v4-test_discovery-019`; `v4-test_discovery-049`; `v4-multi_context-014`; `v4-behavior-039`; `v4-test_discovery-044`; `v4-symbol_lookup-036` |

All losses/gains against the original baseline and v4 dev1, and per-case scope/exclusion count changes, are recorded in `development-regressions.json`. Lower returned-passage count improves precision while the absolute number of relevant passages drops from 93 to 89 against dev2; this must not be described as improved recall.

Persistent question-restriction misses:

- `v4-abstention-008` passage 0: `nexa_compute/data/qa/dedup.py:23-37` — Explicit exclusions checked against actual returned operation: Named body explicitly says placeholder and returns zero duplicates, corrective evidence rather than implemented MinHash; returning it as satisfying source violates explicit stub exclusion.
- `v4-symbol_lookup-026` passage 3: `nexa_compute/data/qa/schema.py:52-73` — Explicit operation/fixture exclusions checked; Measurement validation, EvidenceWriter in-memory/ledger updates, publication validation and JSONL reading do not identify the validated observation/measurement append_jsonl helper. Reading JSONL is the inverse of requested appending.
- `v4-test_discovery-015` passage 0: `tests/core/test_core_units.py:336-342` — The normal successful transition to half_open is a different polarity from the requested failed-trial reopening test.

Question/operation/fixture restrictions. Registered Git repo/commit/blob/line/bytes passed; no narrower tool scope or custom Git exclusion policy was configured and no configured Git-policy bypass was observed.

Exclusion-subgate comparability limit: fresh reviewer judgments treated positive synchronous/same-size/owner requirements as relevance constraints, while earlier ledgers also counted selected inverse-fixture mismatches as exclusion failures. The reported exclusion counts are the recorded judgments, but the decrease from 10 to 3 is not a clean like-for-like improvement claim. Wrong fixtures remain relevance failures and cannot pass complete-case gates. Existing judgments and prior receipts are preserved; no further adjudication was performed.

## Desktop timing observations

The root reported CPU testing complete before these 150 sequential calls. This is not controlled SLO qualification. Nearest-rank percentiles preserve first-request cold preparation, and subsequent requests are not guaranteed warm for each query cache.

| Request set | Median ms | p95 ms | p99 ms | Max ms |
|---|---:|---:|---:|---:|
| All 150 |246.602 |550.530 |703.374 |4357.701 |
| Subsequent 149 |245.898 |544.724 |636.252 |703.374 |

Measured endpoint setup/schema: 62.380ms. First retrieval: 4357.701ms. Both observed p99 values are below 750ms, while the cold maximum remains above 4 seconds; no controlled performance claim follows.

Package, pyproject and README were copied into a new dev-source snapshot; 50 source artifacts and 53 total freeze artifacts were verified. Explicit sys.path/cwd import provenance points into that immutable snapshot. The refreshed independent receipt and its metadata receipt matched before root authorization. The sole public local stdio tool was read_evidence. Separate local config/cache were used; installed code/config and all earlier snapshots/results remained unchanged.

The author never inspected v5 production implementation. Reviewer judgments are source-backed but disclose prior implementation-safety visibility. Evidence is in development-raw/, development-reviewed/,evaluation-support/development-manual.jsonl and development-regressions.json.
