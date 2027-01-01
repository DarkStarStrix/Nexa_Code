# Nexa_Code benchmark suite

Use the cheapest check that can disprove the change. The suite runs locally and
serially. It never starts agents, rebuilds an index, deploys a version or sends
source to a provider. Run commands from this checkout using the prepared
[development launcher](../experimental/README.md).

```sh
experimental/run -m benchmarks plan
experimental/run -m benchmarks smoke
experimental/run -m benchmarks replay
```

| When | Check | Decision |
| --- | --- | --- |
| Before timing anything | `plan` (also the default) | Validate the pinned profile, see how many sessions are reusable and which step comes next. |
| Source or navigation changed | `smoke` | Nine exposed questions, both budgets. Stop on lost lines or lower precision. Small-sample timing is descriptive. |
| Preparing a candidate | `replay` | Run smoke first and reuse its 18 sessions within the 600. With a matching frozen archive, score that archive offline instead. |
| An independent study is running | `status STUDY` | Count saved attempts, reviews and budget violations. These are progress counts only. |
| A sealed independent study is ready | `review RECEIPT --dev N` | Cross-check submissions and blind grades. Inspect regressions, unsupported claims and cost. |
| Only the scorer changed | `rescore ARCHIVE` or `review RECEIPT --dev N` | Reuse existing responses. These commands cannot establish new timing or generalization. |

Exit 0 means the requested stage succeeded, 1 means a measured gate failed,
and 2 means an invalid input or execution error. Progress and plan commands
never certify a result. Add `--json` **before** the command for machine-readable
counts, changed cases and missing pins. Keep those outputs private.

## What to do with a failure

1. Check the per-question lost lines before looking at aggregate gains. A
   recovered line elsewhere cannot offset a missing guard on this question.
2. Check failed decisions with missing pins against those with every pin.
   Missing pins can indicate navigation trouble. A failure with all pins calls
   for review of the citation, inference, question or key. Neither group
   establishes a cause on its own.
3. Inspect every confidently wrong answer. A clean replay says nothing about
   unsupported claims. Compare exact hits, support overlap and the independent
   direct-citation grade separately.
4. Compare cost only alongside quality. Supported decisions per minute uses
   the sum of **all** attempt times, failures included. Response bytes per
   supported decision uses all returned bytes. A median verified time measures
   only successes. Model-reported tokens include cached input and are separate
   from response bytes and billing. Submission time excludes blind grading.
5. Treat every viewed question as development data. When all local checks pass,
   freeze the candidate, pinned inputs, policy and grading rules before new
   authors write questions. A new independent run needs its own authorization.
   Do not retry a submitted answer to improve its grade.

## Private profile and reuse

The default file is
`~/.local/share/nexa-code/benchmarks/active/suite/profile.json`. Keep it
outside the checkout. Supply a different file with `--profile FILE`. Use
absolute paths and an existing local candidate with its pinned runtime.

| Profile field | Value |
| --- | --- |
| `candidate`, `version` | Checkout with the directed seed API, expected MCP initialization version |
| `git` | Local Git executable |
| `reference` | Sealed dev15 connected and dev16 planned paired archive with five cohorts |
| `choices` | Sealed dev17 decision ledgers for these same questions |
| `repos` | Entries named `nexa`, `code` and `inference`. Each has `root`, `sha`, `index`, `config`, `catalog` and optionally `ranking`. |
| `archive` | Optional frozen dev18 seed receipt. Remove this field for a new build. A mismatch stops the command. |

For a new candidate, copy the private profile, change the checkout and version,
and remove `archive`. Leave the comparison commits, questions, ledgers and
budgets fixed. The live measurement requires prepared catalogs, a cleanly
identifiable server version and the same empty scope. To intentionally retime
a build use a new label, for example `--series repeat-1 replay`. This is
still a warm benchmark, with one warmup per budget for each server. The label
only separates measurement series.

Session reuse depends on candidate and runtime source, execution and scoring
code, profile, Git binary, index content and WAL, prepared catalogs, configs,
questions, keys, references, decisions and Python environment. Keep one writer
per series. The suite checkpoints each repository after rechecking inputs.
On interruption, rerun the same command. A completed cell contains a
checksummed compressed response, its identity and its recorded selection.
A corrupt cell stops reuse. Old measurements remain separate. No index is
copied into results. Storage is private under the active benchmark folder.
The archive reader checks hashes and pinned Git text. It retains original
timings. For these frozen versions the scorer reconstructs each redacted
session ID with 21 ASCII characters and checks compact JSON byte totals.
It also compares the independent action log to every submitted attempt.
For dev18 each follow-up must be logged after the preceding response and
by the start of the next timed request. The final stop reason is recorded
from the submitted answer.
Revisit the reconstruction if the handle format changes.

