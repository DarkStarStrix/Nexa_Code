# Compound diagnostic matching for a real stream failure

V7 exposed development improves from 6/8 to 7/8 complete pairs. Controls remain 2/3. The oversized-stream question now cites tests/inference/test_deployment_bridge.py:56-67 and nexa_inference/core/bridge_benchmark.py:24-35, covering the frozen call and size guard. Prior output selected the adjacent streaming-error branch instead.

## Cause and change

The question's streaming token matched the first exception block's diagnostic, while oversized did not satisfy the selector's startswith check for size. The size block was therefore not admitted even though the correct test and source were in the candidate list. The candidate recognizes bounded over/under prefixes and d/ed suffix forms around diagnostic terms. Existing resolved-call, exception-type, literal-message and shared-context checks still select the guard. No exception matching, repository source or output budgets changed.

This is morphological candidate matching, not a semantic proof or general synonym engine. It may admit other compounds; the old real-corpus regression sets are replayed to check observed effects. The output remains unlinked_candidates and does not claim the test executes. It does not exclude reports globally or solve arbitrary neighboring scenarios.

## Evaluation

Real Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines and 2,859 files. Same Git identity/text checks, scope and two-excerpt/12-line bounds. Full local MCP input/output, source snapshots, patch and logs retained. Original fresh flags describe frozen-manifest metadata, not independence after tuning.

| Exposed set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 244.4 |
| V2 | 8 | 3 | 61.8 |
| V3 | 7 | 3 | 145.4 |
| V4 | 8 | 3 | 80.9 |
| V5 | 8 | 3 | 89.6 |
| V6 | 8 | 3 | 99.7 |
| V7 | 7 | 2 | 105.3 |

Older actual-corpus regression comparison: {'scale': {'observations': 81, 'losses': [], 'p95_ms': 101.593542000046}, 'large-all': {'observations': 76, 'losses': [], 'p95_ms': 125.32774999999674}}

All seven sets completed with zero transport errors and no unstable answers. All previous gold hits and empty states are preserved across 81 and 76 older observations. Sequential timing observations do not prove causal speedup. Original independent V7 remains failed at 5/8 and 2/3; current 7/8 is development evidence.

## Remaining work

The missing-equals query still selects the neighboring extra-equals test, and the unsupported auto-scaffold claim still returns unrelated registry candidates. Fresh qualification, documentation/wrong-language gaps, broader latency gates and installation compatibility remain unresolved. No new synthetic scale runs, workload launches, index rebuild, CI, PR, model calls or live MCP restart. Installed source unchanged; candidate isolated; goal active.
