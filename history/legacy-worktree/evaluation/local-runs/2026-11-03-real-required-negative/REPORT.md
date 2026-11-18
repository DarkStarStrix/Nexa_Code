# Missing-input call selection in a real retention workflow

The candidate recovers the exact exception call and guard for performance evidence retention. V6 exposed coverage rises from 5/8 to 6/8; controls remain 2/3. Installed source and index are unchanged. Independent qualification is still failed.

## Reproduced cause

The static pair selected store.put(evidence, observations) at test_evaluation.py:85, while the frozen negative call is store.put(evidence) at line 84 inside pytest.raises. The source guard at nexa_perf/core/store.py:65 was already correct. The emitted test excerpt started after the failing call.

Recognizing require plus without as a failure question alone did not fix it: the load/tampering call acquired a near-tied score and the pair selector fell back to unrelated documentation. That failed classification-only replay is preserved.

## Change

For a requirement-without question, candidate scoring recognizes an expected-exception call that omits a named, question-relevant positional parameter with a literal None default. It binds supplied positional and named arguments against the resolved signature, excludes starred arguments and keyword expansions, and applies a bounded preference to the matching omission. This distinguishes the negative input from the subsequent successful call and the later corruption test. Other wording and keyword-only defaults are not newly supported. This is a ranking preference based on static call and signature evidence, not runtime proof of failure or a general natural-language entailment system.

The final output includes tests/perf/test_evaluation.py:84-95 and nexa_perf/core/store.py:59-70. static_pair denotes the existing static call relationship, not executed behavior. Project code was not imported or launched.

## Results

Pinned real Nexa_Compute SHA 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines and 2,859 files. Existing exact-source checks and excerpt budgets preserved. No synthetic scale runs, index rebuild, workloads, CI, PR or MCP restart.

| Exposed workflow set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 211.7 |
| V2 | 8 | 3 | 60.6 |
| V3 | 7 | 3 | 127.4 |
| V4 | 8 | 3 | 80.1 |
| V5 | 8 | 3 | 88.0 |
| V6 | 6 | 2 | 98.9 |

Earlier actual-corpus regression comparison: {'scale': {'observations': 81, 'losses': [], 'p95_ms': 93.68650000396883}, 'large-all': {'observations': 76, 'losses': [], 'p95_ms': 123.54487500124378}}

All six sets have zero transport errors and unstable answers. One V6 generated-XML budget_exceeded remains a failed retrieval despite not being counted as a transport error. Earlier gold hits and empty states are preserved across 81 and 76 observations. Timing runs are sequential observations, not a controlled causal speedup. Original independent V6 qualification remains 3/8 and 2/3; later development scores are not fresh qualification.

## Remaining gates

Scoped foreign-owner retention still returns irrelevant code. Monitoring YAML/config test retrieval remains missed, and generated reports can displace source. Earlier documentation/wrong-language gaps, latency across protocols, fresh qualification and release compatibility remain unresolved. Next trace explicit configuration file references and assertions before another independent qualification. Goal stays active.
