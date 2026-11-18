# Indexed shell source through a test's file reference

V5 development coverage improves from 7/8 to 8/8, all three controls abstain, and the remaining incorrect static-pair output is replaced with an unlinked test/script candidate. The original independent V5 result remains failed at 1/8; this is exposed development evidence. Installed source and the live index are unchanged.

The leading regression declares ENV_SCRIPT as a path expression containing scripts/infra/load_repo_env.sh and uses that name in a formatted command. The candidate inspects those direct stable declarations in the first three lexical passages, retrieves text spans by exact indexed path, and enforces selected snapshot membership, scope prefix and successful blob state. Absolute paths and parent traversal are rejected. It does not execute the test or shell, and it does not rebuild the index.

Within the referenced script, candidate ranking uses question-token overlap with prefix matching for longer words. For preservation questions it boosts a block containing an alias-related term and an if/continue shape. That last rule is a heuristic informed by this exposed failure, not a parser-level proof of preservation semantics; it may be overfit and requires fresh qualification. A unique top span and one candidate pair are required. The script reference itself does not establish that the left side of the path expression is the repository root, that the command executed, or that the assertion proves the selected block. These are candidate excerpts, explicitly unlinked. Do not market this as generalized shell analysis.

The selected block contains the existing-key continue guard at scripts/infra/load_repo_env.sh:60. Its assertion checks the canonical access key. Read-only prior inspection proved the file and this text were already indexed; the gap was retrieval vocabulary and missing file-reference navigation. The alias/aliases FTS mismatch is retained in the separate shell-gap evidence report.

Corpus: real Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines. Existing index and two-excerpt/12-line limits preserved. No synthetic fixtures, model calls, workloads, CI, PR or live MCP restart.

| Earlier exposed set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 212.9 |
| V2 | 8 | 3 | 61.4 |
| V3 | 7 | 3 | 131.7 |
| V4 | 8 | 3 | 83.5 |

All earlier gold hits and empty states were preserved in 81 actual-corpus scale-protocol observations and 76 whole/stress observations. Their respective p95 values were 91.6 ms and 140.9 ms. Protocols differ and must not be conflated. The V4 replay uses one warm-up and three measured repetitions (33 timed calls), frozen questions/anchors and Git identity/text checks. Full requests and responses are retained in candidate-v4.jsonl. No new synthetic fixtures, index rebuild, CI, PR, training or live MCP restart.

V5 p95: 86.7 ms, zero tool errors and unstable answers. This is a separate timing run, not a controlled causal speedup.

Next: freeze a new disjoint real-workflow qualification before querying, with no source tuning during the run. Include unrelated project and non-Python obligations so the many exposed repairs face a meaningful transfer test. Independent qualification, documentation coverage, wrong-language handling, broader latency and local rollout compatibility remain unresolved. Goal remains active.
