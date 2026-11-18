# Named owner validation for the comparison shortcut

The real molecular graph-batching workflow now retrieves tests/nexa_mol/test_batch_cache.py:22-33 and nexa_train/adapters/nexa_mol/models.py:58-69, covering the frozen assertion and source operation. V6 exposed development coverage rises from 3/8 to 4/8; negative controls remain 2/3. Independent qualification still fails. No synthetic scale runs, workload launches, index rebuilds, installed source edits or MCP restart were performed.

## Cause and change

The word compares activates independent_route's parameterized-test shortcut. Before lexical retrieval, it returned a NexaSci sorted-dispatch test and an LLM implementation for a question explicitly naming Nexa Mol. The shortcut did not require a connection to that owner.

The candidate recognizes capitalized multiword names and underscore names in the question, normalizes them to path components, and verifies that they exist in the selected indexed snapshot and scope. If there is an identified owner, at least one candidate path must contain that owner component before this shortcut may return. Otherwise retrieval continues through the existing routes. This recovered the existing direct test/source link; it did not expand the output budget or index.

This is a bounded owner-name heuristic, not semantic ownership proof. Lowercase spaced names, aliases, renamed packages, and legitimate external-owner tests are not fully handled. Matching one path is not proof that every returned excerpt is relevant. Only this parameterized shortcut is changed. Other routes and the scoped-subject abstention failure remain unresolved.

## Evidence

Corpus: Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines across 2,859 files. Existing pinned Git source checks, first-two excerpts, 12-line spans and byte limits are unchanged. Full local MCP requests/responses are adjacent. V6 is now exposed development evidence; fresh fields in the original harness denote its original freeze and must not be read as fresh qualification after tuning.

| Exposed real workflow set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 248.6 |
| V2 | 8 | 3 | 65.3 |
| V3 | 7 | 3 | 150.9 |
| V4 | 8 | 3 | 102.2 |
| V5 | 8 | 3 | 99.5 |
| V6 | 4 | 2 | 111.4 |

All six sets had zero transport errors and no unstable answers. V6 still contains one budget_exceeded response from wrongly selected generated XML; that is a failed retrieval, even though the harness does not classify it as a transport error. Original independent V6 remains 3/8 and 2/3, p95 79.1 ms. Candidate V6 p95 is 111.4 ms; these sequential runs are not a causal speed comparison.

Earlier actual-corpus protocols preserve every prior gold hit and empty state across 81 and 76 observations. p95 is 99.2 ms for the 23-pair protocol and 138.3 ms for whole/stress observations. No new synthetic 1M/2M runs were executed. Timing gates, independent qualification, documentation coverage, wrong-language behavior and installation compatibility are not all satisfied.

## Next

Trace remaining performance-evidence assertion/guard windows and YAML configuration links. Reject generated test reports as code-evidence substitutes without suppressing explicit documentation requests. Revisit scope rejection with correct-owner and wrong-owner contrasts; the previous require-action patch is rejected because it hides valid evidence. Retain this candidate locally only. Goal remains active.
