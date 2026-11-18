# Real test-boundary selection

The rejected direct-assertion candidate lost remote-cache test evidence because its 12-line excerpt crossed into an unrelated helper. This candidate records the already-resolved test definition bounds and shifts a call-centered window backward when it would extend beyond the test. It keeps the same anchor and 12-line budget, with no extra retrieval or project import. Short tests may still have trailing surrounding context; no complete semantic slice is claimed.

Compared with the last retained test-wrapper candidate, V1 improves 10/16 to 11/16 and V8 improves 5/8 to 6/8. Every prior gold role and abstention survives across V1-V8, plus all older gold hits and empty states across 81 and 76 observations. This retains the direct-assertion scoring and narrow final-return fallback from the rejected trial, now without its observed excerpt loss. Full candidate source and cumulative two-file patch are retained.

## Measurements

Actual Nexa_Compute SHA 0671b821283ee2303c9cfcb250e1c27a05a61495: 544,677 eligible lines, 2,859 files. One local stdio evidence_workflow call, same frozen questions, 8192-byte budget and first-two 12-line excerpts. Three timed rounds after warmup. Exact source/blob/scope verification remains. Exposed sets are development evidence, not independent qualification.

| Set | Complete | Abstentions | p95 ms | Wrong static pairs |
|---|---:|---:|---:|---:|
| V1 | 11 | 3 | 240.3 | 3 |
| V2 | 8 | 3 | 92.4 | 0 |
| V3 | 7 | 3 | 136.3 | 0 |
| V4 | 8 | 3 | 83.1 | 0 |
| V5 | 8 | 3 | 90.8 | 0 |
| V6 | 8 | 3 | 100.8 | 0 |
| V7 | 8 | 3 | 136.4 | 0 |
| V8 | 6 | 1 | 164.2 | 0 |

Older actual-corpus protocols: {'scale': {'observations': 81, 'losses': [], 'p95_ms': 96.05941700283438}, 'large-all': {'observations': 76, 'losses': [], 'p95_ms': 125.81020799552789}}

## Limits and next action

Not production-ready. V8 still has two unsupported controls returning candidates and two missed positive pairs. V1 retains three pre-existing wrong static pairs, and latency gates are not all met. No semantic/runtime proof follows from a static_pair label. Next inspect detach-line selection and nonzero-control source selection, then unsupported claims and independent qualification. No new synthetic-scale runs, workload launches, CI, PR, external model calls, live index changes or live MCP restart. Installed source is unchanged; this is an isolated development candidate. Goal remains active. User stop deadline: 2026-11-04 07:45:52 UTC, finalization begins 07:30:52 UTC.
