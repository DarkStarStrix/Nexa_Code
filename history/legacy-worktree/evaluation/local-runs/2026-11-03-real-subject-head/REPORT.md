# Scoped requirement subject check with an owner contrast

V6 exposed development now has 8/8 complete positive pairs and 3/3 abstentions. The previously rejected all-subject-words filter remains rejected. This candidate preserves the correct owner's evidence while rejecting the foreign owner's unrelated excerpts. Fresh independent qualification has not yet passed.

## Evidence and change

For the same question about performance evidence retention, nexa_perf/core/store.py and its README contain evidence and retention, but the selected passages omit performance. The molecular candidate contains performance and evidence, but not retention. The earlier all-words filter wrongly rejected the valid source; the original generic two-word overlap wrongly accepted the molecular source.

For the bounded where-does-subject-require construction, the scoped fallback now requires the final subject word and at least two subject terms (or all available terms for a shorter subject) in a shortlisted passage. Existing checks for other action patterns remain unchanged. This is a noun-head approximation, not grammatical parsing or semantic entailment. Synonyms, complex noun phrases, nominal heads with trailing modifiers and other wording remain unsupported risks. Do not generalize these controls into a claim that all false premises are solved.

The explicit contrast retains nexa_perf/core/store.py anchor 62 and nexa_perf/README.md anchor 249, while the same question scoped to nexa_train/adapters/nexa_mol returns insufficient_evidence. Full responses are in scope-contrast.json. No scope expansion or out-of-scope evidence is used for that decision.

## Evaluation

Real Nexa_Compute SHA 0671b821283ee2303c9cfcb250e1c27a05a61495; 544,677 eligible lines, 2,859 files. Existing exact Git source checks, index, scope and two-excerpt/12-line limits preserved. Original fresh flags are frozen-manifest metadata, not evidence of independence after tuning.

| Exposed set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 215.4 |
| V2 | 8 | 3 | 61.6 |
| V3 | 7 | 3 | 131.1 |
| V4 | 8 | 3 | 80.3 |
| V5 | 8 | 3 | 87.6 |
| V6 | 8 | 3 | 98.3 |

Older actual-corpus regression comparisons: {'scale': {'observations': 81, 'losses': [], 'p95_ms': 93.50854100193828}, 'large-all': {'observations': 76, 'losses': [], 'p95_ms': 130.3957919953973}}

All six sets completed with zero transport errors or unstable answers. All prior gold hits and empty states are preserved across 81 and 76 older actual-corpus observations. Separate sequential timings are not a causal speed comparison. Original independent V6 remains recorded as failed at 3/8 and 2/3. Current 8/8 and 3/3 is development evidence only.

## Remaining goal gates

Freeze a disjoint real-repository qualification with independently pinned test/source obligations before querying; do not tune during that run. Do not select cases because they match the new routes. Preserve the old documentation and wrong-language failures, broader latency gates and installation compatibility gaps. No new synthetic scale runs, workloads, CI, PR, model calls, live MCP restart or index changes. Installed source remains unchanged; candidate retained in isolation. Goal remains active.
