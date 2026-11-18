# Independent real-repository qualification V8 — failed

Frozen candidate: preceding creation-owner candidate, unchanged throughout replay and diagnostic tracing. Corpus: Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines and 2,859 files. Manifest SHA256 f25cb647ddb46416265ef48c2f056a48150e240a9b9eeebc4666d23cd65851e1. Source identity is in source-freeze.json.

Eight positives cover snapshot publication, metric accumulation and numerical-control provenance across three real test families; all exact gold anchors passed the prior-exposure check before querying. Three controls concern unsupported checksum ignoring, NaN replacement and trusting a passed flag despite nonzero differences. These were grounded in inspected repository code. This is not a random population sample or full six-module qualification. Existing tests include controlled fixture data; no new synthetic corpus/fixtures were created, no project tests or workloads executed, and only local retrieval over committed source ran.

| Arm | Complete positives | Controls abstained | Warm p50 ms | Warm p95 ms |
|---|---:|---:|---:|---:|
| mcp | 4/8 | 1/3 | 71.4 | 163.6 |
| git | 2/8 | 3/3 | 72.2 | 90.7 |

Gate: at least 7/8 positives and all controls. Result: failed. The 164 ms MCP p95 also exceeds the actual-corpus 115 ms aspiration, though this is a different query protocol. Both arms had zero transport errors and no unstable outputs across one warmup and three measured repetitions (33 timed calls). Git uses the fixed literal seed and equal output budget, not adaptive agent search. No source tuning occurred.

## Diagnoses

- telemetry-detach: required test rank 1; exact detach line absent from lexical pool though another span of the source file ranks 11. Final static pair cites accumulation/schema lines 29-40 rather than detach at line 21. Source resolution reaches the method; behavior anchor selection misses the requested operation.
- telemetry-nan: correct test rank 1; source absent from lexical pool. Later source resolution finds snapshot lines 35-46, but final pairing replaces the test with memory-loop code. Implementation is present, test obligation is lost.
- control-code: correct test ranks 1/3 and source rank 4, but final output pairs the correct source guard with an unrelated training-recovery test. Candidate recall is sufficient; selection loses the test.
- control-nonzero: test ranks 4/6 and source ranks 7/34. Final output contains two overlapping test excerpts, omitting the source guard. No larger output budget is justified by this result.
- telemetry-repair-nan: unsupported automatic replacement returns recovery.py lines 94-105, a different behavior/owner.
- control-trust-passed: returned benchmark lines 113-132 actually contain the rejection guard and limited acceptance metadata, but the tool labels them unlinked candidates rather than recognizing the false premise. This is a contradiction/abstention classification gap, not evidence that the repository accepts the premise. The frozen abstention criterion remains failed; do not relabel the score after seeing results.

## Next step

Trace preservation of leading test obligations through pairing/refinement before adding more broad lexical routes. For false premises, distinguish contradicting source from supporting source explicitly; do not silently count counterevidence as a passing abstention under the existing frozen protocol. Profile the high-latency calls after correcting quality, using the same set. V8 is now exposed development; future tuning requires another untouched qualification.

## Evidence and limits

Full MCP/Git replay, summaries, manifest, frozen source and rank traces retained. Prior V7 development pass remains development evidence only. No installation, live index change, project imports, model calls, GPU/remote/provider workloads, CI or PR. Documentation/wrong-language gaps, all latency gates and release compatibility remain unresolved. Overall goal active and unachieved.
