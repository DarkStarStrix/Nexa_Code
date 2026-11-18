# SSH evidence navigation — November 3, 2026

The isolated candidate completes 5/8 exposed V2 pairs, up from 4/8, with all 3 controls empty. MCP warm p95 is 82.0 ms (previous exposed run 96.3 ms). These are development results. The independent qualification attempt previously failed at 2/8 and remains failed. No source was installed.

The SSH result now includes tests/infra/test_experiment_ssh.py:21 and nexa_infra/experiments/core/controller.py:49, rather than two excerpts from the test. The implementation quotes the command via shlex.join; the assertion checks shlex.split of the captured remote command against the original arguments. Nothing was executed over SSH.

The change resolves a class constructor qualified through an imported module, then identifies a candidate method transformation of an argument that the test compares after a same-library operation. It follows a nested constructor/method call instead of requiring a receiver assignment. It returns unlinked_candidates, not a semantic or runtime proof. A shared library does not prove two operations are inverses, and the monkeypatched subprocess boundary remains unverified. Dynamic dispatch, multiple possible transforms and indirect values remain unsupported. No project file names or gold lines are embedded in the selector.

V1 remains 10/16 with 3/3 controls; MCP p95 155.4 ms. Across both manifests there were zero tool/citation errors and zero unstable answers in three measured repeats after warm-up. V2 contains 33 timed calls per arm; V1 57. Full envelopes are retained in candidate-v2-final.jsonl and candidate-v1-final.jsonl. V2 fresh flags record original freeze status; this run is exposed.

All prior gold hits and empty states are preserved in 81 scale-protocol and 76 whole/stress observations on the actual repository, including 23/23 and 26/26. Scale-protocol p95 is 101.1 ms. Older unsupported-control failures remain recorded as failures. See regression-comparison.json.

Corpus: Nexa_Compute commit 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines and 2,859 files. No synthetic runs, project imports, training/provider workload, CI, PR, index rebuild or live server restart. Installed source and local work are preserved. The candidate stays isolated.

Remaining V2 misses: serving readiness, decorated container-image contract and native PSI. Documentation remains 0/2 in V1. Address those paths, then freeze a new untouched real-repository qualification set. Require at least 80% complete positives and all controls before adoption. The full active goal is incomplete.
