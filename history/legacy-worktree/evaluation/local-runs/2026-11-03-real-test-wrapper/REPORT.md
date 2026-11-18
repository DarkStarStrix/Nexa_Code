# Test-local return wrapper navigation

V8 exposed development improves from 4/8 to 5/8 complete pairs. Controls remain 1/3 and p95 remains above the desired actual-corpus target. The code-change control now includes tests/nexa_sci/test_telemetry_control.py:121-132 and projects/nexa_sci/tools/benchmark_telemetry.py:83-94, covering both frozen obligations. Independent qualification remains failed.

## Trace and correction

The leading test was already lexical rank 1 and its source guard rank 4. No static pair or assertion route resolved the test's local verify wrapper, and fallback refinement replaced it with an unrelated training-recovery test. The wrapper contains a single return of an imported verifier call.

The selected exception-block route now has a bounded fallback: when normal call resolution fails, inspect a stable module-level, undecorated local function called by the test. Permit a docstring plus one return statement containing a call to a non-shadowed imported function. Resolve that function through the existing from_module lookup. Keep the test's actual exception block and existing diagnostic/type/relevance checks. No recursive helper traversal or global source import is added.

This is an unlinked candidate route. Argument transformations, monkeypatching, imported runtime behavior and exception reachability are not proved. The direct return establishes where to inspect, not that the guard executed. Wider local helper shapes are unsupported.

## Evaluation

Real Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines and 2,859 files. Existing Git source checks, scope/index policies and two-excerpt/12-line limits unchanged. Full requests/responses, source snapshots, patch and selection traces retained. Fresh flags in the original manifests do not make tuned results independent.

| Exposed set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 232.6 |
| V2 | 8 | 3 | 69.5 |
| V3 | 7 | 3 | 152.4 |
| V4 | 8 | 3 | 86.6 |
| V5 | 8 | 3 | 89.6 |
| V6 | 8 | 3 | 100.6 |
| V7 | 8 | 3 | 109.1 |
| V8 | 5 | 1 | 162.8 |

Older actual-corpus regression comparison: {'scale': {'observations': 81, 'losses': [], 'p95_ms': 97.49420799926156}, 'large-all': {'observations': 76, 'losses': [], 'p95_ms': 141.3224159987294}}

All eight final sets have zero transport errors and no unstable answers. Every prior gold hit and empty state is preserved across 81 and 76 older observations. Separate timing runs are not a causal speed comparison. Original independent V8 remains failed at 4/8 and 1/3; current 5/8 is development evidence.

## Next

Preserve the leading NaN test when selecting its already-resolved snapshot method, and locate the detach operation rather than the neighboring schema guard. The nonzero-control case still returns duplicate test excerpts. Two false-premise controls, latency, independent qualification, older documentation/wrong-language gaps and installation compatibility remain unresolved. No new synthetic scale runs, workloads, index rebuild, CI, PR, model calls or live MCP restart. Installed source unchanged; candidate isolated; goal active.
