# Nexa_Code 23-pair goal and real repository qualification

By November 10, 2026, America/New_York, a single compact read_evidence call must return both pinned lines for all 23 frozen scale questions on each of the three existing snapshots. Today it returns 18/23 on each. For any claimed improvement, compare the full per-question results, including partial hits and controls. A preserved aggregate can hide a lost case.

| Gate | Real repository | 1M-line fixture | 2M-line fixture |
|---|---:|---:|---:|
| Warm p95 ceiling, ms | 115 | 155 | 280 |
| Current paired warm p95, ms | 102.5 | 141.0 | 256.3 |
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
