# Nexa_Code pause checkpoint

The user requested a pause after finishing a usable checkpoint. The original Nov 24 production-qualification objective remains intact and unmet. Nothing is production-qualified or promoted.

## Current decision

Keep the isolated **v7 / 0.5.5.dev5** candidate as the last retained development baseline. Its fully adjudicated development results are 45/150 complete cases, 90/219 relevant passages, 49/111 complete contexts and 119/150 appropriate abstentions, with zero unsupported proof claims. These are failed quality gates, not release readiness. The one changed v7 case received root/implementation-agent source review; role separation is disclosed.

Do **not** select the **v8 / 0.5.5.dev6** broad caller-discovery experiment. Its local single `read_evidence` endpoint completed 150 development requests with 150 repository/revision identities and 220 excerpt integrity checks passing. 147 full raw AND normalized responses match v7 after removing only version metadata. Three responses changed:

| Case | Observation |
|---|---|
|v4-behavior-003|Now returns async_retry_call, including CancelledError rethrow and the separate RetryError wrapping branch; this addresses the demonstrated caller-discovery mechanism.|
|v4-abstention-031|Changes corrective sampler context to resumable_dataloader plus commit, but still fails to abstain from the false prefetch-inference premise.|
|v4-abstention-035|Adds OpenRouterClient._raise_for_status to a question explicitly about SlackBackend.send. That extra passage is unrelated to the named backend.|

These changed cases have not received a completed new manual-judgment ledger, so no new aggregate semantic score is assigned. Their raw source and comparisons are retained. No prior judgments were transferred to changed outputs via anchor overlap. The observed extra irrelevant passage is sufficient to reject this experiment as the next baseline without paying for further grading.

V8 subsequent-call desktop observations: median 313.232ms, p95 732.226ms and p99 1777.099ms. The corresponding v7 observations were 222.125/409.660/548.424ms. These sequential runs were not controlled performance qualification and do not prove a causal speed ratio; the latest tail observations are beyond the 250/750ms gates. Tests did not overlap the replay.

The final v8 suite ran 291 tests: 285 passed, with the same 6 preserved historical failures and no newly failing unit tests. The new mechanism tests cover caller discovery, aliases, exact-definition preservation, documentation-only mentions, shadowed bindings, unresolved closures, replaced imported attributes and late local imports. The first cancellation-worded synthetic query also hit the existing unknown-term guard; the preserved minimized regression removes that independent confound and fails specifically on constructor-versus-caller selection. No unknown-term check was weakened.

All 95 source/config/test freeze artifacts still match their recorded hashes. Shared proof modules are byte-identical to v7; source_search changes behavior, while service/mcp_server changes are version metadata. No repository code was executed by retrieval.

## Completed causal audit

`../nexa-code-qualification-v7/stage-audit/summary.json` records development-only instrumented requests with exact output parity. Among answerable primary failures, named exemplar reachability diagnostics found 9 absent from discovery, 7 rejected by candidate filters, 22 lost during selection, 6 selected but still semantically wrong/incomplete, and 8 strict/other early-route failures. These are metadata reachability diagnostics, not relevance scores; valid alternatives can differ from exemplars.

The confirmed discovery bug is treating a named output/error class as necessarily the definition/owner being requested. Broadly reopening lexical discovery fixes the synthetic caller mechanism but admits unrelated code and increases observed tail latency. Future work should preserve bounded discovery and bind requested relations before selection, rather than adopt the broad experiment.

## Runtime and evaluation boundaries

- All three author/reviewer/audit agents are complete. No agents were restarted.
- Live chat connection remains unchanged at the user's instruction; last observed 0.4.1. A fresh configured installed process last reported 0.5.4. Neither is the isolated v7/v8 candidate.
- The original 300 primary plus 100 adversarial cases and source-backed answers remain unchanged. Their first fixed-candidate run and independent authorship evidence are preserved under v4/v5.
- Acceptance/adversarial sets were already consumed against v5; no new acceptance/adversarial run was performed for v7/v8. Do not describe them as untouched future holdouts.
- The 14 inherited failures remain audited: 8 original tests fixed, 6 preserved/adjudicated. No safety assertions were removed to make the suite green.
- Disposable upgrade/rollback passed earlier; actual app migration and the 500-real-query supervised trial remain unestablished. Benchmark calls do not count as real supervised usage.

## Resume from here

1. Start from v7/candidate-source, not the rejected broad v8 experiment. Preserve all raw runs and frozen answers.
2. Use the stage audit to investigate bounded reference discovery, ranking losses and missing conjunctive requirements. The broad v8 response delta and binding tests are reusable evidence, not a selected implementation.
3. Keep strict proof publication and source-only verification flags unchanged. Re-run development and an appropriately independent fresh qualification before promotion; no new agents are authorized by this checkpoint.
4. Leave the live connection alone unless the user changes that instruction. Do not start the 500-real-query trial or claim app migration without actual runtime verification and a real usage protocol.

## Artifact map

- `checkpoint-receipt.json`: decision, freeze check and current boundaries.
- `development-output-comparison.json`, `development-equivalence-ledger.json`: all 150 comparisons and three deltas.
- `development-raw/`: raw responses, Git integrity checks, timings and sole-tool inventory.
- `full-suite-final.log`, `unit-receipt.json`: final unit evidence.
- `freeze.json`: immutable experiment artifact hashes.
- `reference-discovery-minimized-before.log`, `reference-discovery-minimized-after.log`: specific red/green mechanism reproduction.
- `../nexa-code-qualification-v7/RESULTS.md`: retained candidate results and disclosure of source review.
- `../nexa-code-qualification-v4/SMART-goal.json`: full unchanged gates and milestone status.
