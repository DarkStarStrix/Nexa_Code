# Nexa_Code 0.2.2 on Nexa_Compute

The local engine now follows repeated objects in a failing test and a method called on an unambiguously constructed local receiver. It can resolve an explicit package re-export. The emitted excerpts remain static candidates for review. A SQLite read-only connection may map up to 512 MiB of the existing index on supported hosts.

| Eligible lines | Files | Index size (MiB) | Pairs before / after (of 23) | Warm p95 before / after (ms) | Peak process RSS before / after (MiB) |
|---:|---:|---:|---:|---:|---:|
| 544,677 | 2,859 | 106.7 | 12 / 16 | 118.3 / 97.6 | 133 / 145 |
| 1,000,000 | 5,718 | 202.9 | 12 / 16 | 153.5 / 144.1 | 133 / 165 |
| 2,000,000 | 11,436 | 416.4 | 12 / 16 | 261.2 / 249.4 | 133 / 199 |

The base is commit 0671b821283ee2303c9cfcb250e1c27a05a61495. Larger commits retain those files and add distinct synthetic Python modules. Each fixture has its own newly built index. The same 27 questions (23 positive, four controls) were scored on each size. A pair requires both pinned lines inside the first two excerpts. Each returned excerpt was checked against Git bytes, blob and scope. Two of the four controls return empty and two return unlinked candidates, matching the previous build. The ledger prompt and duplicate-ID question were diagnosed before this release. Three exploratory questions were inspected during development. Two further questions on hydration and provenance were pinned after tuning and scored 2/2 on each size, compared with 1/2 previously.

Timings in the table use one persistent process per arm, alternating execution order on the same questions and size. Each process runs one warm-up round and three measured rounds, giving 81 observations per arm per size. Durations cover the evidence workflow call. Git scoring, pipe transport and process startup are excluded. Peak RSS is process high-water, cumulative across sizes on this Mac.

On the actual corpus, the separately measured public stdio benchmark retained 26/26 whole-repo pairs and 23/32 stress pairs. Whole-repo warm p95 was 110.3 → 110.8 ms. Earlier stress p95 was 129.8 → 147.5 ms. On 1M and 2M fixture snapshots, 76 frozen and stress cases per arm retained every previously matched anchor and empty result. Each large fixture had 26/26 whole-repo pairs and 24/32 stress pairs.

The four recovered cases on each size cover duplicate observations, CFD collation, duplicate hydration destinations and stale ledger writes. Seven of the 23 positive questions still miss a pair at each size. Earlier timing trials used sequential arm runs and are not the source of the table. A faster prototype restricted definition search to symbol names. It lost a catalog pair and four earlier stress pairs on the base corpus and was discarded.

See paired.jsonl for individual timings, old-scale.jsonl and new-scale.jsonl for returned anchor identities, and large-summary.json for regression comparisons. The base source is real Nexa_Compute. Repository growth outside these synthetic distractors and latency on other hosts remain unmeasured.
