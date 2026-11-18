# Default field retrieval through a test import

V7 exposed development improves from 5/8 to 6/8 complete pairs. Controls remain 2/3. The optimizer-default question now returns tests/config/test_config_units.py:51-62 and nexa_compute/config/schema.py:73-84, covering the frozen assertion and declaration. No project-specific NexaMat pair is substituted.

## Diagnosis

With 0.001 in the query, the required test was lexical rank 41 and the declaration absent. Replacing only the numeric spelling with 1e-3 moved the test to rank 1 but still returned the wrong project pair. Naming OptimizerConfig admitted the source but selected a different assertion. Removing the number still missed. All four raw diagnostic responses are preserved. Numeric tokenization is only part of the issue; declaration navigation is missing from the existing method-call routes.

## Candidate

For default questions, retrieve six tests whose symbol names contain default. Resolve a stable no-argument constructor assignment through a module-level imported class to its directly declared annotated field. Match a literal field value (or the first literal pydantic.Field argument) to the test's equality assertion or pytest.approx argument. Where the question contains numbers, match numeric values independent of decimal/scientific notation to distinguish different defaults. Require one candidate pair. This brings the declaration into retrieval without requiring the question to name the class.

The route is bounded and emits unlinked_candidates: constructors, inherited behavior, validators, dynamic defaults, decorators, alias exports and runtime Field semantics are not proved. It does not execute imports. Numeric matching is a ranking restriction, not a numeric reasoning engine. The initial unfiltered route found multiple defaults and did not improve coverage; that replay and its construction script are retained.

## Real-repository evidence

Pinned Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495; 544,677 eligible lines across 2,859 files. Existing source identity checks, index, scope and excerpt budgets preserved. No synthetic scale runs, workload launches, CI, PR, model calls, MCP restart or installed-source changes.

| Exposed set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 208.0 |
| V2 | 8 | 3 | 57.0 |
| V3 | 7 | 3 | 137.4 |
| V4 | 8 | 3 | 93.8 |
| V5 | 8 | 3 | 100.4 |
| V6 | 8 | 3 | 101.2 |
| V7 | 6 | 2 | 100.8 |

Older actual-corpus regressions: {'scale': {'observations': 81, 'losses': [], 'p95_ms': 97.15070799575187}, 'large-all': {'observations': 76, 'losses': [], 'p95_ms': 145.12687499518506}}

All sets completed with zero transport errors or unstable answers. Every previous gold hit and empty state is preserved in 81 and 76 older observations. Separate sequential timing runs do not establish causal speedup. Original independent V7 remains failed at 5/8 and 2/3; current results are exposed development, regardless of original manifest fresh flags.

## Next

Fix adjacent exception-block selection for the oversized-stream case and missing-versus-extra-equals scenario selection. The unsupported registry auto-scaffold claim still yields irrelevant candidates. Fresh qualification, documentation/wrong-language gaps, all latency targets and release compatibility remain unresolved. Goal stays active. Candidate remains isolated.
