# Nexa_Code evidence selection on Nexa_Compute

The score counts questions whose first two excerpts contain both Git-pinned lines. The frozen whole-repo and stress suites are separate from the 23 scale questions. Synthetic Python files extend the real 544,677-line snapshot at 0671b821283ee2303c9cfcb250e1c27a05a61495. Each arm uses the existing SQLite index. All measurements are local.

| Eligible lines | Scale pairs (of 23) | Whole repo (of 26) | Stress (of 32) | Warm p95, old → new (ms) |
|---:|---:|---:|---:|---:|
| 544677 | 18 → 19 | 26 → 26 | 23 → 23 | 104.8 → 111.9 |
| 1000000 | 18 → 19 | 26 → 26 | 24 → 24 | 145.4 → 147.8 |
| 2000000 | 18 → 19 | 26 → 26 | 24 → 24 | 259.2 → 255.3 |

Timing uses 81 interleaved warm calls per version and size, excluding stdio. Every returned scale excerpt was checked against the selected Git blob. Each size retained every previously matched reference line and empty answer.

The input-size question now returns tests/data/test_data_runtime.py:134 and nexa_compute/data_runtime/planner.py:34 at all sizes. The tool admits mutation-oriented tests even when the initial lexical shortlist does not identify an owner. Matching still requires an expected exception and a matching source diagnostic.

All four unsupported scale controls now yield zero excerpts. A requested action whose object is absent from the selected excerpts fails the evidence check. An affirmative symlink traversal request fails when the selected code explicitly skips symlinks. These are bounded checks, not general semantic verification. The independent campaign receipt miss and the real-repo qualification gaps remain. The acceptance set remains unqueried.

No new source was indexed or uploaded. This experiment measures retrieval on existing snapshots.

The real-repository development replay retained 1/5 complete pairs and one partial pair, with both unsupported controls still returning unlinked candidates. No tool errors or answer instability occurred. This remains a failed qualification gate.
