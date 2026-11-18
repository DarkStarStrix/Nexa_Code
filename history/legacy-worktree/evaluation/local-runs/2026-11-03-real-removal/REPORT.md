# Real repository removal evidence — November 3, 2026

The isolated candidate now completes 4/8 exposed V2 pairs, up from 3/8, and keeps all 3 controls empty. This is development evidence. Independent qualification previously failed at 2/8 and remains failed. The source is not installed.

The cache-cleanup workflow now returns the real assertion at tests/repo/test_cache_hygiene.py:32 and the recursive deletion at scripts/repo/cache_hygiene.py:71. Previously it returned discovery/setup with neither anchor. It is an unlinked candidate: no runtime execution or removal is claimed. No filesystem cleanup operation was executed.

The selector follows a direct path assignment from an asserted missing path back to its root argument, then looks for one preceding imported operation whose implementation directly calls a recognized deletion primitive. Multiple absence assertions for that operation previously tied; the first qualifying assertion is retained. This is deliberately bounded and does not prove that the operation deletes the asserted path. Indirect deletion, dynamically dispatched operations and ambiguous multiple removers are unsupported. No project-specific file names or gold lines are embedded in the selector.

V2 MCP p95: 96.3 ms; previous exposed run 95.8 ms. V1 remains 10/16 with 3/3 controls, p95 145.5 ms. Zero tool/citation errors and zero unstable answers in three measured repetitions. Full local stdio requests and responses are retained in candidate-v1-final.jsonl and candidate-v2-final.jsonl. The V2 `fresh` flags describe the original freeze, not this exposed run.

Every prior gold hit and empty state is preserved across 81 scale-protocol and 76 whole/stress observations on the actual 544,677-line repository only, including 23/23 and 26/26. The scale-protocol p95 is 95.0 ms. Preexisting unsupported-control failures in the older whole-repository set remain failures. See regression-comparison.json.

The corpus is remote main 0671b821283ee2303c9cfcb250e1c27a05a61495, 2,859 eligible files. No new synthetic runs, CI, PR, index rebuild, server restart, training, external model or provider workload was performed. The previous route-selection report retains the independent qualification attempt and full manifests. Candidate and baseline source snapshots are saved here; installed source is unchanged.

Next: follow the SSH test's nested constructor/method call to the quoting implementation, preserving monkeypatch boundaries. Then native Rust and documentation selection. Before release, freeze a new untouched real-workflow set and require at least 80% positives and all controls. The active goal remains incomplete.
