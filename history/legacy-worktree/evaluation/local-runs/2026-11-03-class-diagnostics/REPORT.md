# Nexa_Code evidence selection on Nexa_Compute

The score counts questions whose first two excerpts contain both Git-pinned lines. The frozen whole-repo and stress suites are separate from the 23 scale questions. Synthetic Python files extend the real 544,677-line snapshot at 0671b821283ee2303c9cfcb250e1c27a05a61495. Each arm uses the existing SQLite index. All measurements are local.

| Eligible lines | Scale pairs (of 23) | Whole repo (of 26) | Stress (of 32) | Warm p95, old → new (ms) |
|---:|---:|---:|---:|---:|
| 544677 | 16 → 18 | 26 → 26 | 23 → 23 | 111.0 → 102.5 |
| 1000000 | 16 → 18 | 26 → 26 | 24 → 24 | 143.1 → 141.0 |
| 2000000 | 16 → 18 | 26 → 26 | 24 → 24 | 257.8 → 256.3 |

Timing uses 81 interleaved warm calls per version and size, excluding stdio. Every returned scale excerpt was checked against the selected Git blob. Each size retained every previously matched reference line and empty answer.

Two additional questions returned both requested excerpts at every size. The stage-name case now identifies test_pipeline.py:123 and pipeline.py:158. The spectral loader identifies test_shared_model_registry.py:32 and reference/base.py:23. Both responses identify candidates without claiming runtime proof.

The fresh stage paraphrase also improved, and the impossible teleport control abstained. The independent campaign receipt question still cites unrelated materials code. On the four unsupported scale controls, only two yielded empty answers. See the JSONL files for exact paths and statuses.

No new source was indexed or uploaded. This experiment measures retrieval on existing snapshots.
