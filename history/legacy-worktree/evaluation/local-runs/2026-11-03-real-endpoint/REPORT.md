# Endpoint-field evidence selection — November 3, 2026

The isolated candidate completes 7/8 exposed V2 pairs, up from 6/8, with all three controls empty. V2 MCP warm p95 is 69.9 ms, compared with 80.0 ms in the previous replay. This is exposed development evidence. Independent qualification previously failed at 2/8; reaching 7/8 here does not qualify this candidate.

The readiness result includes tests/inference/test_inference_server_runtime.py:56 and nexa_inference/serving/server.py:136. It follows a boolean assertion on a response JSON field, a literal GET path, the imported FastAPI TestClient receiving server.app, an imported server class, and a same-path decorated handler returning that dictionary field. The first trial admitted several response fields and tied; limiting this route to boolean equality/identity assertions resolves the intended evidence. Both trial receipts are preserved.

The result is unlinked_candidates: this traces matching static declarations, not runtime registration or server behavior. It does not prove the server app has not been replaced, that the registration method executes, that middleware preserves the response, or that decorators are dynamically unchanged. Ambiguous paths/fields do not establish a match. The filter only activates for explicit field/boolean/exposure wording and does not constitute general semantic validation. No server or model was launched. The unsupported claim that readiness reloads failed weights remains empty.

V1 remains 10/16 with 3/3 controls and p95 156.8 ms. Zero tool/citation errors and zero unstable answers across three measured repetitions after warm-up. V2 has 33 timed calls per arm, V1 57. Full requests/responses are saved in candidate-v2-bool.jsonl and candidate-v1-final.jsonl. V2 fresh flags describe original freeze status, not this exposed run.

All previous gold hits and empty states are preserved across 81 scale-protocol and 76 whole/stress observations on the actual corpus only, including 23/23 and 26/26. Scale-protocol p95 is 102.1 ms. Older unsupported-control failures remain failures. See regression-comparison.json.

Corpus: Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines and 2,859 files. No synthetic runs, project workloads, CI, PR, paid compute, index rebuild or live server restart. Installed source and existing work are preserved. Candidate code and baseline snapshots remain isolated here.

The remaining V2 miss is native PSI. Requested V1 documentation remains 0/2. Native retrieval currently starts from Python negative tests and lacks a direct Rust assertion route. Address that gap, then freeze a new disjoint real-workflow qualification set. Require at least 80% complete positives and all negative controls before adoption. The full active goal remains incomplete.
