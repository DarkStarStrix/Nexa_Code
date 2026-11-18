# Numeric-time selection operation anchor

V5 development coverage improves from 5/8 to 6/8 complete pairs with all three controls preserved. The recovered obligation is CFD observation selection of numeric time 100 rather than lexical time 9. Independent qualification remains unmet: the original frozen V5 run scored 1/8 and is preserved separately. Installed source and the live index are unchanged.

The correct collector file was already selected, but its excerpt stopped inside setup before source = max(candidates, key=time_key) at scripts/cfd/nexacfd_collect_native_observations.py:48. The candidate locates a single min/max/sorted call using a direct local key helper whose name overlaps the question. It anchors the existing source excerpt at that operation. It excludes module/local shadowing of those builtin names and requires a stable undecorated helper. It does not add candidate files, recurse through arbitrary callbacks, or change the excerpt budget.

This remains unlinked candidate evidence: naming overlap and a static key callback do not prove numerical semantics, runtime execution or all possible side effects. The pinned real regression and actual source establish the obligation in this evaluation; the tool does not execute that regression. Global monkeypatching, aliased builtins and indirect key dispatch remain unverified.

Corpus: real Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines. Existing local index reused; no new synthetic fixtures, index rebuild, training, CI, PR or live MCP restart. The two-excerpt/12-line limits remain unchanged.

| Earlier exposed set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 223.9 |
| V2 | 8 | 3 | 63.3 |
| V3 | 7 | 3 | 127.4 |
| V4 | 8 | 3 | 81.8 |

All earlier gold hits and empty states were preserved in 81 actual-corpus scale-protocol observations and 76 whole/stress observations. Their respective p95 values were 92.3 ms and 123.5 ms. Protocols differ and must not be conflated. The V4 replay uses one warm-up and three measured repetitions (33 timed calls), frozen questions/anchors and Git identity/text checks. Full requests and responses are retained in candidate-v4.jsonl. No new synthetic fixtures, index rebuild, CI, PR, training or live MCP restart.

V5 p95: 87.4 ms, zero tool errors and unstable answers. This is a separate timing run, not a controlled causal speedup.

Next: trace citation filtering to the filter decision, then address shell environment-source retrieval and its incorrect static-pair displacement. Current V5 still has one wrong static-pair output. Independent qualification, documentation coverage, wrong-language handling and slower workload latency remain unresolved. Do not treat this exposed score as a fresh qualification. Goal remains active.
