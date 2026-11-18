# Literal equals sign in expected diagnostics

V7 exposed development improves from 7/8 to 8/8 complete pairs. Controls remain 2/3. The missing-equals query now returns tests/config/test_config_units.py:168-179 and nexa_compute/config/loader.py:63-74, covering the exception call and required guard. Qualification is not achieved.

## Reproduced cause and bounded correction

selected_block rejected the pytest.raises match string key=value because its conservative literal-character allowlist excluded the equals sign. The intended negative test was skipped and the fallback selected the nearby test for additional equals signs in a value. The candidate adds equals to that literal allowlist. Equals has no special regex meaning by itself; regex metacharacters remain excluded by the same filter. Existing call resolution, exception type, message containment and question relevance checks remain in force. The result stays unlinked_candidates, not an execution claim.

## Evidence

Real Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines and 2,859 files. Same Git source checks, scope, index and two-excerpt/12-line limits. Full local MCP input/output, summaries, source snapshots, patch and logs retained. Original fresh flags refer to initial manifest membership, not independence after tuning.

| Exposed set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 291.6 |
| V2 | 8 | 3 | 78.7 |
| V3 | 7 | 3 | 166.2 |
| V4 | 8 | 3 | 103.1 |
| V5 | 8 | 3 | 102.3 |
| V6 | 8 | 3 | 99.1 |
| V7 | 8 | 2 | 108.8 |

Older actual-corpus regression comparisons: {'scale': {'observations': 81, 'losses': [], 'p95_ms': 97.00462500040885}, 'large-all': {'observations': 76, 'losses': [], 'p95_ms': 124.50495800294448}}

All seven sets completed with zero transport errors or unstable answers. Every prior gold hit and empty state was preserved across 81 and 76 older observations. Separate timing runs are not a causal speed comparison. Original V7 independent qualification remains failed at 5/8 and 2/3; current 8/8 is development evidence.

## Remaining gates

The unsupported registry auto-scaffold claim still yields unrelated candidates. Address action/owner evidence with a valid contrasting operation, then freeze another disjoint qualification before querying. Documentation, wrong-language handling, all latency targets and release compatibility remain unresolved. No synthetic scale runs, workload launches, index rebuild, CI, PR, model calls or live MCP restart. Installed source unchanged; candidate remains isolated; goal active.