## Protocol

**Replay.** Each project contributes a guard, a chain and a test example to
smoke. Selection is deterministic on exposed cohorts and favors follow-ups.
The full comparison has 300 questions per budget. Send only the question,
repository, revision, byte limit and code-only options to discovery. Record a
prior decision before following an offered address. A missing address fails
the comparison. This measures the ability to reproduce a fixed investigation,
not an agent's ability to choose a new one.

Charge compact structured JSON including session IDs and unused suggestions
against 8,192 or 16,384 bytes. Count exact path, line and text in inspected
source. Score each excerpt once if it overlaps nonblank supporting source,
including repeated reads in the denominator. Ignore previews and suggestions.
Use nearest-rank p95 separately for calls and summed tool time per question.

| Historical gate | 8 KiB | 16 KiB |
| --- | ---: | ---: |
| Retain every previously hit line from either baseline per question | All | All |
| Complete questions | ≥200/300 | ≥239/300 |
| Exact lines | ≥932/1,211 | ≥1,041/1,211 |
| Excerpt precision | ≥442/1,852 | ≥492/2,195 |
| Extra excerpts on previously complete dev15 cases in the four older cohorts | ≤5 | ≤15 |
| Warm p95 per call / per question | ≤100 / 200 ms | ≤100 / 200 ms |

Precision must also hold within every cohort. Ratios use integer cross-products.

**Independent decisions.** A sealed receipt contains `SHA256SUMS`, candidate
hashes, repository pins and `qual/` with questions, keys, matching before/after
identities, deterministic replay log, raw attempts and blind grades. Require
20 questions per repo (8 guards, 6 chains, 6 implementation-to-test), three
arms and two budgets. Check all 360 attempt cells, 60 six-way reviews and
420 distinct threads. The reviewer cross-checks raw grade flags against the
recorded citation validity, then recomputes exact hits, supporting excerpts and the contribution of follow-ups from the delivered source. Semantic judgments and the
original Git/citation verifier remain part of the trusted input. A checksum
provides consistency, not independent authentication.

At **each** budget require ≥45 supported decisions, ≥24/36 multi-hop, ≥85%
direct final citations, zero confidently wrong claims, no lost dev15 exact
hits, no decline in supported decisions or excerpt precision against dev15,
and the same warm p95 limits. Count abstentions as incomplete. Check worktree
and scope isolation, regression tests, and changed answers separately before
any promotion. A passing suite never activates a build.

Run offline tests with `experimental/run -m unittest discover -s benchmarks -t .`.
For dev18, also run the following from the suite checkout with the frozen
candidate launcher. This separate integration test builds two tiny temporary
indexes in a disposable Git fixture. It checks both budgets, a linked branch
switch to detached HEAD, a dirty main checkout, an explicit pin, and refusal
to change a live session's scope, workspace, commit or remaining budget.

```sh
../Nexa_Code_dev18/experimental/run benchmarks/audit/check_directed.py
```

## HALO trace analysis

