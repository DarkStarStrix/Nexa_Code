# Nexa_Code evidence selection on Nexa_Compute

The score counts questions whose first two excerpts contain both Git-pinned lines. The frozen whole-repo and stress suites are separate from the 23 scale questions. Synthetic Python files extend the real 544,677-line snapshot at 0671b821283ee2303c9cfcb250e1c27a05a61495. Each arm uses the existing SQLite index. All measurements are local.

| Eligible lines | Scale pairs (of 23) | Whole repo (of 26) | Stress (of 32) | Warm p95, old → new (ms) |
|---:|---:|---:|---:|---:|
| 544677 | 19 → 23 | 26 → 26 | 23 → 23 | 96.5 → 91.7 |
| 1000000 | 19 → 23 | 26 → 26 | 24 → 24 | 144.1 → 151.7 |
| 2000000 | 19 → 23 | 26 → 26 | 24 → 24 | 249.4 → 262.7 |

Timing uses 81 interleaved warm calls per version and size, excluding stdio. Every returned scale excerpt was checked against the selected Git blob. Each size retained every previously matched reference line and empty answer.

This candidate recovered the malformed-URL callback, invalid-JSON workflow state, stale-ledger method, parameterized dispatch implementation and symlink mirror cases. The small repository had four missing pairs, and the larger snapshots had a different four. Test-first retrieval now follows named methods and fixture operations into their actual imported source. All 23 required pairs are present at each size. All previous partial and complete gold hits are retained.

The first broad parameterized route selected unrelated model tests for generic reference questions. Those failed observations remain in staging under rejected-broad-parameter-route. The final route requires shared subject terms, and a regression test rejects the unrelated reference-registry question. This narrows candidate selection without claiming execution proof.

The production changes are covered by 105 tests. They include unused/rebound regex callbacks, invalid versus valid JSON fixtures, unrelated exception handlers, missing lexical implementation candidates, and shadowed class imports. Existing unclosed-SQLite ResourceWarnings remain.

## Independent acceptance failure

The reserved acceptance manifest was queried for the first time after the frozen scale and latency gates passed. Through the real local MCP stdio entry point, the result was 1/5 complete pairs, 1 partial and 3 misses. Only one of two unsupported controls abstained. MCP round-trip p95 was 122.4 ms over 21 timed calls. There were no tool errors or unstable answers. Seeded Git had zero complete pairs, four partials and both controls empty.

The artifact-adoption question selected a scientific continuation test from a different subsystem. The force-metric question selected the right files but missed both pinned lines. The evaluation-configuration question selected an unrelated router test. Scientific recovery returned the guard with a neighboring success-path test, omitting the failure assertion. The unsupported voiceprint override returned candidate code about digests without establishing the requested override. Peptide checkpoint reuse was complete, and its out-of-scope control abstained.

The full goal remains open. Treat the acceptance suite as exposed from this point onward. If its failures guide implementation, retain it as regression evidence and freeze a replacement acceptance set before the next qualification. Passing the 23 scale questions does not establish the requested generalization gate. The next work should address selection of the correct operation and exact failure assertion across these independent cases.
