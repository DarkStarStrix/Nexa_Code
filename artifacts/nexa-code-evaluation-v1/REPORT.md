# Nexa_Code 0.4.0 source-search qualification

## Result and purpose

The single MCP tool remains `read_evidence`; only `question` is required. Ordinary
questions now use general source discovery rather than a checkpoint-specific
question/AST template. Requests for tests/assertions/proof retain the conservative
relationship publisher and cannot promote source relevance into behavioral proof.

Augment's documented purpose is natural-language code discovery with relationship
awareness and curated context. Its local service also indexes working-directory
changes in real time. Nexa_Code addresses the discovery purpose with a local,
deterministic lexical/structural engine, but does not claim Augment semantic-model
or working-directory parity. Reference checked on 2026-11-17:
https://docs.augmentcode.com/context-services/mcp/overview

## Frozen evaluation

The evaluation has 20 development cases and 10 held-out-result cases at commit
`c5f2c31f70b754d02bdd2b0e257477e90018c90e`. Gold symbols and spans were extracted
from that Git source before retrieval changes. `freeze.json` hashes the questions,
source manifest, and protocol. `implementation-freeze.json` hashes the candidate
and runner before the holdout was executed. No candidate changes followed holdout
inspection. All intermediate development runs and raw per-case results remain.

| Frozen metric | Baseline 0.3.1 | Candidate 0.4.0 |
|---|---:|---:|
| Development gold-rule passes | 11/20 | 19/20 |
| Holdout gold-rule passes | 3/10 | 8/10 |
| Combined raw passes | 14/30 | 27/30 |
| Forbidden-operation hits | 1 | 0 |
| Invalid citations / scope escapes | 0 | 0 |
| Query exceptions | 0 | 0 |

These are bounded search-utility measurements, not probabilities of correctness
on arbitrary questions. The author, implementer and evaluator are the same agent;
this is not independent blind qualification. Gold-span recall does not establish
that every returned excerpt answers every clause. Forbidden-operation checks cover
the explicitly frozen alternatives, not all possible semantic errors.

Observed medians were 454.608 ms on candidate development and 534.908 ms on candidate
holdout. These runs overlapped local test execution; timings are indicative rather
than a controlled performance comparison or a latency SLO qualification.

## Preserved failures and label findings

- **H01** — “Find the code that resumes model weights from a saved checkpoint.”
  Returned `TrainingPipeline._resolve_resume_checkpoint`, missing the gold model-state
  restoration. Parsing an operation versus an adjectival reference to a saved
  input remains a weakness. This is a near-match/recall failure, not a passed case.
- **H08** — “Find recovery of random number generator state.” Returned
  `insufficient_evidence`; RNG abbreviation/entity coverage is incomplete.
- **D17** — The frozen gold expects abstention under `nexa_evals`, but that scope
  actually contains `nexa_evals/llm/analyze.py:evaluate_checkpoint`, which loads a
  checkpoint and model state. The candidate's relevant source result is a raw
  scoring failure caused by an incorrect abstention label. The label and raw
  failure have not been changed. See `gold-audit.json`.
- **D03** — Early development exposed an incomplete positive-gold inventory: an
  additional real atomic writer exists outside the initial alternatives. That
  original result is preserved. The final candidate matches an original gold span.

## Audit of the 14 inherited failures

Every failure was replayed separately. See `failure-audit/README.md` and its 14 JSON
receipts for input, output, failure traceback, classification and follow-up.
The audit identifies unsupported proof/dataflow coverage, invalid or insufficient
fixtures, a stale automatic-test-pair expectation, an unexercised corruption
injection, cross-language relationship limitations and a scoped literal retrieval
failure before byte-budget handling. The original 14 tests are byte-identical,
remain enabled and still fail; none was weakened to make the suite green.

The old corruption test does not establish that corrupted published source was
accepted: the unsupported route never reaches its injected intermediate read. A
new general-source test injects corruption into a supported Git blob read and
verifies explicit rejection. Legacy forwarding fault coverage remains unresolved.

## Tests and contract migration

- Full suite: **164 tests, 150 passes, 9 failures, 5 errors**. Failure identities
  exactly match the inherited 14.
- Eleven new general source-search tests pass: inverse operations, paraphrases
  across independent domains, renamed payloads/methods, CamelCase, non-symbol keys,
  one-hop same-class field context, scopes, pinned commits, uncommitted exclusion,
  sensitive-file exclusions, byte limits, corruption and proof separation.
- The eight former restoration-template tests now test source-search semantics.
  A code-search tool must be able to show changed or buggy code without declaring
  that behavior correct. Exact-API and integrity protections remain; proof claims
  still abstain without proof. Details: `contract-migration.json`.
- The cross-domain inverse-operation regression fails against 0.3.1 and passes
  against the candidate. Red and green output are retained.
- Ruff formatting and lint checks pass for changed retrieval and test modules.

## Implementation boundaries

`source_search.py` performs lexical discovery and normalized symbol lookup, checks
AST operation evidence, filters save/load inversions, and can add one same-class
field write/read context hop. It contains no repository-specific paths, checkpoint
payload keys or known-question allowlists. `restoration.py` has been removed.
`service.py` is the only public routing change; the strict legacy relevance and
relationship-publishing modules are unchanged. Runtime/version/route metadata and
explicit source-only status prevent a source hit from claiming scientific proof.

Unresolved: working-directory indexing, general cross-language retrieval,
whole-program/dynamic dispatch, broad proof coverage, the 14 legacy failures,
held-out paraphrase and acronym misses, a corrected independently reviewed gold
set, and controlled latency/scale qualification. Use remains supervised source
search; this run does not qualify unattended high-risk engineering decisions.

## Reproduction

Use the installed standalone virtualenv and this directory's runner:

```sh
/Users/allanmurimiwandia/nexa-code/.venv/bin/python run_eval.py --label NEW_UNIQUE_LABEL --split development
/Users/allanmurimiwandia/nexa-code/.venv/bin/python run_eval.py --label NEW_UNIQUE_LABEL --split holdout
/Users/allanmurimiwandia/nexa-code/.venv/bin/python -m unittest discover -s /Users/allanmurimiwandia/nexa-code/tests -q
```

The runner rejects changed frozen inputs and refuses to overwrite an existing run.
Compare `server_version` and `retrieval_route` on an MCP response to detect a stale
running process after installation. Fresh stdio MCP verification and existing-chat
verification are reported separately in `deployment-receipt.json` when available.

## Deployment observation

Installed standalone version 0.4.0 passed fresh-process MCP initialization, one-tool
discovery (only `question` required), restore search, atomic save search, exact
definition lookup, and proof abstention. No Lab Memory dependency or restoration
template module is installed. The installed general-source tests and standalone
MCP contract tests pass.

This existing chat was called after installation and still returned the previous
`unlinked_candidates` result without a server version. It has not reloaded its
long-running MCP process. Existing-chat behavior is not counted as an app-connected
0.4.0 pass. Reopen Codex before using the upgrade in this chat; check for
`server_version: 0.4.0` and `retrieval_route: source_search_v1`.
