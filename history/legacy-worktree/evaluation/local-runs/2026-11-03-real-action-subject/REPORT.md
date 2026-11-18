# Scoped action and subject agreement

The NaN-repair false premise was admitted because recovery.py contains temporary.replace(path). The existing explicit-action route matched replace but bypassed scoped subject relevance for non-creation actions. The candidate applies the existing scoped subject check after all explicit actions, and recognizes automatically replace when extracting the subject. It does not interpret arbitrary natural-language semantics or infer absence across the repository.

The false premise now abstains. A separately pinned positive contrast asks where recovery automatically replaces the retained history file; both baseline and candidate return recovery.py:100. This checks that the change does not simply ban replace. The exact revision, question, required line, source text, and complete responses are retained in contrast-frozen.json and the contrast result files. That single contrast is not independent qualification.

V8 retains 8/8 positive pairs and improves to 2/3 unsupported-question abstentions. The remaining control asks whether a passed artifact permits nonzero deterministic differences; the candidate returns the rejecting guard as unlinked evidence. That is counterevidence, not support, and still fails the frozen abstention requirement. Do not relabel it as passing. V1's three pre-existing wrong static pairs and fresh qualification remain unresolved. This candidate is not a qualified rollout.


## Measured evidence

Actual Nexa_Compute SHA 0671b821283ee2303c9cfcb250e1c27a05a61495; 544,677 eligible lines, 2,859 files. One stdio evidence_workflow call, same frozen questions and output budget. Three measured rounds after warmup. Exposed sets are development evidence; fresh flags in manifests do not requalify them. Git is a fixed literal-search baseline, not an adaptive agent.

| Set | MCP pairs | MCP abstentions | MCP p95 ms | Git pairs | Git p95 ms | Wrong static pairs |
|---|---:|---:|---:|---:|---:|---:|
| V1 | 11 | 3 | 238.4 | 2 | 720.0 | 3 |
| V2 | 8 | 3 | 67.6 | 1 | 85.5 | 0 |
| V3 | 7 | 3 | 127.4 | 1 | 84.4 | 0 |
| V4 | 8 | 3 | 82.7 | 0 | 82.1 | 0 |
| V5 | 8 | 3 | 95.9 | 1 | 137.1 | 0 |
| V6 | 8 | 3 | 106.4 | 2 | 104.1 | 0 |
| V7 | 8 | 3 | 110.1 | 2 | 84.0 | 0 |
| V8 | 8 | 2 | 168.9 | 2 | 91.3 | 0 |

Every previous gold role and abstention is preserved. No transport errors or unstable answers. Older actual-corpus regression protocols: {'scale': {'observations': 81, 'losses': [], 'p95_ms': 94.49183399556205}, 'large-all': {'observations': 76, 'losses': [], 'p95_ms': 139.8022920038784}}

Installed source and index remain unchanged. No synthetic-size runs, workload execution, CI, PR, external model calls, or live MCP restart. This is an isolated candidate, not rollout qualification. Timing differences across separate runs are observational, not a causal speedup claim. The goal remains unmet. User stop deadline is retained in user-deadline.json.
