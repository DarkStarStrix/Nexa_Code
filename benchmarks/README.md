# Nexa_Code benchmark suite

Run `./benchmark` at the checkout root for the [public comparison](public/README.md)
with Git grep and grep. It builds a temporary index of twelve published files
and removes the fixture on exit. No private inputs are needed.

Use the cheapest check that can disprove the change. The development commands below run
locally and serially. They never start agents, rebuild an index, deploy a
version or send source to a provider. Run them from a source checkout using
the prepared [development launcher](../experimental/README.md).

## Start without private data

Run `experimental/run -m unittest discover -s benchmarks -t .` to test the suite
on fixtures. Run `experimental/run -m unittest discover -s experimental/tests`
to exercise the server. The source repository retains both suites. The packaged
server excludes private inputs and development trials.

The following plan, smoke and replay commands require a private profile and
the original local inputs. Stop on a missing pin. Keep the published
[0.6.3 checks](../docs/0.6.3.md#worktree-verification) separate from a fresh
qualification on unseen questions.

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

## Finish a benchmark without losing evidence

Keep the suite, frozen profiles, pinned indexes, case inputs, compressed
responses, selection logs, grades, result seals and reports. Use a dedicated
temporary directory for each worker's private app-server SQLite state and
diagnostic logs. Keep those paths separate from the results and the user's
normal Codex home. After the worker exits, verify the trial seal and confirm
that nothing still holds the scratch files open before removing them. Retain
failed runs for diagnosis when the recorded evidence is incomplete.

Run `plan` before the next replay. A matching sealed result may save a rerun.
Choose a new timing series for a new measurement. Never delete or rewrite an
old series to make a run look fresh.

## Fast feedback for engineering decisions

Run the cheapest check that exercises the change. Keep fresh questions, keys,
answers and transcripts outside searchable checkouts. Keep an independent copy of
the SHA-256 of each completed trial's `decision-seal.json`.

| What changed | What to run | What it can tell us |
|---|---|---|
| Scoring or cost accounting | Recheck all archived events and reviews | Whether the same submissions now score differently and where the time went |
| Display or citation addresses | Decode all managed transcripts from sealed responses | Every line retained, address binding, visible bytes and display changes |
| Candidate discovery, index or traversal | Run local MCP smoke and replay at both budgets | Which evidence appeared or disappeared at the same Git revision |
| Answer prompt, tools or interpretation | Exercise the 12 exposed tasks, then the full development set as needed | Whether the change warrants independent testing |
| Release candidate | Freeze two new panels separately, each with 60 questions, 180 isolated answers and 60 blind reviews | Generalization, quality and cost under the preregistered conditions |

### Fresh commits and historical replay

Keep using `inputs.load` for the historical profile. Never rewrite the archived
`repos.json` or use a new checkout to score a historical citation. For new work,
use [panel_profile](audit/panel_pins.py) on each validated control and candidate
profile with the same independently sealed file and SHA-256. Each changed repo
maps to `previous` (the historical SHA), `sha` (the new full commit), and absolute
paths to its own prepared `index` and `catalog`. Include a separate `ranking` file
when the original profile has one. Freeze and verify both sets of fingerprints.
Start both servers and check the exact revision before collecting any answers.

Before screening for overlap, use `projection` and `remap` on each prior set of
coordinates. In an edited file, every identical stripped line is a possible
repeat. Keep the previous questions in the comparison even if their lines
disappeared. Inspect file additions for copies and check renamed files separately.
An independent reviewer must verify the new decision, its causal links and
its evidence. A changed line number is insufficient.

### Offline commands

```sh
experimental/run -m benchmarks.audit.trial_costs "$profile" "$trial/plan.json" "$trial/events.json" "$trial/unblinded.json"
experimental/run -m benchmarks.audit.schedule_replay "$profile" "$trial" --seal "$sha256"
experimental/run -m benchmarks.audit.view_replay "$trial" --seal "$sha256"
experimental/run -m benchmarks.audit.dev_panel "$profile" "$trial" --seal "$sha256"
```

The first command returns the original numeric gate status. It partitions elapsed
answer time into the wait for the first request, local requests, the gaps between
requests, the wait after the last request and attempts with no requests. Model
work, transport and scheduling share the gaps. The schedule simulator replays
the same clocks and recorded grade durations, including invalid attempts, using
one local tool queue and one to four remote workers. It assumes fixed service time.
Only a live run can measure contention, rate limits and grading overhead.

The display replay accepts both legacy responses and labeled views. In Python,
`replay(trial, seal, compare_display=True, same_invocation=True)` also checks
the exact displayed strings per slot. Set the second flag only after separately
verifying the prompt, tools, policy and invocation contract. Treat any error,
missing response, unhandled operation or changed page as unresolved. Exact equality
says nothing about a new search, a new agent decision or the truth of a claim.

The development selector chooses four questions per repo by prior managed
outcomes. It covers misses with unopened lines, misses with every line opened,
and successes with and without a Git attempt. It then balances successes and
multi-hop cases, breaking ties by question hash. Missing categories stay visible.
The selector ignores speed. Use `--out "$new_private_file"` only for a new file
under active storage outside the trial. It contains just question, repo and SHA.
Never substitute this exposed sample for a held-out panel.

### Parallel timing

[run_phase](audit/parallel.py) takes opaque job IDs and a per-worker context
manager. Keep one fresh model thread per job, separate working directories and
logs per worker, and a single queue for local tool access. A worker owns its
deadlines, budget, session, failure receipt and transcript. Cache immutable Git
blobs by repository, full SHA and path. Keep model-visible results, status,
byte accounting and continuation handles private to each attempt. Never reuse
answers, grades or model history on fresh questions.

For a **development retest**, [answer_wave](audit/blind_batch.py) runs up to
four isolated answer threads through one client. Each job supplies its own
tool definitions and callback. Only model waits overlap. A callback runs to
completion before the next source read. Bind every call to the job's thread
and turn, reject duplicate requests, and require a matching completion before
accepting a response. A transport failure cannot turn into a successful trial.
Keep the failed packet and the cost of any explicitly allowed retry.

On the exposed 60-question retest, a single client took 211 seconds to produce
60 live attempts and 290 seconds through 60 initial blind reviews. This timed
diagnostic used fresh tool-free review threads in the same process after sealing
the answers. One malformed review required a separate validation and retry
step of 7.34 seconds. Stricter checks for duplicate IDs and missing completions
were added after this run. The two comparison answers per question were
archived. These clocks cannot establish full three-arm throughput or isolated
request latency. Keep the independent comparison protocol below.

1. Freeze the shuffled assignment, build, model, limits, prompts and source pins.
   Send only the question and authorized tools to an answer worker.
2. Wait for all answers. Verify the Git lines and citations, preserve failures,
   seal the transcripts and remove tool access. Generate randomized blind triples.
3. Use a separate review process. [review_wave](audit/blind_batch.py) runs up to
   four fresh tool-free threads in a single initialized client. Each receives one
   question, its evidence key and three anonymous submissions. The caller owns
   authentication, deadlines, dispatch receipts and the set of used thread IDs.
   Match responses to thread and turn, and recheck each grade against its sealed
   packet. Charge every retry.
4. Pass the original events and outer job clocks to
   [validate_throughput](audit/throughput.py). Measure wall time from preparation
   through final validation separately. The validator preserves every per-answer
   duration and request offset for scoring. It rejects within-worker overlap,
   missing jobs and premature reviews. A concurrent diagnostic cannot satisfy a
   frozen serial protocol. Keep the original receipts and serial validator intact.

### Matched questions with concurrent model waits

For a new comparison, choose the timing protocol **before** writing questions.
Keep a serial study serial. In the matched protocol, freeze the same three
methods and limits, then shuffle the order of methods so each permutation
occurs ten times. Each [matched_wave](audit/blind_batch.py) runs two questions,
each with fresh Git, stable and candidate threads. Use one event loop and
serial callbacks. Share only immutable source and prepared indexes. Each
investigation owns its ledger, session, tools and stamp of the pinned revision.

1. Supply six ordered `(question_id, arm)` keys, distinct callbacks, and a
   `reserve` function that persists the key to thread mapping before dispatch.
   Fail closed on an uncertain dispatch. Keep partial receipts. Never replace
   a completed attempt or resubmit a partial wave for a better time.
   If the protocol counts answer timeouts, supply `on_timeout` to preserve
   the last outstanding attempt. It runs only when the read deadline has
   elapsed, all six turns were acknowledged and every tool reply on the
   final turn was confirmed. Save its actual start, end and request ledger,
   mark the answer timed out, withhold any draft and close the client.
   Start the next wave with a fresh client. Earlier transport errors, a
   missing acknowledgement or multiple pending answers still stop the run.
   Blind reviews have no such fallback.
2. Seal all answers before separate tool-free grading. Compare every displayed
   control row with [check_control_display](audit/view_replay.py) and replay
   the managed labels. Check the same rows against the pinned Git blobs.
3. Feed [matched.validate](audit/matched.py) the same profile, plan, events
   and grades as the serial checker, plus the frozen schedule. It checks the
   original clocks, prevents overlapping local reads and charges all waiting
   time to each attempt. Report full wall time separately. Six threads can
   share a wait, so summed durations may exceed wall time.

This measures methods under the same concurrent workload. Scheduling and
contention can affect them differently. Compare the methods within the panel.
Do not treat a matched result as a serial measurement or infer isolated
latency from it. Keep a separate serial control for routine tool latency.
The validator cannot establish blindness or prove the build was frozen.

### What the timing experiments showed

On the first completed study, 180 answers consumed 1,545.33 seconds. Of those,
17.87 seconds were inside tools, 290.52 before the first request, 709.60 between
requests and 527.34 after the last. Blind grading added 238.05 seconds. On the
next study the corresponding totals were 1,752.11 seconds answering, 18.92
inside tools and 249.16 grading. Faster searches alone cannot recover minutes
unless they also prevent follow-up requests.

With fixed service durations, four workers and one local queue, schedule replay
projects 7m 41s and 8m 38s for those panels. These are simulations. A full live
study under ten minutes remains unverified.

The live pilot reused 12 exposed questions across three repositories. It kept
36 fresh answers and 12 blind reviews. Worker startup was accidentally serialized.
Setup to the first dispatch took 72.93 seconds. Answering then took 107.64 seconds
of wall time for 392.58 summed seconds. Local queue waits summed to 0.10 seconds.
Four separate review processes timed out at initialization before receiving any
packets. Resuming the sealed answers on one warm process took 14.50 seconds of
active grading for 50.61 summed seconds. Total time through the last review,
including failed startup and recovery, was 5m 24s. No answers were resubmitted.
The small sample missed a known regression in a separate fixed-source comparison.
It can flag problems quickly but cannot establish a clean release.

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
"${dev18_checkout:?Set dev18_checkout to the prepared candidate directory}/experimental/run" benchmarks/audit/check_directed.py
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

Use a private profile with a separate candidate checkout, version `0.6.3`, prepared
catalogs built against the exact source databases and no archived response override.
Keep the 0.6.1 comparison checkout and its pinned runtime separate. Commands below run serially.
The full replay also accepts pinned 0.6.2 development builds and 0.6.2. The smoke comparison
uses the current checkout. Keep prior version receipts under their original fingerprints.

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

Compare total elapsed time and returned bytes divided by supported decisions,
including the costs of every failed attempt. Also count paired wins where the
answer was supported, faster and smaller than Git on the same question. Report
the subset where both methods succeeded and show results by repository.
Separate time inside requests from the intervals before, between and after them.
Intervals can include model work, transport and scheduling. A lower first-response
size only helps if later reads preserve the evidence and the total cost improves.
Keep hindsight selections across answers out of release scores.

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

### Check the independent study against request logs

Freeze the study plan outside every searchable repository before launching attempts.
Keep its digest independently. Use the same model, generation limits, deadline and
call limits for each method. Match the three build identities and repository commits
against the freeze. Seal the questions separately from keys and blind assignments.

After grading, join the reviews to the submitted answer digests. Run this command
on the local warm series from one monotonic clock.

```sh
experimental/run -m benchmarks.audit.trial_receipts "$profile" "$plan" "$events" "$grades"
```

The `paired_outcomes` section splits each comparison into decisions supported
by both workflows, by the control alone, by managed alone, or by neither.
Compare direct and total citations in `both` to see whether either workflow
includes more unnecessary references on the same decisions. Zero citations
means precision is undefined for that group. Costs include failed attempts in
each group. Only the full panel determines the gates. This breakdown runs
offline from the existing grades and timings without new model calls.

The [synthetic fixture](audit/test_trial_receipts.py) shows the JSON format.
Include every attempt and every request, including errors, fallback and retries.
Record dispatch and submission in nanoseconds. Number requests from one. Use null
for the first relevant or sufficient source when never reached. A supported answer
requires at least one direct citation. Include a positive integer `max_calls` in
the plan limits. If `seconds` is specified, a submission after that deadline must
be recorded as a timeout. The adapter checks 16 KiB, repository pins,
matched methods, serial timing, answer identities and evidence order. Review every
ID in `lost_decisions` even if the aggregate score improves.

A successful exit only establishes that the supplied receipts are consistent with
the numerical thresholds. Separately check the independent seals, blind assignments,
transcripts, citation text and scope, internal reads, outcome grades and control logs.
Keep original failures in the denominator. Cold measurements belong in a separate series.

### Measure reliability separately

```sh
experimental/run -m benchmarks.audit.reliability "$profile" "$candidate_fingerprint"
# Retain the results.gz SHA-256 with the other receipts, separately from the folder.
experimental/run -m benchmarks.audit.review_reliability "$profile" "$receipt_folder" "$results_sha256"
```

The first command sends 300 development questions serially to the prepared candidate
through stdio. It allows 16 KiB per session, with a 100 ms pause between sessions.
It chooses the first visible Python definition or the first Python row and rotates
through callers, callees and tests. If room remains, it obtains citation coordinates
and submits an explicitly unknown outcome. It checks pinned source, duplicate lines,
budgets and gaps. The second command reopens saved source against Git and applies
the development keys offline. Response digests cover stored payloads with session
and packet handles removed. The measured byte charge includes these handles.

#### Frozen ff550df development results

| Operation | Attempts | Failed requests | p95 ms | p99 ms |
| --- | ---: | ---: | ---: | ---: |
| First source | 300 | 0 | 81.77 | 124.64 |
| Callers | 102 | 0 | 82.06 | 168.50 |
| Callees | 99 | 0 | 79.79 | 115.60 |
| Tests | 99 | 0 | 67.81 | 324.21 |
| Decision coordinates | 292 | 0 | 1.88 | 3.95 |
| Explicitly missing outcome | 288 | 0 | 1.47 | 2.90 |

All 1,180 requests completed. The 600 source requests had p95 of 80.84 ms and p99
of 132.08 ms. The slowest test lookup took 324.21 ms and returned unresolved leads.
With 99 observations the nearest-rank p99 for tests is the maximum.

Of 300 fixed follow-ups, 86 reported a static link and 79 added source. In the
other 214, 22 hit the work limit, 81 more had unresolved bindings, and 111 reported
no static link without either flag. A valid response can still leave a question open.
Exact coverage rose from 1,010 to 1,014 of 1,211 reference lines. Complete cases
rose from 228 to 230. Previously reviewed targeted inspections reached 239 on the
same development set. Avoid automatically following the first visible definition.
Choose the missing fact and the specific anchor before spending the next call.

This series uses prepared, code-only sessions and fixed navigation. It excludes model
reasoning, cold recovery, document retrieval, review of changes and production traffic.
It cannot establish 99.9% reliability or independent decision quality. Keep release on hold.
