# Explicit configuration reference retrieval

V6 exposed development coverage improves from 6/8 to 7/8. Negative controls remain 2/3 and independent qualification is not achieved. The scrape-interval workflow now returns tests/infra/test_runtime_monitoring_assets.py:43-54 and nexa_infra/monitoring/runtime/prometheus/prometheus.yml:1-12, covering the frozen assertion and source value.

## Mechanism

The route inspects tests in the first three lexical passages. It resolves a stable global pathlib.Path literal plus a literal relative suffix, used by read_text inside an imported yaml.safe_load or json.loads call. Absolute paths, parent traversal and non-YAML suffixes are rejected. A direct scalar equality assertion on that loaded mapping supplies its key and expected string. The selected path is read only from successful indexed text spans belonging to the pinned snapshot and requested scope. A unique matching scalar key/value line supplies the source excerpt. The original source and document index are not modified or rebuilt.

This is explicit path navigation plus scalar text matching, not a YAML parser or proof of nested mapping identity. Quoted keys, aliases, multiline values and dynamic paths are unsupported. Duplicate matching lines do not yield a unique candidate. Runtime parsing, nested YAML semantics and assertion execution are unverified, so the result is labeled unlinked_candidates. No project imports or workloads execute.

## Results

Real Nexa_Compute commit 0671b821283ee2303c9cfcb250e1c27a05a61495; 544,677 eligible lines, 2,859 files. Existing exact Git identity and text checks, two-excerpt budget and 12-line spans remain unchanged. Full requests/responses, manifests, logs, source snapshots and patch are adjacent. Fresh fields in original replay outputs describe original frozen membership, not independent status after tuning.

| Exposed set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 223.8 |
| V2 | 8 | 3 | 60.5 |
| V3 | 7 | 3 | 132.3 |
| V4 | 8 | 3 | 80.0 |
| V5 | 8 | 3 | 89.5 |
| V6 | 7 | 2 | 96.4 |

Earlier actual-corpus comparisons: {'scale': {'observations': 81, 'losses': [], 'p95_ms': 97.16741599550005}, 'large-all': {'observations': 76, 'losses': [], 'p95_ms': 131.14375000441214}}

All six sets completed with zero transport errors and no unstable answers. The loopback query still returns budget_exceeded from selected generated XML, which remains a retrieval failure even though the harness does not count it as a transport error. All previous gold hits and empty states are preserved across 81 and 76 older actual-corpus observations. Sequential timing runs do not establish a causal speedup.

## Remaining gates

The loopback workflow checks all ports in a loaded configuration collection; the scalar route does not cover it. Scoped foreign-owner retention remains a false positive. Original independent V6 remains failed at 3/8 and 2/3; the present 7/8 is exposed development. Documentation, wrong-language behavior, all latency gates and release compatibility remain unresolved. No new synthetic scale runs, workload launches, CI, PR, remote/model calls, live index change or MCP restart. Candidate is retained in isolation, not installed. Goal stays active.
