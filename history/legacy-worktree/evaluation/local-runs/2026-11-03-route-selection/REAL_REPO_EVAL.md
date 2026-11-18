# Nexa_Code 23-pair goal and real repository qualification

> Current phase, November 3: the operator has moved evaluation to real repository workflows. Do not launch further synthetic 1M/2M runs. Retain the historical goals and receipts below. The active protocol and first results are in [the real workflow report](local-runs/2026-11-03-real-workflows/REPORT.md), with frozen tasks in `real_workflows_v1.json` and the on-demand `workflow_replay.py` runner. The broader candidate is isolated because independent coverage and abstention gates failed.

By November 10, 2026, America/New_York, a single compact read_evidence call must return both pinned lines for all 23 frozen scale questions on each of the three existing snapshots. At goal creation it returned 18/23 on each. For any claimed improvement, compare the full per-question results, including partial hits and controls. A preserved aggregate can hide a lost case.

| Gate | Real repository | 1M-line fixture | 2M-line fixture |
|---|---:|---:|---:|
| Warm p95 ceiling, ms | 115 | 155 | 280 |
| Goal-start paired warm p95, ms | 102.5 | 141.0 | 256.3 |
| Whole-repository complete pairs required | 26/26 | 26/26 | 26/26 |
| Minimum older stress complete pairs | 23/32 | 24/32 | 24/32 |

Keep every previously found gold line, including partial answers. All six absent/outside stress controls must still abstain. Require all four unsupported scale questions to return zero excerpts with insufficient evidence, up from two of four. Use the existing paired protocol for latency, with independent warm processes, rotating order, a warm-up round and 81 measured calls per version and size. Keep the observed p95 even when it misses the ceiling. At release, separately report MCP round-trip time. The latency ceilings above apply to the paired workflow measurement.

At all sizes the missing cases include input length, URL redaction, sparse-expert routing and downstream workflow blocking. The fifth is the stale ledger on the real snapshot and mirror privacy on the two enlarged snapshots. For each, identify the first lost stage: candidate retrieval, selection of the correct owning module, resolution of the call, or selection of the exact excerpt. The workflow question also requests documentation. Its existing pair score measures code and test only. Report the documentation line separately, with the additional read needed under the two-excerpt limit. Keep it out of the 23-pair denominator.

## Independent real repository tests

The two manifests use only commit 0671b821283ee2303c9cfcb250e1c27a05a61495 of Nexa_Compute (544,677 eligible lines, 2,859 files). The 1M and 2M fixtures add synthetic files and serve as distractor tests. They do not count as independent repositories. Before retrieval, both manifests pinned each question, Git seed, scope, exact blob, line and text. An outside-scope negative stores the real implementation as a forbidden witness. Each positive has one implementation and one test anchor in distinct files.

| Split | Five separate positive behaviors | Two negative controls |
|---|---|---|
| Development | Legacy NumPy split validation, live snapshot inventory race, transport exception chaining, omission of a documentation-only project, non-primary materials checkpoint writer | Foreign vector initializer inside the data package, invented remote split repair |
| Acceptance | Changed bytes during inherited artifact adoption, stable force metric selection, missing evaluation prompts, peptide-model checkpoint digest mismatch, scientific campaign recovery after data tampering | Foreign peptide digest check inside inference, invented voiceprint override |

Run the development set while iterating. Reserve the acceptance set for the candidate that passes the frozen gates. Acceptance requires at least four of five complete pairs and both controls empty. For both splits require stable answers across all measured repetitions, no tool errors, exact revision and scope, byte-for-byte valid excerpts and no out-of-scope paths. An unlinked excerpt counts as a failure on an empty-answer control. List any linked answer with neither required line as an operator-facing false positive. Record each partial or miss by identity. If a holdout result informs another change, reclassify it as development and pin a replacement holdout before another qualification. The small holdout is an engineering release check, not a population accuracy estimate.

Each arm gets two excerpts, up to 12 lines each and an 8 KiB result budget. The Git arm uses a preselected literal and the MCP arm receives the plain English question. The benchmark cannot establish runtime behavior or that an arbitrary query has a unique answer.

## Reproduce a run

