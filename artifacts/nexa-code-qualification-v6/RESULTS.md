# Frozen evaluation outcome and performance parity

**Decision: DO NOT PROMOTE.** The independent evaluation is frozen and executed. All three agents are complete; no further agent work was launched. The chat connection remains unchanged at the user's request.

## Quality evidence

| Gate | Reviewed development result | Required |
|---|---:|---:|
| Complete case gates |44/150|All individual gates|
| Returned-passage precision |89/218 (40.83%)|95%|
| Complete requested context |48/111 (43.24%)|90% overall; 85% each category|
| Correct abstention |119/150 (79.33%)|95%|
| Question-specific exclusion violations |3|0|
| Unsupported proof claims |0/150|0|

All 300 primary questions and 100 adversarial questions were authored and source-reviewed before candidate retrieval. Development 150 has output-specific source judgments. Acceptance 150 and adversarial 100 have automatic checks only: respectively 31/15 status mismatches and 27/15 abstention mismatches. Their remaining semantic judgments are unresolved, not passes. The original 400-call run had zero endpoint errors; all 507 returned excerpts passed Git blob, line and text checks, and all 400 responses matched repository/revision identity. These integrity checks do not establish relevance.

Even assuming every acceptance passage were relevant, whole-primary precision is bounded above by 70.55%; complete context is bounded above by 72%. Further paid semantic grading cannot qualify the fixed candidate. The acceptance/adversarial sets have now been consumed; they must not be called untouched holdout data for subsequent semantic tuning.

## Performance-only local candidate

Candidate 0.5.5.dev4 changes request-local syntax-scope caching and exact JSON interval-size calculation. Copied class scopes reset their cache after body selection. Shared proof modules and relevance policy are unchanged. Version metadata identifies this candidate separately.

**400/400 full raw responses match 0.5.5.dev3 after removing only the explicit server_version field.** The readable text is compared exactly; every excerpt, context boundary, proof decision, abstention and remaining metadata field matches. This transfers the existing successes AND failures; it supplies no new semantic improvement. No questions, answers or evaluator judgments were edited.

Three new regression tests challenge interval sizing against direct serialization across mixed UTF-8/Latin-1, every subinterval, the prior context-selection algorithm, and cached syntax traversal against the prior walker. The final frozen-source suite ran 283 tests: 277 passed and the same six historical cases failed, with zero errors or newly failing cases. The exact failure comparison is recorded separately.

Sequential local MCP replay observations; tests did not overlap this replay. Existing local indexes were reused. These are desktop observations, not a controlled performance qualification. Each split's first call is reported separately, although only development starts a new process.

| Split | Calls | First ms | Subsequent median ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|
|development|150|390.941|261.914|510.235|712.672|
|acceptance|150|276.345|229.393|523.014|615.959|
|adversarial|100|79.502|148.849|322.772|496.409|

Development p95 remains above 250ms. Development median was higher than the prior 245.898ms observation, while p95 was lower than 544.724ms; the uncontrolled comparison does not establish an overall speedup. The three-query direct-API profile suggested local improvements but cannot qualify an MCP SLO.

## Inherited failures and runtime boundary

The 14-case inherited audit fixed 8 original tests without changing them; 6 expectations remain red and explicitly adjudicated as stale, invalid fixtures or unsupported behavior. They were neither removed nor counted as passing. The full original test file retains SHA256 2b47a9eae1d01385e64eab38432e91ebab2f188c4b815a77bc7a6295d74a9d5a. The ledger is in ../nexa-code-qualification-v4/legacy-resolution-review.json.

The actual chat connector still reports 0.4.1. A fresh configured installed process reports 0.5.4. Local 0.5.5.dev3/dev4 evaluations are isolated processes, not claims about the connected chat runtime. The separately preserved live 0.4.1 run executed 150 frozen development cases. No app connection was restarted or reconfigured.

Disposable offline upgrade/rollback 0.5.4 -> 0.5.5.dev3 -> 0.5.4 passed version, installed-module byte identity, single-tool and Git-verified positive-code checks. This is not live app upgrade qualification. The 500-real-query supervised trial is not established; benchmark calls do not count toward it.

## Evidence locations

- ../nexa-code-qualification-v5/FROZEN_TOOL_TEST_RESULTS.json: full fixed-candidate and live-connector run inventory.
- ../nexa-code-qualification-v5/qualification-decision-audit.json: no-go upper bounds and runtime boundary.
- ../nexa-code-qualification-v5/development-regressions.json: preserved semantic gains/losses versus previous candidates.
- frozen-parity/summary.json and records.jsonl: all 400 exact output comparisons and timing.
- frozen-parity/source-freeze.json: candidate file hashes checked before/after replay.
- test-regression-receipt.json: unit suite and exact historical-failure comparison.
- change-inventory.json: bounded change inventory.

The Nov 24 SMART goal remains active and unmet. No candidate was installed or promoted.
