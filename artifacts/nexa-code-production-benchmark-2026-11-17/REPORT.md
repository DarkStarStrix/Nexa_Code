# Serving-runtime benchmark and assessment

The serving MCP 0.5.4 has repeatable fixed-workload timing and deterministic answers. Its semantic retrieval quality remains the larger production gap. The goal was left paused; this work made no server changes, no new questions or evaluation set, no frozen-answer edits and no agent launches.

## Fixed protocol

Use the existing frozen 300 primary plus 100 adversarial requests. Pin repository `nexa`, SHA `c5f2c31f70b754d02bdd2b0e257477e90018c90e`, 8192-byte structured-evidence budget, one endpoint (`read_evidence`), one sequential process and identical seeded request order (seed 173). Run three full passes. Initialize/tools-list time is separate. The first pass starts a fresh server with a copy of the existing production index; it is not a cold-index measurement. Passes 2/3 reuse that process/index. Every raw output must match its first-pass output. Per-question repeatability and query category are reported separately from pooled latency.

The exact installed executable and 45 source module hashes are recorded. The benchmark copies the actual production configuration and SQLite index, preserving registry/exclusion policy while isolating benchmark writes. The connected example exactly matches the separate installed-process payload. Hardware/OS, load observations and protocol are recorded; other desktop applications were not isolated. These are repeatable desktop measurements, not controlled-hardware SLO certification. No test suite or agents ran alongside the timed replay.

| Same 400 requests | Median ms | p95 ms | p99 ms |
|---|---:|---:|---:|
|First pass|147.190|324.060|414.046|
|Repeat 1|152.015|357.267|525.859|
|Repeat 2|149.589|353.493|454.487|
|Two repeat passes combined (800)|150.457|353.879|525.859|

Primary 300 only across the two repeats: median 145.512ms, p95 358.094ms, p99 539.057ms. Adversarial 100 are separate: 151.023/290.807/417.128ms. Initial protocol setup took 37.604ms. Timings use nearest-rank percentiles around tools/call only. Do not mix app-connector wall times, process setup, cold index preparation, larger byte budgets or experimental 0.5.5 candidates into these rows.

There were 1200/1200 successful calls, one exposed tool, zero answer changes across the 800 repeated calls, 400/400 repository/revision identities verified and 708 first-pass returned excerpts passing pinned Git blob/line/text checks. Repeated payload equality preserves those exact excerpts. The installed modules and actual app configuration stayed unchanged.

Across the two repeat samples for each question, median slower/faster ratio was 1.052 and the 95th percentile ratio 1.478. The repeat request range was 17.477–654.042ms. Much of the overall spread is different questions doing different work; remaining per-query jitter is still measurable. Two repeated samples per question are diagnostic, not a tail-confidence interval.

The declared p95 target 250ms fails on this observed workload; observed p99 is below 750ms. Passing p99 alone is insufficient.

## Quality: reuse existing reviews without new grading

All 150 current development raw responses exactly match the previously source-reviewed baseline, including every text block, metadata field and ordering. `reviewed-quality-reuse.json` pins each prior raw output, current output and original judgment hash. The current serving runtime therefore has these existing benchmark results:

| Gate | Result |
|---|---:|
|Complete case gates|27/150 (18.0%)|
|Relevant returned passages|92/311 (29.58%)|
|Relevant primary|45 pass;89 fail;16 N/A|
|Complete requested context|36/111 (32.43%)|
|Appropriate abstention|106/150 (70.67%)|
|Unsupported proof claims|0/150 reviewed|

Of the 27 fully passing cases, 16 are correct abstentions and 11 are complete positive answers among 111 answer-required development cases. Low latency must not conceal unanswered requests. Calls returning source_evidence had a repeat median 169.614ms versus 79.126ms for insufficient_evidence; an abstention is only useful when the request actually requires it. The fastest request (~17.8ms typical) was an insufficient-evidence response to an answerable test-discovery question.

The remaining 150 acceptance and 100 adversarial outputs have automated status/abstention and integrity checks only; this report does not invent a whole 400 semantic score. Those automatic class checks are diagnostics and do not override existing source judgments or classify all legitimate source response variants. No new source-grading agents were used.

The recent isolated 0.5.5.dev5 result 45/150 is a different candidate. It must not be advertised as the quality of the currently serving 0.5.4 runtime.

## Fresh connected example: alert dispatch

Existing production case `v4-behavior-043`: “If one alert backend raises, does AlertManager stop dispatching to subsequent backends?”

