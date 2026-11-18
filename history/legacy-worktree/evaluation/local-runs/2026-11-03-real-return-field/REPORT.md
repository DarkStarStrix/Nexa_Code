# Returned metadata field through a compatibility import

V5 development coverage improves from 4/8 to 5/8 complete pairs with all three controls preserved. The recovered obligation is the original row index in distillation SFT metadata. The original independent qualification remains a failed 1/8 result; this exposed score cannot replace it. Installed source and the live index are unchanged.

The test locally imports build_record from nexa_workspace.distill.to_sft, assigns its result to record, and asserts record["meta"]["source_index"] == 42. That file does not physically exist under the compatibility namespace. nexa_workspace/distill/__init__.py imports nexa_data.distill and ends with sys.modules[__name__] = _canonical. The candidate uses this terminal imported-module assignment as a navigation hint to the canonical to_sft module. It then follows the returned dictionary's meta name to its direct dictionary construction and source_index expression at nexa_data/distill/to_sft.py:83.

The bounded selector requires a stable test-local imported callable, unique preceding result assignment, nested constant-string subscript assertion, one terminal return, and direct dictionary/name bindings. It does not change global module resolution or expand directory-based ranking. The result remains unlinked candidate evidence. The terminal package assignment is not proof of all preceding module execution; mutation, alias escape, import hooks, intervening dictionary mutations and runtime dispatch are unverified. It must not be used as semantic proof of the returned value. No project code was executed.

Corpus: real 544,677-line Nexa_Compute at 0671b821283ee2303c9cfcb250e1c27a05a61495. Existing index and 12-line/two-excerpt budgets preserved. No synthetic fixtures, index rebuild, model calls, workloads, CI or PR.

| Earlier exposed set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 232.2 |
| V2 | 8 | 3 | 60.3 |
| V3 | 7 | 3 | 127.4 |
| V4 | 8 | 3 | 79.9 |

All earlier gold hits and empty states were preserved in 81 actual-corpus scale-protocol observations and 76 whole/stress observations. Their respective p95 values were 94.7 ms and 129.1 ms. Protocols differ and must not be conflated. The V4 replay uses one warm-up and three measured repetitions (33 timed calls), frozen questions/anchors and Git identity/text checks. Full requests and responses are retained in candidate-v4.jsonl. No new synthetic fixtures, index rebuild, CI, PR, training or live MCP restart.

V5 p95: 86.7 ms, zero tool errors and unstable answers. This is a separate timing run, not a controlled causal speedup.

Next: trace citation filtering through its canonical compatibility owner and preserve the filter-decision anchor; recover the numeric-time computation anchor. The shell environment source remains missing from the initial lexical pool and its wrong-owner static pair remains unresolved. All prior independent qualification failures remain recorded; broad qualification, documentation coverage, wrong-language handling and slower workload latency are still open. Goal remains active.
