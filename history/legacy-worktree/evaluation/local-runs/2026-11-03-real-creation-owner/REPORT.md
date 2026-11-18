# Scoped creation-owner check

V7 exposed development now passes 8/8 positive pairs and 3/3 abstentions. The unsupported documentation-registry auto-scaffold claim returns insufficient_evidence. The valid model-registry database initialization question and documentation-registry manifest-skipping question preserve their prior evidence. Fresh qualification has not passed.

## Cause and changes

The false positive came from ModelRegistry.__init__ calling create_registry on a database path, not from the documentation ProjectRegistry. The scoped subject check did not recognize creation verbs, and the explicit automatically action path bypassed that check. Adding verb recognition alone had no effect; its failed replay is retained. Scoped explicit creation questions now run the subject check too. Subject terms must be supported by selected passage content, symbol or path under the existing check. This prevents the model-registry snippet from being offered as documentation-project-registry evidence.

Exercising the previously bypassed path exposed an uninitialized hints local; the first attempt raised UnboundLocalError. The query-derived hints are now initialized before branching, with the old branch-local assignment removed. The failed run is preserved under uninitialized-hints files; final replay has zero errors. No installed engine was affected.

This remains a lexical subject check for a bounded wording pattern, not proof of a creation side effect. Descriptive synonyms and complex subject phrases may still cause false abstention. It does not establish that automatic behavior exists merely because owner terms match. Both contrasts and all prior real sets are tested to bound observed regression risk.

## Contrasts

The false automatic-manifest question now abstains. The model-registry initialization question still cites nexa_compute/core/registry.py at anchor 151. The valid skip-unscaffolded-directories question still cites nexa_compute/core/project_registry.py at anchor 141. Baseline and candidate response JSON are retained; the unchanged duplicate excerpt in the database contrast is an existing presentation limitation.

## Evaluation

Real Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495; 544,677 eligible lines, 2,859 files. Same pinned source checks, scope, index and excerpt limits. Full requests/responses, source snapshots, logs and patch are retained. Original fresh flags describe initial manifest membership, not independence after tuning.

| Exposed set | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 245.8 |
| V2 | 8 | 3 | 64.6 |
| V3 | 7 | 3 | 153.0 |
| V4 | 8 | 3 | 98.4 |
| V5 | 8 | 3 | 89.5 |
| V6 | 8 | 3 | 100.8 |
| V7 | 8 | 3 | 106.1 |

Older actual-corpus regressions: {'scale': {'observations': 81, 'losses': [], 'p95_ms': 104.99270899890689}, 'large-all': {'observations': 76, 'losses': [], 'p95_ms': 138.46516600460745}}

All seven final sets have zero transport errors and no unstable answers. All previous gold hits and empty states are preserved across 81 and 76 observations. Sequential timings do not establish a causal speedup. Original independent V7 remains failed at 5/8 and 2/3; current pass is development evidence only.

## Next

Freeze another disjoint real-repository qualification before any query and do not tune within that run. Preserve documentation/wrong-language gaps, broader latency requirements and rollout compatibility limits. No new synthetic scale runs, workloads, CI, PR, remote/model calls, index changes or live MCP restart. Installed source unchanged. Candidate isolated. Goal remains active.