The connected endpoint returned `AlertManager.register_backend` first, followed by `AlertManager.alert`, from `nexa_compute/monitoring/alerts.py` in the pinned snapshot. The second passage answers the question: its try/except is inside the backend loop, so ordinary Exception failures are logged and dispatch proceeds to later backends.

```python
for backend in self._backends:
    try:
        backend.send(alert_obj)
    except Exception as exc:
        LOGGER.error(
            "alert_backend_failed",
            extra={"backend": type(backend).__name__, "error": str(exc)},
        )
```

The first result only appends a backend; it does not answer failure/continuation behavior. It is extra irrelevant evidence. The returned match terms were alert/backend/manager and requested_operations was empty: naming the correct owner was enough to outrank the actual requested behavior. This is a selection/interpretation defect, not missing file content.

| Connected tool, same question/budget/revision | Calls | Median ms | Range ms |
|---|---:|---:|---:|
|Global|5|83|80–110|
|Explicit scope nexa_compute/monitoring|5|50|48–67|

Both conditions returned the same snippets in the same order on every call. Narrowing scope improved observed latency but did not fix the wrong primary. The first observed connected call was 335ms and is kept separately from the repeats. The separate stdio benchmark's three samples for this same global request were 81.25/82.07/85.41ms. This example gives no evidence of a large steady connector tax; one initial call does not isolate startup or transport causes.

## Actual production gaps

1. **Behavior-aware relevance and ranking.** Owner/token overlap is weaker than answering the requested action, condition and outcome. Global scope adds more plausible distractors, while the alert example shows even same-class selection can be wrong. Local success after a person identifies the right function does not establish global discovery.
2. **Justified context and abstention.** The endpoint needs to connect every requested clause and necessary dependency while refusing unrelated siblings or false premises. Current complete-context and abstention results remain low. Citation identity and strict proof publication are stronger than semantic coverage; all three must be preserved.
3. **Bounded query-time work.** The slowest typical existing request (~638ms) concerns weighted aggregation. Its profile parsed 38 files and called the interval-size/JSON path about 23860 times. Window construction alone consumed about 269ms under profiling; AST parsing about 129ms. The profile also showed repeated syntax walks. These profiled durations include instrumentation overhead and are not benchmark latencies, but identify actual work. Current request-local reuse does not make every repeated natural-language search a cheap lookup.
4. **Declared crawler coverage.** The ordinary source route restricts executable candidates to Python and committed Git content. There were 72 tracked working-tree changes when inspected; those edits are outside this snapshot. This is a workflow coverage boundary, separate from the failures on the frozen committed corpus. Native-language/delegated implementation and dirty working-tree support cannot be assumed from the one-endpoint interface.
5. **Comparable operational evidence.** Runtime version/source identity, corpus revision, budget, cache state, query mix, concurrency and client boundary must accompany every number. The saved protocol now gives one repeatable reference; earlier mixed measurements did not establish a stable speed trend.

Assessment: retain the single local interface and integrity/proof safeguards. The evidence supports a useful, deterministic source-retrieval preview. General repository search still requires substantial improvements in semantic selection, context completeness and bounded work before production trust. No implementation changes or promotion were made as part of this benchmark.

## Reproduce and inspect

Run from the Nexa_Local workspace, using a new sibling output directory:

```sh
python3 artifacts/nexa-code-production-benchmark-2026-11-17/replay.py --out artifacts/nexa-code-production-benchmark-replay-01
```

The launcher refuses overwrites and executes the same frozen requests/order/budget against installed 0.5.4. Its copied connected-example reference is a saved payload-equivalence check, not a new app observation. If the installed version changes, the pinned version check fails rather than mixing versions silently.

- `protocol.json`, `request-order.json`, `installed-source-freeze.json`: fixed conditions and identity.
- `summary.json`, `measurements.jsonl`, `per-case-repeatability.json`: all 1200 measurements, hashes and spread.
- `reviewed-quality-reuse.json`: exact 150-case review transfer, retaining successes and failures.
- `quality-conditioned-latency.json`: primary/adversarial, status and quality-conditioned timing.
- `connected-example-global.json`, `connected-example-repeats.json`, `connected-summary.json`: actual chat-connected observations.
- `profile-summary.json`, `.pstats` files: separate installed-runtime diagnosis with output equality.
- `assessment-metadata.json`: unchanged goal/code/config and coverage boundary.
