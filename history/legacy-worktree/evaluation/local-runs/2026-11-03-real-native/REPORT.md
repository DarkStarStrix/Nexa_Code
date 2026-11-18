# Direct Rust assertion retrieval — November 3, 2026

The isolated candidate completes 8/8 exposed V2 pairs, up from 7/8, and keeps all three controls empty. Warm MCP p95 is 70.1 ms, versus 69.9 ms in the previous replay. These are development results on questions used to improve the engine. Independent qualification previously failed at 2/8 and is still unmet. The source is not installed.

The native PSI result now includes rust/nexa_stats/src/regression_tests.rs:73 and rust/nexa_stats/src/tests.rs:42. The assertion passes zero buckets; the implementation returns early for empty inputs or zero buckets. No Rust code was compiled or executed.

The existing native path began with a Python negative test and could not handle this direct Rust assertion. The added bounded route activates on explicit native/Rust questions, retrieves literal assert_eq statements, matches function-name words to the question and locates a same-directory function with a relevant conditional return. It uses the exact indexed snapshot and scope. It returns unlinked_candidates. It does not prove Rust module resolution, test attributes, overload identity, macro expansion, conditional compilation or execution. It rejects block comments/raw-string constructs supported by the existing limited text recognizer, but is not a Rust parser. Same-directory identity and topic matching remain conservative retrieval heuristics, not semantic proof. No project names or gold lines are embedded in this route.

V1 remains 10/16 with 3/3 controls and p95 153.9 ms. Zero tool/citation errors and zero unstable answers across three measured repetitions after warm-up. V2 has 33 timed calls per arm, V1 57. Complete envelopes are saved in candidate-v2-final.jsonl and candidate-v1-final.jsonl. V2 fresh flags describe the original freeze only.

All previous gold hits and empty states are preserved across 81 scale-protocol and 76 whole/stress observations on the actual corpus, including 23/23 and 26/26. The scale-protocol p95 is 103.6 ms. Older unsupported-control failures remain failures. See regression-comparison.json.

Corpus: Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines and 2,859 files. No new synthetic runs, workloads, CI, PR, index rebuild or live server restart. Installed source and local work are preserved. This report retains isolated baseline/candidate snapshots, patch and full local evidence.

Next: freeze a new disjoint real-workflow qualification set before querying it; include all six module groups, indirect paths and plausible negative premises. Require at least 80% complete positives and all controls. Do not count exposed V2 as independent acceptance. V1 remains incomplete, including both documentation obligations, and should continue to challenge selection. The full active goal remains incomplete.
