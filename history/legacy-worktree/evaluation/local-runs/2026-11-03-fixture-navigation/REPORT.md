# Fixture-to-source navigation and independent real-repo qualification

## Result

The candidate retains 23/23 scale pairs, 26/26 whole-repository pairs, every earlier gold-line hit and all required frozen abstentions at all three sizes. Warm workflow p95 passes the 115/155/280 ms ceilings. The first two read_evidence excerpts were separately replayed and matched evidence_workflow at all 81 question/size combinations. No qualification claim follows from these frozen results.

The exposed acceptance-v1 set improved from 1/5 to 4/5 complete pairs and from 1/2 to 2/2 abstentions. Because those failures informed this change, this is development progress. A replacement acceptance-v2 set was frozen by direct Git inspection before any retrieval. It returned 3/5 complete pairs and abstained on 1/2 controls. The full SMART goal remains active and the candidate is not independently qualified.

## SMART goal and test contract

By November 10, 2026, America/New_York: return both pinned implementation and test lines for 23/23 frozen scale questions in one call at 544,677, 1M and 2M eligible lines; preserve every prior gold hit, 26/26 whole-repository pairs, stress floors 23/32, 24/32 and 24/32, all six stress abstentions and all four unsupported scale abstentions. Warm paired p95 must be at most 115/155/280 ms. Independently qualify on at least four of five previously unqueried real-repository behaviors with both negative controls empty. Do not substitute a tuned set for qualification.

Real tests use committed Nexa_Compute at 0671b821283ee2303c9cfcb250e1c27a05a61495: 544,677 eligible lines and 2,859 files. Each positive pins a question, literal Git seed, scope, blob ID, exact source text and one-based test/implementation lines before retrieval. The acceptance-v2 manifest SHA256 is f8a8834f924a44b57e00b139cb2a178c28cbd70bf191462245f51bb9d8df4e14. The larger fixtures contain synthetic distractors; they are not independent repositories. Queries do not execute repository code.

Both MCP and seeded Git receive two excerpts of at most 12 lines and an 8 KiB result budget. The Git baseline uses a frozen literal and the first two distinct matching paths; it is not a measurement of an expert agent doing iterative Git searches. Tests validate repo/SHA/scope/blob identity and byte-for-byte excerpt contents, plus repeat stability, tool errors, coverage and latency. Gold hits are retrieval evidence, not proof that the repository test passes or a behavior executes.

## What changed

Fixture mutation navigation now reads byte literals, preserves candidates retrieved through a likely owner, and adds a bounded broader test lookup. It prefers explicit diagnostics and literal evidence over topic overlap. It selects the latest matching mutation on the same syntactic receiver and follows up to six stable, directly called, undecorated functions in the same module for one hop. It includes a nearby relevant condition when the raise alone omits the identity check. These remain statically related candidates; branch reachability and object identity are not proven.

A test assertion naming a source field can now locate the unique get of that field from an input parameter of the imported function. Multiple matching reads remain ambiguous. Requested replacements and destinations unsupported by the selected passages now abstain. These checks cover bounded language patterns, not general semantic entailment.

This recovers inherited-artifact digest checks, stable force-metric selection and tampered campaign data guards. Unit tests cover an unused helper, ambiguous input reads, later writes and competing topic-only candidates, plus supported and unsupported destination claims. Initial broad lookup lost input-size and performance-store hits; preserving targeted candidates and preferring literal evidence resolved those regressions. Full final per-case logs are retained. Intermediate probes were iterative and are not all complete benchmark runs.

## Measured frozen gates

Timing uses two independently warm processes, alternating order, one warm-up and 81 measured calls per version and size. These are end-to-end local evidence_workflow calls without stdio. No workloads or index rebuilds were run.

| Eligible lines | Scale pairs before → after | Whole repo | Stress | Warm p95 before → after, ms |
|---:|---:|---:|---:|---:|
| 544,677 | 23/23 → 23/23 | 26/26 | 23/32 | 89.7 → 93.6 |
| 1,000,000 | 23/23 → 23/23 | 26/26 | 24/32 | 152.2 → 143.7 |
| 2,000,000 | 23/23 → 23/23 | 26/26 | 24/32 | 284.2 → 270.1 |

