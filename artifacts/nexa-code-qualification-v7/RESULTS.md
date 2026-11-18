# Computed-property context correction

Decision: **do not promote**. This is a bounded development improvement to the existing local single-tool candidate. The complete Nov 24 qualification objective remains unmet.

## Confirmed cause and change

Exact-symbol candidate filtering excluded a computed property's referenced getter. A synthetic service regression returned `LotStats.excluded_fraction` but omitted `approved_fraction`, so its empty-total behavior was unavailable. `trace-before.json` confirms that the getter was absent from candidates, rather than removed by excerpt trimming. `trace-after.json` shows both candidate and selected getters after the fix.

The source route now permits one direct context hop from a built-in computed property to another declared getter in the same top-level class. It checks decorator identity, stable class membership and receiver binding, refuses wildcard imports and rebinding, and respects excluded getter operations. Injected context requires its parent to be selected. Existing byte limits, scope, Git verification and evidence-level checks remain active. No getter is executed; relationship metadata explicitly leaves runtime dispatch unverified. Shared proof modules are unchanged. No repository names, questions or expected answer paths participate in the implementation.

## Verification and regression evidence

The synthetic reproduction failed before the change and passed afterward. Negative cases cover shadowed decorators, wildcard imports, receiver rebinding, getter rebinding, plain methods, imported built-in aliases and the one-hop bound. The full suite ran 286 tests: 280 passed, with the same 6 historical failures and no newly failing cases. Original tests and frozen answers were not modified.

The single local MCP endpoint replayed all 150 development requests. 149 full raw AND normalized responses are identical to the previously reviewed candidate after removing only version metadata. All prior successes and failures are preserved for those responses. Exactly one changed: `v4-behavior-050` now returns `FilterStats.rejection_rate` plus `FilterStats.acceptance_rate`, including the `total_samples == 0` branch. Direct inspection of the pinned Git source confirms acceptance 0.0 and rejection 1.0 for that branch. The changed result received fresh root/implementation-agent source review, not an independent-agent review. No new agents were started.

| Gate | Before | After |
|---|---:|---:|
| Complete case gates |44/150|45/150|
| Relevant passages |89/218 (40.83%)|90/219 (41.10%)|
| Complete requested context |48/111|49/111|
| Relevant primary |59 pass;75 fail;16 N/A|Unchanged|
| Correct abstention |119/150|Unchanged|
| Explicit exclusion failures |3|3|
| Unsupported proof claims |0/150|0/150|

All 150 repository/revision identities and 219 excerpt integrity checks pass. No new full-case regression occurred. Development subsequent-call observations were median 222.125ms, p95 409.660ms and p99 548.424ms. Tests did not overlap the replay. Desktop conditions were uncontrolled; these timings do not establish a causal speedup or SLO qualification, and observed p95 remains above 250ms.

## Remaining limits

The dominant relevance and completeness gaps remain. This change addresses one demonstrated dependency-context mechanism; it does not qualify general semantic understanding. The acceptance/adversarial sets were not inspected or rerun for this change. Their prior consumption remains recorded, and subsequent semantic tuning cannot claim them as untouched holdouts. The live connection remains unchanged, installed-client migration is deferred, and the 500-real-query supervised trial is not established. Nothing was installed or promoted.

## Evidence

- `property-context-before.log`, `trace-before.json`, `trace-after.json`: actual failure and causal trace.
- `candidate-source/tests/test_property_context.py`: synthetic regression and negative cases.
- `full-suite.log`: final unit run, preserving historical failures.
- `freeze.json`: 94 pinned candidate/config/adapter artifacts.
- `development-output-comparison.json`, `development-equivalence-ledger.json`: exact 149-case equivalence and the sole delta.
- `manual-development.jsonl`: retained and fresh source judgments, with role disclosure.
- `development-reviewed-final/summary.json`: evaluator-produced gate counts.
- `progress-receipt.json`: no-go decision and unmet qualification boundary.