From the Nexa_Code checkout, build or reuse a disposable index as described in [the stress evaluation guide](STRESS_EVAL.md). The repository path must be the same path used when building the index, even if another checkout has the same SHA. With REPO set to that checkout and DB to the configured db_path beside nexa-code-index, run the following. OUT must be a new filename. Use the acceptance manifest only at qualification.

```bash
MANIFEST=evaluation/real_repo_development_v1.json
.venv/bin/python evaluation/stress_replay.py --manifest "$MANIFEST" --compact \
    --repo "$REPO" --db-path "$DB" --output "$OUT" --repeats 3
.venv/bin/python evaluation/stress_score.py "$OUT" --manifest "$MANIFEST" --brief
```

## Starting evidence

On November 3 the installed local stdio tool completed one pair, found one partial pair, and missed three. It abstained on neither control, though both returned only in-scope unlinked candidates. The complete pair was the live snapshot inventory race. On the scaffold question, both excerpts came from the test file. The vector exception question selected the experiment mirror, and the materials rank question selected molecule batching. The seeded Git arm found four partial pairs, no complete pair, and abstained on both controls. With 21 measured calls per arm, MCP round-trip p95 was 83.2 ms and Git p95 was 80.7 ms. Neither arm had an error or unstable answer during the valid run.

The first attempt used the main checkout with the index for the isolated clone. All 28 MCP calls reported a missing snapshot. Replaying against the checkout registered in that index resolved the setup issue. The failed observations are kept alongside the valid baseline. The acceptance set was checked against Git but never sent to the retriever or Git search arm.

## First acceptance attempt, November 3

The source-navigation candidate met 23/23 at all three sizes and preserved the frozen correctness and latency gates. Its first acceptance run found 1/5 complete pairs and abstained on 1/2 controls. The full goal remains open. The detailed evidence is in local-runs/2026-11-03-source-navigation/REPORT.md. This acceptance set is now exposed. Preserve it as regression evidence when using its failures to improve the engine, and freeze a new independent set before the next qualification.

## Fixture-navigation progress and replacement qualification, November 3

The next candidate preserved 23/23 scale pairs and all previous gold hits at all sizes. Paired warm workflow p95 was 93.6/143.7/270.1 ms. A separate read_evidence replay verified identical first-two anchors for all 81 question/size combinations; the paired timing remains a workflow measurement, not an MCP round trip.

After using acceptance-v1 failures for development, that exposed set improved to 4/5 complete pairs and 2/2 empty controls. The original development set remained 1/5, with 1/2 controls empty. Neither is independent qualification. The new real_repo_acceptance_v2.json was pinned before querying and returned 3/5 complete pairs, with 1/2 controls empty. It failed the 80% plus all-controls gate. MCP round-trip p95 on v2 was 89.7 ms; seeded Git had no complete pair, all five partial pairs, both controls empty, and p95 73.4 ms. Both arms were stable with no tool errors across three measured repetitions.

The v2 suite covers checkpoint replacement, image-input validation, embedding-cache expiry, incomplete stream inventory and unconfirmed workflow cancellation. It also checks an out-of-scope cache query and the unsupported claim that cache hits restart TTL. Cache expiry selected workflow scheduling, cancellation selected runtime storage, and the TTL-reset control returned related but unsupported excerpts. Preserve v2 as development if using these failures for a fix, then freeze a new acceptance set. Complete evidence is in local-runs/2026-11-03-fixture-navigation/REPORT.md. The full goal remains active.

## Real-repository route selection, November 3

The actual-corpus-only workflow phase now completes 10/16 exposed pairs, up from 6/16 in the previous isolated candidate, with all three controls empty and MCP p95 147.2 ms. Requested documentation remains 0/2. The separately frozen `real_workflows_v2.json` failed independent qualification at 2/8 pairs and 2/3 controls (p95 94.9 ms). After using those failures for development it reached 3/8 and 3/3; that later score is exposed, not independent acceptance. Both manifests are now development/regression material. Freeze a new untouched set before any further release qualification.

All prior gold hits and empty states were preserved on the actual corpus, including 23/23 and 26/26; the old 23-pair timing workload had p95 101.1 ms. No new synthetic-size runs were performed. The candidate remains isolated and the live MCP unchanged. Complete source snapshots, qualification and exposed-run receipts, graphs and failure analysis are in [the route-selection report](local-runs/2026-11-03-route-selection/REPORT.md).