The baseline is the previously installed source-navigation candidate, already at 23/23. The goal began at 18/23. Candidate latency increased 3.9 ms on the real snapshot in this paired replay and decreased at the larger sizes. Tail timing varies between runs; these measurements do not establish a universal latency reduction.

## Real-repository results

| Set | Complete pairs | Empty controls | MCP p95, ms | Seeded Git complete pairs | Git p95, ms |
|---|---:|---:|---:|---:|---:|
| Original development v1 | 1/5 | 1/2 | 86.2 | 0/5 | 98.5 |
| Exposed acceptance v1 | 4/5 | 2/2 | 95.2 | 0/5 | 76.2 |
| Fresh acceptance v2 | 3/5 | 1/2 | 89.7 | 0/5 | 73.4 |

Each set has one warm-up and three measured repetitions: 21 measured calls per arm. All three current MCP runs had zero errors and stable answers; that does not prove future calls cannot fail. The development set still misses legacy array validation, vector exception chaining and non-primary materials checkpoint writers, and returns two test excerpts for the documentation-project case. Its foreign-vector control still returns in-scope but irrelevant candidates.

The fresh set was chosen across five different module behaviors without consulting candidate outputs:

| Case | Gold implementation / test | Outcome |
|---|---|---|
| Failed checkpoint replacement | nexa_train/core/training/checkpoint.py:26; tests/training/test_checkpoint_failure_paths.py:19 | Complete |
| Protected image distribution removal | nexa_infra/docker/project_spec.py:54; tests/repo/test_project_image_spec.py:84 | Complete |
| Embedding cache TTL expiry | nexa_inference/spectral/caching.py:24; tests/inference/test_inference_features.py:65 | Miss: workflow scheduler selected |
| Incomplete stream inventory | nexa_data/adapters/nexa_sci/stream_selection.py:14; tests/nexa_sci/test_stream_selection.py:38 | Complete |
| Unconfirmed workflow stop | nexa_compute/workflows/scheduler.py:158; tests/workflows/test_artifact_and_cancellation_integrity.py:115 | Miss: runtime lease/store selected |
| Cache TTL within nexa_models | Real cache stored as a forbidden out-of-scope witness | Correctly empty |
| Successful cache hits restart TTL | No such behavior; get only updates LRU order, set writes the timestamp | Failed control: unlinked cache/server passages returned |

Both fresh positive misses returned a static_pair without either required line. The status only describes a static call relationship, not support for the question. The sliding-expiry control returned unlinked_candidates rather than claiming a proven link, but still fails the required empty-answer gate. The false-premise failure cannot be explained away as a successful search for related code.

## Verification and next work

Final regression suite: 109 tests passed. An optional Ruff pass reported 13 import-order, regex-alias and unused-unpack style findings in the touched files; no claim of a clean lint suite is made. Existing unclosed-SQLite ResourceWarnings remain; they were already present and are not counted as proof of clean resource lifecycle. A mistakenly invoked intermediate suite used the installed source rather than the staged candidate and failed to import the new helper; its log remains separate from the final run. Preserve the code index, document index, registry and all preexisting source edits. No schema changes, indexing, uploads, training, CI or PR actions are part of this change.

The next bounded task is to separate subject ownership from generic lifetime words: the cache-expiry question selected workflow lifecycle code, and cancellation selected runtime lease storage. Trace the requested class/operation through the test fixture and keep explicit subject matches ahead of incidental TTL/ownership overlap. Independently, check requested state writes against the selected method: an LRU reorder does not restart a timestamp. Acceptance-v2 is now exposed; if its failures inform code, reclassify it as development and freeze a replacement set before another qualification. Keep the original questions and failures unchanged.

Both installed stdio entry points were initialized in isolated configurations. Nexa_Code and legacy lab-memory identities were preserved, tool discovery succeeded, and each returned the pinned science-adoption test and helper guard. Full request/response receipts are in installed-smoke.json. Existing app MCP processes were not restarted. All preexisting Python sources outside the three intended engine files matched the staged baseline byte for byte.
