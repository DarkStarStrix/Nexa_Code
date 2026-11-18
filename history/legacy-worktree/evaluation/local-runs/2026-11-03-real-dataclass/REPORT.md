# Frozen dataclass guard navigation — November 3, 2026

The isolated candidate now completes 6/8 exposed V2 pairs, up from 5/8, and keeps all three controls empty. V2 MCP p95 is 80.0 ms, versus 82.0 ms in the previous replay. These are exposed development results, not independent qualification. Independent qualification previously failed at 2/8 and remains unmet.

The container-image result now includes tests/runtime/test_container_contract.py:37 and nexa_infra/containers/runner.py:52. The test supplies a mutable image tag; the guard requires a content-addressed image identifier. No container or workload was launched.

The existing constructor recognizer accepted only a bare dataclass decorator. It now also accepts an imported dataclass decorator call with no positional arguments and only literal boolean frozen options. Frozen preserves generated initializer/post-init dispatch. Other decorator options remain unsupported, including init=False. Existing restrictions on inheritance, class keywords and explicit initializers remain. Results are unlinked_candidates; dynamic runtime behavior is unverified. The change contains no project names or gold lines.

V1 remains 10/16 with 3/3 controls, p95 157.5 ms. There were zero tool/citation errors and zero unstable answers across three measured repetitions after warm-up (57 timed calls per V1 arm, 33 per V2 arm). Full requests/responses are saved in candidate-v1-final.jsonl and candidate-v2-final.jsonl. V2 fresh flags describe original freeze status, not this exposed run.

All prior gold hits and empty states are preserved across 81 scale-protocol and 76 whole/stress observations on the actual corpus only, including 23/23 and 26/26. Scale-protocol p95 is 98.1 ms. Older unsupported-control failures remain failures. See regression-comparison.json.

Corpus: Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines and 2,859 files. No new synthetic runs, CI, PR, training, provider work, index rebuild or live server restart. Installed source and local work are preserved. Source snapshots and patch remain isolated in this report directory.

Remaining V2 misses are serving readiness and native PSI; requested V1 documentation remains 0/2. Native source retrieval still expects a Python negative test, so it cannot currently recover a direct Rust assertion through that route. Address native Rust source/test matching and endpoint-field navigation, then freeze a new untouched qualification set with at least 80% complete positives and every control empty. The active goal is incomplete.