After blind grading, run [HALO](https://github.com/context-labs/halo) locally
to measure what each additional read contributed. The adapter uses the
official trace index and query engine. No model client, telemetry setup or
generated code is run. Keep the environment and generated data out of Git.

```sh
active="$HOME/.local/share/nexa-code/benchmarks/active"
envdir="$active/suite/halo-0.3.5"
# One-time setup with the development launcher's Python
uv venv --no-project --python "$(command -v python3)" "$envdir"
uv pip install --python "$envdir/bin/python" --no-build --no-deps halo-engine==0.3.5
uv pip install --python "$envdir/bin/python" --no-build pydantic==2.13.3
# Run from the suite checkout, replacing the receipt path as needed
PATH="$envdir/bin:$PATH" experimental/run -m benchmarks.halo \
  "$active/dev18-independent-e4d3f5b" --dev 18
```

Use a separate environment for this trace-only install. The full HALO CLI
needs additional dependencies and model access. Keep the normal retrieval
launcher on its original Python environment.

The printed path leads to a private summary under the receipt manifest hash.
Each arm and budget has a separate JSONL trace file. Open only one study per
analysis. Each decision has a root span with its blind outcome and a child for
each round of evidence. Legacy discovery and inspection form one initial
round. Span times are offsets from the start of each attempt, on a synthetic
epoch. They cannot tell you which agents ran concurrently. The adapter omits
source, paths, questions, keys, answers, explanations, session IDs and thread
IDs. It validates coverage against the original scorer before saving results.

Read the counters together. `added` counts rounds that found a new pinned
line. `accepted` counts rounds that supplied at least one direct, valid final
citation. `after_coverage` counts reads after the last required line was
already visible. `cited_after_coverage` is the subset used in accepted
citations. None of these proves that removing a read would preserve the
answer. Ambiguous legacy citations receive no round-specific credit.
Semantic errors use the root outcome, separate from tool execution errors.

The [next decision policy](halo/decision.md) is a candidate for a new
matched study. Never send the trace metrics or reference keys to the agent
answering a question. Keep this policy identical across the three arms and
report any changes in the evaluation population.

### Minimize calls by decision

| Missing information | First route | When to expand |
| --- | --- | --- |
| One implementation | Discover, inspect | Expand the source if the first line is inside a branch or the effect is clipped. |
| Known call binding | Inspect, then connect at the observed call | Follow for leads when static resolution is incomplete. Verify them in source. |
| One contract or receipt | Recall or evidence with limit one | Read the next result for missing qualifications. A missing receipt leaves the outcome unknown. |
| Same-topic code and context | Discover with requested context, inspect, then connect if needed | Use a separate question if a different topic is needed for the contract or receipt. |

Keep the full candidate pool when the implementation is ambiguous. Compare
bytes, round trips and time separately. Require the enclosing guard, effect,
binding and context limitations to survive any proposed reduction. A faster
response that lost a prerequisite fails the comparison.

## Managed candidate

Use a private profile with a separate candidate checkout, version `0.6.2.dev1`, prepared
catalogs built against the exact source databases and no archived response override.
Keep the stable checkout and its pinned runtime separate. Commands below run serially.

```sh
experimental/run -m benchmarks --profile "$profile" plan
experimental/run -m benchmarks.managed_smoke --profile "$profile" --stable "$stable"
experimental/run -m benchmarks --profile "$profile" replay
```

The runner checks the initialized version, exact tool inventory and catalog before scoring.
The candidate benchmark entry point disables writes to the frozen indexes.
The smoke comparison measures nine exposed first turns against stable at two budgets,
alternating arm order between repositories. A successful diagnostic means the measurement
completed. Check its per-case losses separately.

The 600-session replay uses `investigate` for managed profiles and `discover` with
`read=seed` for earlier versions. Each arm can open selected suggestions with `inspect`.
Selections come from a previously recorded agent decision and must have been offered
on the current turn. Keys are only used in the scorer. A missing address is a failed
comparison. The reference arms in this replay are historical connected and planned reads.
These are retrieval checks. They cannot establish correctness of a new agent decision.

### Compare response boundaries

For a direct comparison, run the full default series once per checkout using identical
profiles except for the checkout and version. Keep each report and all of its cells.
Then run the following check from the candidate checkout.

```sh
experimental/run -m benchmarks.audit.compare_managed "$stable_profile" "$profile"
```

This command revalidates the fingerprints and inspected ranges. It compares the set of
`(path, line number, line text)` values per question and budget. It exits with a failure
if any previously opened line is absent. Contiguous or overlapping excerpts may be
displayed as one source window. A higher share of excerpts containing relevant lines
can therefore coexist with identical useful and irrelevant source. Only a separate
blind study can measure direct citation precision.

### Independent study

After the local gates pass, freeze builds, policy, commit IDs and protocol. Use 60 new
unseen tasks, 20 per repository and 36 multi-hop. Match model, limits and conditions
for Git, stable and managed. Use 16 KiB for each attempt. Keep 8 KiB stress results
separate. Count timeouts and abstentions as incomplete. Log dispatch, first useful
source, sufficient evidence and submission separately. Include retries, fallbacks,
failures and transport in attempt cost. Record cold repair and internal reads separately
from warm tool latency. Grade decisions and individual citations blind.

Run `experimental/run -m benchmarks.qualification "$report"` on a private JSON file.
The [schema and checks](qualification.py) require 180 matched attempts and seven control
results. The scorer checks thresholds only. It cannot authenticate authorship, labels,
evidence, timings or blindness. Review those receipts and every lost decision separately.
A 60-question study cannot establish a 99.9% reliability rate.

| Release condition | Minimum |
| --- | --- |
| Supported decisions | 54/60, including 31/36 multi-hop |
| Direct citations | 85% overall and 80% in each repo |
| Stable comparison | Preserve overall supported decisions and direct precision |
| Warm tool latency | p95 ≤110 ms and p99 ≤250 ms |
| Median calls to sufficient evidence | ≤4 |
| Savings per supported decision against Git | ≥25% returned bytes and ≥15% elapsed time at equal or better quality |
| Confident errors, false premises accepted and integrity failures | Zero |
