# Bounded request interpretation — 2026-11-17

Replaced the source-vocabulary acceptance heuristic with typed request parsing for the two existing witnessed contracts. This improves paraphrase handling without adding English words to the retrieved-source allowlist. It does not establish general repository-wide question understanding.

## Contract and design

Request framing (show/find/which assertion, evidentiary verbs and their grammatical forms) is consumed independently of evidence. The remaining request must describe a supported subject, condition and outcome. Checkpoint requests map to previous-byte preservation on serialization failure; launcher requests map to unsupported-backend inspection rejection, optionally specifying exit code 2 or a diagnostic. A second clause can refer to the sole named serialization failure event. Unconsumed technical clauses, unsupported numbers, polarity, universal guarantees and unknown modifiers do not acquire support from words found elsewhere in a source file: they abstain.

The parser selects a witness; it never creates proof. The unchanged AST witnesses must still resolve the test import/call, same-path bytes assertion and staged replacement, or launcher call/exception/exit-code/stderr assertion and actual parser guard. Git revision, blob and excerpt verification remains in place. Class lookup remains on its existing route.

Files changed in the installed editable checkout `/Users/allanmurimiwandia/lab-memory-mcp`:

- `nexa_code/request_claims.py`: new bounded typed request parser.
- `nexa_code/behavior_relationships.py`: dispatch via the parser, removing the context-token allowlist and inflection workaround. AST witnesses unchanged.
- `tests/test_request_claims.py`: framing equivalence, explicit constraints, polarity, unsupported events and serialization-event reference tests.

All pre-existing changes were preserved. The original modified behavior module is saved byte-for-byte as `behavior_relationships.before.py`, with hashes in `manifest.json`. No document/index migration, indexing refresh, CI, provider calls, PR or app-process termination occurred.

## Identity and method

Remote main was checked via `git ls-remote origin refs/heads/main`: `ba09210c4385a6259c9b23dd65800cacad8029d0`. Registered repo: `nexa`. Benchmarks launch the actual local `nexa-code-mcp` stdio entry point; installed module paths were confirmed to point to the edited checkout. These are direct stdio checks, not app-connector qualification.

Fresh questions and exact required anchors were frozen in `fresh-questions.json` before implementation. The set has eight answerable questions covering checkpoint/launcher paraphrases and eight boundary questions. No fresh-case failure guided a change: all eight answerable and all eight boundary questions passed on the first candidate evaluation. A later historical replay exposed one old serialization/failure reference case; its fix was tested separately, then all fresh cases were rerun.

Each fresh set was run in three new MCP server processes, one call per question per process: 48 calls per version. Baseline loaded the preserved original behavior module in a fresh process; the candidate uses the installed edited source. Timing spans writing the JSON-RPC request through reading its response. Git verification is performed after that interval. Server initialization/discovery and process startup are excluded. All published excerpts were independently checked against Git for SHA, blob identity, lines and exact text. These small descriptive measurements are not the earlier production latency qualification protocol.

## Results

| Measure | Baseline | Candidate |
|---|---:|---:|
| Distinct fresh answerable complete pairs | 1/8 | 8/8 |
| Distinct required abstentions | 8/8 | 8/8 |
| Answerable calls across three processes | 3/24 | 24/24 |
| Required abstention calls | 24/24 | 24/24 |
| Overall median end-to-end | 53.1 ms | 37.6 ms |
| Overall p95 end-to-end | 75.6 ms | 77.3 ms |
| Answerable-only p95 | 73.8 ms | 30.2 ms |

The overall tail did not improve (about 1.7 ms higher in this sample). Boundary abstentions still go through broader fallback work. No claim of a significant timing change or sub-50-ms overall service is justified.

Historical unique-case replay: **28/28 answerable results** (including existing class lookups) and **19/19 abstentions**, p95 **77.8 ms** over 47 calls. Candidate final fresh/replay checks verified **102 excerpts** against Git. No tool errors or invalid excerpts occurred in those 95 calls. This does not imply global correctness or an independent large holdout pass.

Focused tests: 40 tests across request claims, behavior relationships, strict response, literal code search and assertion evidence. See `all-tests.log`. Full package suite and CI were not run. `git diff --check` passed.

## Limits and next work

The request grammar and witness library remain limited to these two behavior families. Unrecognized English or unproven relationships can still abstain. This result repairs the diagnosed framing/claim coupling; it does not prove generalization across the whole monorepo. Extend supported claim families with independently checked witnesses and fresh evaluations, rather than letting arbitrary source vocabulary authorize claims.

The app connector has not been requalified with this edit; direct stdio success is distinct from the previously closed app transport. Existing server processes were not killed. A new client connection is needed to load changed source into any long-lived server.

Keep quality and latency gates separate. The next performance investigation is fallback work for intentional abstentions; do not bypass evidence checks merely to shorten it.

## Evidence

- `summary.json`: exact aggregate timing and quality counts.
- `fresh-questions.json`: frozen fresh questions and anchors.
- `fresh-before*.json`: preserved-module baseline runs.
- `fresh-final-*.json`: final candidate runs and complete outputs.
- `regression-complete.json`: all retained unique questions and outputs.
- `manifest.json`: source/question hashes and UTC finalization timestamp.
- `run.py`, `summarize.py`: local replay and aggregation commands.
- `behavior_relationships.before.py`: preserved original source.
