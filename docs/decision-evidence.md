# What does a supported decision cost?

**Use the [focused workflow](focused-workflow.md) for day-to-day investigations.** Keep the seven-tool 0.6.1 installation for rollback. Local use and formal qualification are separate decisions. The comparison measures agent workflows with targeted Git access. The Python client uses a [compact line display](../experimental/decision_view.py). A direct MCP request returns structured source and handles instead.

## How to use it

Ask about one change, the condition that matters and the effect that would make the change safe or unsafe. For a checkpoint rollover, selection, durable publication and successful restoration are three separate claims. An inspected test can describe an expectation. Only an executed test or a matching run record can establish an observed outcome.

| Step | Software handles | Agent checks |
|---|---|---|
| Pin | Resolve the registered worktree to one local commit. Check scope and policy. | Is this the intended checkout and commit? Inspect local edits separately. |
| Find | Search the prepared index. Read exact lines from the pinned Git blobs. | Is the first file the implementation, a test or an alternative? |
| Follow | Resolve a selected call or read several offered windows together. | Which caller actually chooses this implementation? Does an error bypass it? |
| Decide | Keep a map from displayed labels to lines already sent. Reject missing lines and conflicting bytes. | Does each claim include its decisive assignment, effect, return or assertion? |
| Verify | Keep contract text and run records separate from source. | Identify remaining uncertainty. Run the smallest test that could disprove the proposed change. |

Use a full first read when multiple implementations compete. For a clear owner, `initial_files=1` keeps all ranked windows in the first file. Each deferred window remains a lead. Select several leads together when they answer the same question. Use a path read when the missing statement is outside an offered range. A targeted Git read is useful for literal identifiers. Record it against the same pin and shared budget.

### Example client

The caller supplies a dedicated `call(name, **arguments)` that returns the managed server's structured response and records transport cost. Use an already resolved full commit ID. Pass the view's instructions to the agent once.

```python
from experimental.decision_view import DecisionView

view = DecisionView(repo=repo, sha=sha, scope=scope, max_bytes=16384)
send(view.instructions)
for text in view.investigate(
    call,
    question="When saving fails, what prevents deletion of the previous checkpoint?",
    initial_files=1,
    context=[],
):
    send(text)

# Use only choices actually shown and selected in this investigation.
if selected_leads:
    send(view.inspect(call, selected_leads))
citations = view.citations(chosen_labels)
```

- A header maps a letter to a file. `A42` is physical line 42 in that file. `A42-45` includes both ends. The view never extends the range. Check the last labeled line before answering.
- The separator `|` preserves literal text. After `>`, each leading tab stands for four spaces. After `=`, decode a JSON string to recover tabs and control characters from source. For whitespace-sensitive work use the original pinned bytes. The replay reconstructs the text independently.
- `inspect` entries are `[lead, path, first, last, name]`. A selection such as `["@1", ["@2", 42, 45]]` requests the first whole window and an inclusive subrange of the second. The response names unread selections. Only returned lines can receive citation labels. The `at` field gives the first MCP row index followed by the displayed ranges in server order.
- For a separate, trusted Git read, verify the original commit, path and bytes first. Supply the actual `repo`, `sha`, `scope` and normalized `items` to `view.deliver`. A Git-only row does not consume an MCP row index. [Review mixed evidence](managed-rebuild.md#check-the-link-that-changes-the-answer) against Git before treating the coordinates as valid.
- A pending repair can change the session handle. Finish consuming the iterator. Earlier source labels survive a verified recovery, and old inspection handles expire. Restart after an interrupted MCP delivery. Never reuse labels across views or as `check_decision` packet labels.
- Charge both the server's raw replies and the text actually shown, each in its own ledger. The view tracks its displayed pages. The caller enforces shared calls, deadlines and bytes across tools, including errors, and passes the smaller remaining allowance on continuation. A compact display cannot increase the server allowance.

### Testing an ownership or dependency claim

On the development server, opt in with `declarations="python"` on the initial `investigate` call. Supply `view.proof_instructions` once in place of `view.instructions`. Ordinary lookup stays unchanged. Check the server's advertised fields first. Stable 0.6.1 does not expose this option.

For each requested outcome, identify the condition, the code that actually runs, and the observable effect. If two excerpts depend on each other, find the line that makes the connection. A method body can show how weights are restored, while the enclosing class establishes whose restore method it is. For a test, check the import and the actual assertion. A selected backend can still differ from the backend an operator requested.

- With the opt-in, the server checks up to four visible Python files for single-line class declarations of visible methods and short module imports used by visible test calls. The imported module must match a displayed or deferred implementation path. A deferred file remains unread.
- Since `1781003`, spare room can also show a dependency guard from the first implementation's sibling `__init__.py`. This targets an absolute `from` import followed by a short check that raises on the imported name. A version check establishes a requirement. To claim which version runs, verify the launcher and the installed dependency separately. Stop at the last verified call if the target is outside the snapshot.
- The server appends at most two rows and 512 bytes after packing the normal response. It keeps the reserve for deferred inspection and, when another call is available, at least 1 KiB plus ledger room before adding anything. The original rows keep their indices. New rows count against the same session and display budgets.
- After declarations, the remaining allowance can include one blank line between two visible Python excerpts. The server reads the intervening line from the pinned blob and extends the preceding row only when it fits. It never assumes an unseen gap is blank. Nonblank gaps still require separate citations or an explicit read. A blank alone cannot support a claim.
- Use ordinary discovery or `initial_files`. Explicit ranges, symbols, fixed window counts, relations and continuations reject this option. Imports in nested test functions, dynamic dispatch, multiline class headers and unresolved names may require a targeted read. Treat a static declaration as source. Verify execution separately.

## Fresh comparison at 15eb95b

Three independent authors each supplied 20 questions. Every question ran once per workflow on the same committed code. All 180 answers used isolated contexts, up to eight calls, 16 KiB displayed and 120 seconds. Sixty blind reviews evaluated randomized triples. Both assisted methods could use Git. All four capped attempts remain in the totals. This panel used prepared indexes and code only. The questions differ from earlier panels.

| Measure | Git | Stable 0.6.1 + Git | Managed + Git |
|---|---:|---:|---:|
| Supported decisions | 33/60 | 38/60 | 50/60 |
| Supported multi-hop | 18/36 | 18/36 | 29/36 |
| Direct citations | 192/204 | 234/251 | 312/318 |
| Every reference line opened | 46/60 | 49/60 | 52/60 |
| Median calls to sufficient proof | 4 | 2 | 3 |
| Warm request p95, ms | 63.62 | 94.01 | 101.23 |
| Total answer time, seconds | 672.18 | 537.17 | 542.76 |
| Seconds per supported decision | 20.37 | 14.14 | 10.86 |
| Displayed bytes per supported decision | 15,038 | 15,549 | 7,601 |

Managed had no confidently wrong answers or accepted false premises in six challenges. Direct citations by repository were 118/121, 103/105 and 91/92. The median was 3.5 calls across all managed attempts. Initial reads took 72.05 ms median and 119.89 ms p95. Git was used on 22 managed tasks. The client displayed 380,027 bytes from 446,042 underlying bytes including errors. Display bytes and billed tokens are different measures.

**Speed depends on the question we ask.** Across all attempts, managed spent 1.0% more answer time than stable and supported 12 more decisions. On the 37 questions both supported, managed took 4.2% longer and used 41.4% fewer displayed bytes. Against Git the savings were 46.7% in elapsed time and 49.5% in displayed bytes per supported decision, charging all attempts. On the 32 both supported, those savings were 21.1% and 23.6%.

**Inspect the misses before changing the ranker.** Managed recovered 13 stable misses and lost one stable success. Eight questions had no supported answer in any arm. Choosing the best submitted answer for every question could reach 52/60. That observation applies only to these submissions.

- Five managed misses lacked pinned lines. Two missed a file and three missed lines within an opened file. All ten misses had calls and bytes left.
- Five had every pinned line. A correct test assertion can still lack a citation tying the test import to the implementation. A separate failure occurs when the key requires a secondary detail beyond the decision in the question.
- Before freezing another panel, have a reviewer read the question without seeing the key and list the necessary claims. Reconcile these with the key. Make required checks explicit without supplying locations or answer hints. Distinguish indispensable proof from extra explanation. Preserve the original grades.
- For the client, test if supplying a single verified class or import binding when it is missing helps. Check the resulting claims, extra calls, source bytes and lost successes together. Keep the fast path for questions that already have sufficient proof.

The next release still needs 54/60 overall and 31/36 multi-hop, then a second independent pass. [Benchmark cost and controls](../benchmarks/README.md#fast-feedback-for-engineering-decisions)

## Earlier comparison at 6725e82

Three independent authors supplied 20 fresh tasks each from three repositories, including 36 multi-hop tasks and six false-premise challenges. Each question ran once with each workflow, rotating the order. All 180 attempts used isolated contexts, identical pinned code, up to eight calls, 16 KiB of tool replies and 120 seconds. One blind reviewer per question assessed all three anonymized submissions. Both assisted workflows could use Git. These are code-only decisions with prepared indexes. No documentation recall, runtime verification or standalone grep race was measured.

| Measure | Git | Stable 0.6.1 + Git | Managed + Git |
|---|---:|---:|---:|
| Supported decisions | 45/60 | 47/60 | 47/60 |
| Multi-hop supported | 24/36 | 25/36 | 26/36 |
| Direct citations | 170/179 | 198/205 | 193/201 |
| Confidently wrong | 1 | 0 | 0 |
| Calls, including rejected requests | 332 | 206 | 211 |
| Median calls to sufficient citations | 5 | 2 | 3 |
| Warm request p95, ms | 70.85 | 86.47 | 91.97 |
| Median first evidence, seconds | 3.25 | 1.59 | 1.75 |
| Median sufficient evidence, seconds | 6.71 | 3.17 | 4.18 |
| Total seconds per supported decision | 13.15 | 9.95 | 10.34 |
| Total bytes per supported decision | 10,011 | 12,926 | 9,941 |

Time and bytes per supported decision divide the total for **all** attempts by the supported count. Include failures, timeouts and abstentions. Dispatch time ends at answer submission. It includes generation, scheduling and transport. Startup and grading are separate. First evidence counts the first known relevant line or direct citation. Sufficient evidence uses the last arrival among the direct citations of a supported response. These are retrospective indicators. The first median covers 53 Git and 60 attempts in each assisted arm. Sufficiency covers 45, 47 and 47.

Against Git the rebuild saved **21.4% of elapsed time and 0.7% of bytes** per supported decision. Among the 39 questions both supported, managed was faster on 30, smaller on 25 and both on 24. Against stable, it took 4.0% longer and direct precision fell from 96.59% to 96.02%. Four stable successes were lost and four other questions recovered. The same total can hide regressions.

### Why change the display first?

- **The expensive part was the handoff.** Managed spent 5.71 of 486 seconds inside tool requests and 205 seconds between requests. The median gap was 1.29 seconds. Git spent 315 seconds between calls. A new cache could only recover a fraction of the 5.71 seconds unless it also removed a round trip.
- **Coverage and support diverged.** Managed opened every reference line for 55 questions. Ten of those answers still lacked proof. In nine, at least one decisive line was immediately beyond a cited range. Some reviewers required a connecting effect beyond the original reference list. The optional claim checker was never called. Make precise selection available on the ordinary read.
- **The client lost some options.** The benchmark adapter recognized suggestions for individual inspection but overlooked deferred handles. Three requests were rejected before reaching MCP. Two of those requests also exceeded the offered span. The new view addresses both kinds of leads and directs wider reads to a path. Another three errors were byte overruns. All original errors remain counted.
- **Measure the right clock.** The managed first read had a 114.93 ms p95. Across all native requests p95 was 105.72 ms. Including Git brought it to 91.97 ms. Summed tool time per question had a 141.83 ms p95. Every question stayed below 200 ms. A higher timeout alone would not repair an omitted citation.

### Offline display check

The 60 managed transcripts contained 211 replies. The display used 398,896 bytes versus 467,218 originally, **14.6% less**. Independent decoding recovered all 7,821 distinct source lines and resolved 201/201 prior citation coordinates. All six error replies remained charged. Rendering alone took 0.14 ms at p95. The replay trusts the recorded mapping from compact inspection indices to file paths. Neither changing the display nor resolving old coordinates demonstrates better answers.

On the separate 300-question historical panel, both budgets retained every previously opened line. These counts sum distinct lines within each investigation. No display exceeded its budget. Historical choices and source stayed fixed.

| Budget | Sessions | Lines preserved | Original bytes | Display bytes |
|---|---:|---:|---:|---:|
| 8 KiB | 300 | 27,310 | 1,573,604 | 1,423,959 |
| 16 KiB | 300 | 31,692 | 1,838,452 | 1,657,498 |

Run the [sealed replay](../benchmarks/audit/view_replay.py) from the development checkout. Keep private inputs, answers, keys and receipts outside every searchable repository.

```sh
experimental/run -m benchmarks.audit.view_replay "$trial" --seal "$decision_seal_sha256"
```

### Does the display help agents cite the right line?

In a separate diagnostic, 120 isolated answers used the same 60 archived managed transcripts. Each question was answered twice with no further reads. The order alternated. One blind review per question compared both answers and the original submission. The plain condition included the file path for compact inspections. The labeled condition used the entire display change, including deduplication, indentation encoding and label-based submissions. The trial cannot attribute the difference to a single formatting choice.

| Fixed-source result | Plain | Labeled |
|---|---:|---:|
| Supported | 47/60 | 56/60 |
| Multi-hop | 26/36 | 32/36 |
| Direct citations | 253/265 | 310/312 |
| Confident errors or accepted false premises | 0 | 0 |
| Median answer generation | 4.66 s | 3.39 s |
| Total generation time | 309.60 s | 221.59 s |
| Input tokens | 138,955 | 142,280 |
| Output tokens | 15,949 | 10,165 |

Ten decisions improved and one regressed against plain. The regression cited the configuration key and its values separately, leaving the binding unclear. Preserve the enclosing entry when it proves that a setting belongs to the selected configuration. The other three unresolved decisions lacked necessary source in the original transcript.

The display took more input tokens despite sending fewer bytes. Total reported tokens fell by 1.6%, and generation time fell by 28.4%. Generation excludes retrieval and grading. The model could not choose different reads. This is development evidence only. Retest with new questions and live tool choices before changing defaults.

## Development checks after the fresh comparison

The ten incomplete decisions had **50 direct citations out of 50**. Five had opened all their reference lines. All three methods missed the same eight tasks, so picking among their existing answers could support at most 52/60. A relevance score measures the citations an agent included. It cannot identify a required fact the agent omitted.

Replaying the 60 recorded action sequences through the prepared server retained all 7,656 opened source lines. Optional declarations added ten lines, two of them missing reference lines. Displayed bytes went from 380,027 to 380,608. First-read median and p95 changed from 36.07 and 64.91 ms to 37.63 and 71.05 ms. These are interleaved local replays with fixed reads. The fresh comparison used different execution conditions.

The 300 historical tasks retained all 27,310 lines at 8 KiB and all 31,692 at 16 KiB. The optional reads added 186 and 190 lines respectively. The independent historical checks compare path, line and text for every prior read. These counts say nothing about whether an agent will use a newly visible line.

### What changed the answer?

We selected all ten previous misses, the eight other cases where declarations added source, and two successful controls. Each condition generated a new answer from a fixed transcript. One blind reviewer per question graded all three using the original key. No arm could request more evidence.

| Fixed transcript | Supported | Direct citations | Total output tokens | Sum of answer seconds |
|---|---:|---:|---:|---:|
| Original reads | 6/20 | 104/105 | 2,697 | 68.85 |
| With declarations | 7/20 | 102/103 | 2,658 | 72.15 |
| With declarations and outcome guidance | 14/20 | 130/132 | 3,503 | 83.60 |

Outcome guidance kept all seven successes from the declarations-only arm. Against the original interactive grades on these 20, it recovered five cases and lost one. The first two conditions had identical prompts on ten questions and still disagreed on two of those ten. The small, selected sample and model variability limit causal claims. The extra reasoning also cost time and tokens. These scores cannot be extrapolated to the remaining 40 questions.

### Interactive retest on the same 60 questions

The agent chose all its reads, including Git fallbacks, with the declarations option and outcome guidance. Sixty isolated attempts used the same commits, eight-call cap, 16 KiB display allowance and 120-second limit. Each blind review considered one new answer and the unchanged managed and stable answers. Original grades remain frozen.

| Measure | Original managed | Retest |
|---|---:|---:|
| Supported decisions | 50/60 | 54/60 |
| Multi-hop | 29/36 | 33/36 |
| Direct citations | 312/318 (98.1%) | 355/371 (95.7%) |
| Every reference line opened | 52/60 | 56/60 |
| Confident errors / accepted false premises | 0 / 0 | 0 / 0 |
| Calls, including errors | 233 | 250 |
| Median calls per attempt | 3.5 | 4 |
| Displayed bytes per supported decision | 7,601 | 7,691.5 |
| Summed seconds per supported decision | 10.86 | 10.88 |

The retest kept **48 of 50** previously supported decisions. It recovered six, including four multi-hop, and lost two single-step decisions. Both losses were still supported for the original answer in the same blind review. One new answer cited the sorting operation but omitted the ordering of the emitted result. One attempted another read after using all eight calls. Its draft received no credit. The server tracked its own allowance while the intervening Git replies did not show the shared allowance.

All six misses were in Nexa_Code (14/20, 138/144 direct citations). Nexa_Compute reached 20/20 with 100/103 direct, and Nexa_inference reached 20/20 with 117/124 direct. The new reviewers scored the unchanged managed answers at 45/60 and stable at 34/60. Seven managed grades changed on unchanged submissions. This makes paired loss review particularly important. Keep the original 50 and 38 as the baselines.

The development runner overlapped up to four model waits and serialized local source requests. It took 211 seconds through answer submission and 290 seconds through the first 60 reviews. One malformed review required a separate retry with the same packet. The timed run excludes that recovery, setup of the panel and generation of the control answers. Request p95 was 71.22 ms. Concurrent timings include queueing and cannot establish a speedup against the serial comparison.

**Hold the default.** Both count targets were reached on an exposed panel. Two decisions regressed, direct precision declined by 2.4 percentage points and displayed bytes per supported decision increased by 1.2%. Fresh qualification is outstanding.

### Follow-up on the two losses

The first and second sets of 60 managed transcripts contained 16 sessions that reached eight reads. The last reply in every one of those sessions either omitted the remaining allowance or reported an MCP allowance that excluded Git. A display-only replay of `show_call_limit` retained all 16,272 distinct lines across the 120 sessions, adding 1,798 bytes across 483 replies. It showed zero on all 16 final reads. The caller supplies the shared number of calls left after each attempt, including errors, and the spare bytes after the unmodified reply. The caller must charge any added bytes.

Keep this experiment separate. A 12-question diagnostic combined the display change with extra guidance about the final result. It included both losses, all six gains and four previously supported decisions that used eight calls. With the same blind reviewer for each triple, it supported **8/12** versus **9/12** for the preceding workflow. The ordering detail was recovered and no attempt exceeded eight calls. Two previous successes became incomplete. This does not amend the 60-question results.

**The reviewer missed a false runtime claim.** One response claimed a cached instance method bypassed the transitive file guard. That would describe the historical root package. The [launcher](../experimental/run) instead selects the [pinned runtime](../experimental/bootstrap.py). A local check against the verified pin at `f39c5ae3` loaded 64 eligible files, refused the 65th, and reopened the first. The [regression test](../experimental/tests/test_managed_links.py) checks this behavior with a disposable Git repository. Keep the original blind grade of incomplete in the receipt and count the contradictory claim separately in the safety review. Do not promote this variant.

When source trees contain multiple copies of a module, verify the entrypoint, package search order and dependency identity before reasoning about a runtime override. If the required dependency is outside the searchable snapshot, state that limit. An exact path and a correct quote can still refer to the wrong implementation.

### Protect the next independent comparison

Before freezing a new panel, have an independent reader list the requested outcomes from the question alone. Reconcile each mandatory fact in the key with an explicit outcome or a link needed to establish it. If a secondary outcome matters, ask for it explicitly before freezing. Keep realistic ambiguity, difficult cases and false premises. Keep the keys outside indexed trees and never change a grade because the candidate missed a detail.

Track the identities of recovered and lost decisions alongside the totals. Report changes in the grades of unchanged archived answers separately. A repeated panel can diagnose failures. Only fresh questions can qualify the design.

## Fresh comparisons

Each row uses a separate panel of 60 decisions across the same three pinned Python repositories. Each question had three isolated answers with up to eight calls, 16 KiB displayed and 120 seconds. A separate reviewer graded each anonymized triple against the same pinned references. A second source review looked for consequential mistakes that survived grading. No score was revised after that check.

| Candidate | Supported, Git / stable / candidate | Multi-hop, same order | Direct citations, same order | Candidate time / bytes saved per supported result vs Git |
|---|---|---|---|---|
| `023ac57` | 40 / 48 / 56 | 22 / 28 / 34 | 96.92% / 94.01% / 95.15% | 43.3% / 37.4% |
| `02eaa23` | 40 / 51 / 59 | 20 / 28 / 35 | 97.47% / 96.92% / 96.27% | 47.9% / 37.4% |
| `1781003` C | 37 / 40 / 54 | 19 / 19 / 31 | 94.69% / 95.51% / 95.93% | 46.6% / 38.9% |
| `1781003` D | 38 / 50 / 55 | 17 / 29 / 32 | 95.88% / 95.58% / 96.13% | 42.9% / 34.6% |
| `d7a480a` E | 33 / 39 / 54 | 14 / 18 / 33 | 89.90% / 93.90% / 94.99% | 47.1% / 36.5% |
| `1bbd6d9` G | 37 / 44 / 58 | 16 / 21 / 34 | 94.44% / 95.31% / 93.96% | 52.5% / 37.2% |
| `541e240` H | 46 / 52 / 58 | 24 / 29 / 34 | 95.81% / 95.55% / 94.12% | 28.3% / 10.0% |

The savings charge every attempt, including failures. They include the benefit of answering more questions. For example, on the 40 decisions Git and `02eaa23` both supported, the candidate saved 24.3% of elapsed time and 18.3% of displayed bytes. It supplied 156 direct citations out of 166 on those decisions, compared with 129 out of 133 for Git. On the 19 additional supported decisions it supplied 125 out of 126. The [offline scorer](../benchmarks/qualification.py) reports these subsets separately.

Two different errors matter. A correct decision can include an unnecessary class name. A precise reference can also point at the wrong implementation. Reviewers found the second error in one of the 59 supported decisions at `02eaa23`. The decoder was correct, but a historical wrapper could not establish how the active runtime returned an error. Excluding that submission would leave 58 decisions. This motivated the package check in `1781003`. The inspected decoder alone supports a claim about decoding.

### First qualifying panel at `1781003`

The first panel reached both count thresholds exactly. The 54 supported decisions included 17 of 22 cross-file decisions and all six false-premise challenges. Three additional readers checked all 344 citations against Git. They found no confidently wrong answers. One answer identified a historical signature as conditional and explicitly left the active dependency unresolved.

The candidate retained all 40 decisions supported by stable and missed two that Git supported. Across its six misses, two attempts exhausted the allowance, two omitted part of the implementation and two lacked the binding between the requested interface and the cited behavior. The package guard itself drew two unnecessary citations. It matters when deciding which implementation executes. Omit it when the local behavior alone answers the question.

The matched run took 568 seconds through grading and validation. The median was four calls. Across 267 calls, warm service p95 was 73.08 ms. First lookup p95 was 100.81 ms. On the 35 shared successes, managed saved 24.3% of time and 8.4% of displayed bytes against Git. A pre-existing index and targeted Git fallback on 27 of 60 questions contributed to this result.

### Why the repeat blocked release

The next 60 fresh questions used identical software, instructions, commits and limits. The repeat took 547 seconds through validation. The candidate again reached both count targets and beat both controls on overall precision. It opened all reference lines on 49 tasks and supported 20 of 22 cross-file decisions. Median calls were four and warm p95 was 77.68 ms. In separate historical checks, all 600 sessions produced the same source lines and byte counts on both runs.

One answer was confidently wrong. All three citations were direct and all 16 reference lines were visible on the first call. The answer tied a timeout to launching a process, although the code samples the clock later. A scheduling delay separates those events. The later sample determines the cutoff. The independent reviewer initially overlooked the difference and confirmed it on focused review. More retrieval would have provided the same code. Preserve the expression and its measurement point when describing a bound.

Three other misses lacked an import, method or receiver binding. One attempt hit its call limit. Removing every declaration to improve citation precision would risk more of these failures. On the 36 decisions also supported by Git the candidate supplied 193 direct citations out of 204, compared with 118 of 121 for Git. Use this comparison to detect when extra correct answers hide excess citations.

### Why add a way to read multiple locations?

At `d7a480a`, the first read kept the original windows. When two Python windows were separated by one line, the server opened the gap and joined the excerpts only if the line was blank and the response still fit. In 600 historical sessions it kept all 59,606 previous line observations. This added 131 blank lines for 262 bytes. Guidance also asked for the calculation and when each input was sampled. On the exposed clock case, both subsequent answers identified the right measurement point.

Fresh panel E met the support and citation requirements. Three readers checked the 339 citations against source. They found no confirmed wrong decision or accepted false premise. The workflow needed a median of **five calls** to sufficient proof and five overall. All six unsupported answers came from one repository. Three had missed source. The others omitted a binding or overstated what an error ruled out.

The candidate made 284 calls. The tools spent a combined 6.44 seconds serving them, compared with 606.51 seconds of answer time summed over all 60 attempts. Warm request p95 was 82.12 ms and first lookup p95 was 118.87 ms. On the 31 decisions also supported by Git the candidate saved 14.62% of time but used 12.93% more displayed bytes. The larger savings in the table reflect additional correct answers.

One experiment included more related windows in the first response. On the same questions it supported 55 decisions including 33 multi-hop, lost four previous successes and still took five calls at the median. We set it aside. When the reader can already name two missing locations, requesting both at once avoids a round trip without guessing which files it wants.

### What the repeated questions can tell us

The development runner generated 60 new answers per change and compared them anonymously with the same archived submissions. It reused the questions from E. The controls and the original grades stay frozen.

| Development workflow | Supported | Multi-hop | Direct citations | Median calls through proof / all | Batches / requested ranges / failed batches |
|---|---:|---:|---:|---:|---:|
| E as scored originally | 54 | 33 | 322/339 | 5 / 5 | — |
| Multiple locations in a single request | 50 | 30 | 344/354 | 3 / 4 | 50 / 136 / 3 |
| Check links between caller and owner | 57 | 35 | 329/361 | 4 / 4 | 59 / 159 / 6 |
| Check paths first and limit separate headers | 53 | 32 | 320/334 | 3 / 4 | 46 / 116 / 0 |

The second batch trial recovered all six original misses but lost three previously supported decisions. It displayed 528,479 bytes versus 474,453 originally. Including each individual range instead of counting the batch once would give 353 operations versus 253 actual calls. In the third trial two misses omitted an essential ownership link. The next design distinguishes claims that cross a binding from behavior established entirely inside one function. The server never deletes a citation based on this heuristic.

Across the original and four anonymous reviews with different neighboring submissions, **identical archived candidate answers scored between 52 and 55**. Fifty-two were supported every time, and 55 at least once. Nine of 339 individual citations changed grade at least once. Stable ranged from 35 to 39, with 34 supported every time and 40 at least once. The neighboring answers, order and reviewer variation can all matter. A one-question improvement on a repeated panel gives weak evidence. None of these regrades replaces the original result.

### Beyond a successful lookup

Panel F stopped after dispatching 144 attempts. One answer exceeded the deadline and the client had no complete transaction ledger for it. The other 143 records were preserved, and the remaining 36 answers were never started. The panel was excluded from qualification and its questions from future comparisons. The [matched runner](../benchmarks/audit/blind_batch.py) can now preserve a final acknowledged timeout under a predeclared policy. Earlier transport failures or an unknown tool delivery still stop the comparison.

On panel G the retrieval code and prompts from `7b9110a` were unchanged. The benchmark changes are at `1bbd6d9`. Collecting answers took 472 seconds and blind grading with validation took 93 seconds. The candidate used 211 calls including 45 batch requests for 120 individual ranges on 33 questions. None of those requests failed. Counting every batch address separately gives 286 operations. The median was three requests, and warm p95 was 87.38 ms. The two unsupported answers missed test assertions. On the 36 questions also supported by Git, time fell 29.49% and displayed bytes fell 5.68%.

**A blind result of 58/60 hid a material error.** Independent readers matched all 381 citations against Git. One decision used a correct local ordering rule to claim that catalog validation would succeed. All three methods and the reference missed a registry gate that rejected the project before invoking that validator. The original counts stand. This comparison fails the safety check. Reviewers also caught a property described as callable and an exception claim that assumed well-typed inputs. Before sealing future cases, check the path from the requested entry point, including relevant configuration outside the reference snippets.

The precision shortfall was 1.35 percentage points against stable. Across the six completed comparisons A–E and G, reviewers marked 21 of 31 short class excerpts as unnecessary. They marked the other ten direct. Among short function excerpts 79 of 98 were direct. These counts use a simple first-line classification of excerpts of at most two lines. Automatically deleting every header would discard supporting evidence.

### Optional per-fact submission

The development client also accepts a proof list for each public fact. Supply `view.outcome_instructions` before the investigation, then call `decision, audit = view.submit(raw_json)`. Preserve the original decision and the audit with the investigation. Leave the regular flat citation interface available.

```json
{"claims":[{"fact":"The local check rejects an empty argument.","proof":["A12-14"]}],"gaps":["whether the caller always reaches this check"]}
```

Every original label must resolve to nonblank opened source. Overlapping intervals share a citation, with original subranges in the audit. Separate ranges stay separate. Gaps set `abstain` even when some facts are supported. An invalid proof raises an error. Report the failure. The client verifies coordinates. The reader must still verify the claim.

The first development trial of this format on panel G supported 59/60 including 35/36 multi-hop, with 378/399 direct citations. Both prior misses recovered. One previously supported decision failed because a range crossed an unread docstring and blank line. The repeated answers used 508,669 displayed bytes versus 480,753 originally. The answer on the registry case identified a conditional adapter path but did not check the registry. The same limited grading key still accepted it. This trial explains the added emphasis on entry points in the subsequent instructions. It cannot establish generalization.

### Panel H and the citation limit

Independent authors and reviewers checked the question scope against earlier decisions, including gates that can prevent a caller from reaching an implementation. Of 1,396 reference lines, 1,301 were new. All workflows used prepared indexes where applicable, a 16 KiB limit, up to eight calls and the same commits. The 180 isolated attempts took 484 seconds. Sixty blind reviews and validation took 100 more. This excludes question writing, screening, index preparation, historical replay and the separate source audit.

| Measure | Git | Stable + Git | Managed + Git |
|---|---:|---:|---:|
| Supported | 46/60 | 52/60 | 58/60 |
| Multi-hop | 24/36 | 29/36 | 34/36 |
| Direct citations | 206/215 | 236/247 | 352/374 |
| Median calls | 6 | 3 | 4 |
| Warm request p95 | 60.70 ms | 81.74 ms | 78.60 ms |
| Seconds per supported decision | 15.92 | 10.32 | 11.42 |
| Displayed bytes per supported decision | 10,160 | 12,593 | 9,144 |

The candidate used Git on 27 questions and opened all required lines on 59. Readers checked all 374 cited excerpts against Git. They found no confidently wrong answer or accepted false premise in the six challenges. All 600 historical sessions retained every prior line at 8 and 16 KiB. Eleven additional controls passed.

**Why two answers failed.** Both had every required line open. Separate facts each used at most 13 citations, but their combined lists contained 17 and 22. The client applied a 16-citation request limit to the entire answer. At `7dbc747`, each fact keeps its own limit. Every original label must resolve, and a merged excerpt still cannot exceed 200 lines. The standalone MCP check still accepts at most 16 ranges per request. On replay, 58 submissions were unchanged. The two newly accepted drafts passed separate blind review with 38/39 direct citations. Keep the original 58/60 score.

**Where time went.** Serving the requests took 5.74 of 662.36 summed seconds. The first lookup took 99.08 ms at p95. Time per supported decision fell 28.27% versus Git and rose 10.70% versus stable. On the 45 tasks supported by both Git and managed, managed saved 13.87% of time and used 14.59% more bytes. Across all attempts, matching the 25% byte reduction target required cutting about 88,400 bytes. Reply metadata accounted for only 45,612. Changes to source selection therefore matter more than trimming headers alone.

### Optional focused reading

At `c798d8e`, a client can choose `view.focused_instructions` and expose `view.inspection_schema()` for its own label selection field. This schema describes inputs to `view.inspect`. The MCP server still takes refs. Start with the decision boundary, read the smallest useful range, then spend more of the original budget if a necessary link is missing. The 6 KiB suggestion is a preference. The 16 KiB limit stays in force.

On the same 60 questions, 60 new attempts with blind reviews supported **59/60 and 35/36 multi-hop**. Both blocked decisions recovered. One previously supported answer abstained after eight calls. Reviewers marked 344/355 citations direct (96.90%). They scored the unchanged managed answers at 57/60 and stable at 48/60 in this round. Keep the fresh grades separate.

The repeat used 233 calls, a median of three, and 455,285 displayed bytes, down 14.2% in total. It averaged 7,717 bytes and 11.93 seconds per supported decision. Warm p95 reached 97.01 ms and first-read p95 reached 115.03 ms. No agent used a subrange of an offered lead. The change combined several instructions with a client fix. The pilot cannot isolate the cause or establish performance on unseen work.

### Panel I · Fresh test of focused reading

**52/60 supported, 33/36 multi-hop, 399/414 direct citations.** This cleared the context target and missed overall support by two. Stable retained a 0.56 percentage point lead on citation precision. The 59/60 focused repeat on panel H remains a development result.

Three authors wrote 20 questions each. Reviewers checked the scope, required facts and overlap before freezing. Each repository contributed twelve multi-hop questions and two false premises. All 60 cases required some new reference lines. In 46 cases every reference line was new. Of 1,466 reference positions, 1,218 were new. One repository contributed most of the overlap. Treat this as evidence about new decisions in familiar projects.

The comparison froze the focused client and retrieval code at `c798d8e`. The harness at `fd40279` checks separate historical and fresh revision pins. Each question ran once per method on identical source with eight calls, 16 KiB of displayed tool responses and 120 seconds per attempt. Prepared indexes, code only, no memory service. The runner overlapped two triples at a time and handled local reads serially. From launch to final verification, answers took 620 seconds and grading took 104 seconds. These times exclude question writing, screening, preparation, replay and additional safety review.

| Measure | Git | Stable 0.6.1 + Git | Focused + Git |
|---|---:|---:|---:|
| Supported decisions | 30/60 | 46/60 | **52/60** |
| Supported multi-hop | 13/36 | 24/36 | **33/36** |
| Citation precision | 213/226 (94.25%) | 253/261 (96.93%) | 399/414 (96.38%) |
| Confidently wrong | 2 | 0 | 0 |
| All required lines opened | 49/60 | 47/60 | 54/60 |
| Calls across all attempts | 353 | 253 | 255 |
| Warm request p95 | 48.77 ms | 72.25 ms | 85.18 ms |
| Seconds per supported decision | 30.38 | 16.53 | 15.49 |
| Displayed bytes per supported decision | 16,429 | 14,834 | 9,552 |

**Where the savings came from.** Charging every attempt, focused used 49.0% less time and 41.9% fewer displayed bytes per supported decision than Git. Total displayed bytes increased from 492,862 to 496,693. On the 27 questions both supported, the savings were 19.9% in time and 9.0% in bytes. The underlying focused responses before compact display used 588,716 bytes, or 11,321 per supported decision. These are byte counts, not billed tokens. On the 42 decisions also supported by stable, focused used 30.4% fewer displayed bytes and took 3.2% longer.

**Scope of the result.** Focused supported 20/20 in Compute, 17/20 in Inference and 15/20 in Code. It supported 25/28 cross-file questions. It used Git on 27 tasks. Its median was four calls, with a 111.57 ms first-read p95. Four answers abstained and four lacked necessary evidence. Six of these eight had opened all reference lines. Against stable it gained ten decisions and lost four. Against Git it gained 25 and lost three. No accepted false premise was found. One abstaining draft wrongly predicted a runtime error after reading an inactive package. The blind score counts that as an abstention. Check the launcher and package identity even when the signature looks conclusive.

### Local deployment checks

The separately installed `0.6.2.dev4` build at `639689b` adds registry routing, focused instructions and a hint for incomplete dotted names. It preserves the retrieval ranking. The fresh comparison above evaluates the frozen client workflow, not a second independent certification of this installation.

- All 415 offline runtime tests and 136 benchmark tests passed. The historical replay retained 27,310 prior lines at 8 KiB and 31,692 at 16 KiB across 300 sessions per budget. It checks preservation when replaying earlier selections, not which choices an agent will make.
- All nine tools ran over one stdio connection spanning three repositories. A separate fresh Codex app-server client using the activated MCP entry exposed nine tools and returned exact source verified against Git. The seven-tool fallback initialized separately.
- In a local spot check, an unscoped training question opened an unrelated utility first. Adding the verified adapter scope and asking about the selector returned the exact 16 lines in 1,305 bytes. Reopening deferred methods does not guarantee the class declaration was included. Check ownership explicitly.
- A selected caller query took 467 ms and a committed comparison took 568 ms in individual checks. These are examples of slow operations, not percentiles. Check the reported gaps before relying on static links.
- The local installation is an engineering aid. Two full independent passes on the same build remain outstanding. The [agent workflow](focused-workflow.md) explains how to handle uncertainty and decide when to stop.

### Finding genuinely new problems

One repository has little independent production behavior left on this snapshot. An audit of 149 functions found only 14 with no prior reference line in their body or declaration. Three of those had a branch, loop or exception handler. This is a warning about coverage, not a limit on possible questions. Rephrasing old cases would measure familiarity. Reserve future comparisons for substantial new committed behavior in the three repositories. Check new cases for overlap in both references and decisions before freezing them. Use the exposed cases only for development.

### How to read the timings

The serial comparison took 1,789 seconds. The next took 525 seconds including grading and validation, with two triples in flight per wave and one local reader. The dispatch order was balanced across methods. This overlaps model waits. The timing includes queueing, and different questions prevent a controlled estimate of scheduling speedup. Preparation, question authoring, independent source checks and historical replay are separate. All comparisons use prepared indexes and allow targeted Git fallback. They measure new questions on known snapshots. They do not establish runtime behavior, cold setup cost or results on an unfamiliar repository.

## Formal qualification

For a repeatability claim, use two fresh 60-task panels with matched revisions, budgets and blind reviews. Freeze the build, prompts, cases and protocol before each comparison. Require the same build to pass both. Record every loss and keep the fallback installed. Local adoption does not change the historical thresholds.

- Require at least 54 supported decisions and 31 of 36 multi-hop decisions, 85% direct citations overall and 80% per repository. Match or beat both comparison workflows on support and citation precision. Accept zero confidently wrong answers, false premises or historical evidence losses.
- Require at least 15% less elapsed time and 25% fewer returned bytes per supported decision than Git, with a median of at most four calls to sufficient evidence. Report model tokens separately. Byte savings alone do not establish token savings.
- Aim for 100 ms on routine reads. Spend up to 350 ms on a named unresolved dependency only when the additional work saves a follow-up. Report cold preparation separately. Keep the original scores under their original rules.

[Managed operating guide](managed-rebuild.md) · [0.6.3 results](0.6.3.md) · [Benchmark methodology](../benchmarks/README.md)

## Final local release

Nexa_Code 0.6.2 introduced the local daily workflow. The final repeat was a recovery test on panel I, with a stopping threshold of 54 supported decisions. The earlier independent result remains 52/60. This repeat cannot establish generalization. See the [0.6.3 release checks](0.6.3.md#worktree-verification) for the separate worktree and cache measurements.

The frozen revision `91cfa22` recognized Python imports from an unambiguous `src/` layout and gave the client more explicit guidance on early exits, stored fields, positional arguments and runtime selection. With `declarations="python"`, a visible construction and field read can add the short assignment that connects them. A package check on a deferred consumer can surface its version requirement without opening its implementation. These optional rows share the existing 512-byte allowance. The release uses the same retrieval logic and exposes the guidance in the server instructions. The evaluation ran the focused client with Git fallback. The local MCP gives agents the instructions. The Python client provides the optional recheck. The server does not invoke a model.

| Panel I | Supported | Multi-hop | Direct citations | Confidently wrong | Accepted false premises |
|---|---:|---:|---:|---:|---:|
| Original independent result | 52/60 | 33/36 | 399/414 (96.38%) | 0 | 0 |
| Same original answers, reviewed again | 51/60 | 32/36 | 404/414 (97.58%) | 0 | 0 |
| Same stable answers, reviewed again | 45/60 | 23/36 | 252/261 (96.55%) | 0 | 0 |
| Same panel with the guarded client recheck | 55/60 | 33/36 | 456/476 (95.80%) | 0 | 0 |

All three sets of answers in the repeat were anonymized for 60 fresh reviews. The original independent answers and grades remain sealed. Each new attempt used its own context, the original question, pinned sources, eight calls, 16 KiB of displayed responses and 120 seconds. The local reader ran serially while up to four model requests waited concurrently. Reviewers received the question, key, pinned reference lines and each submitted answer with its own citations. The regraded controls show how much review decisions can vary.

The first pass at `91cfa22` supported 50/60 with 29/36 multi-hop and 433/449 direct citations. One malformed grade was rejected and reissued blind. An optional client recheck at `c553f40` selected six unresolved drafts and two invalid citation lists without access to scores. It kept the one over-limit attempt incomplete. Each review used the question and previously displayed source in a new tool-free context, followed by a blind grade against the original controls. No additional Git or MCP reads were allowed for the model.

Blind grades initially gave the recheck 57/60. A separate review verified all 99 quotations in those eight responses and identified two false runtime inferences. Both came from comparing a historical dependency to its consumer. One had been scored as supported. The launcher put a different pinned package first. Matching a source line exactly cannot establish which module was imported.

The final client at `b66ca75` holds back a recheck when a visible package initializer is clipped or checks an imported dependency against a guard and that dependency also appears in the opened source. It leaves those drafts unresolved. Deterministically replaying that policy across the same 60 drafts blocked three rechecks, including a valid one. All five eligible prompts matched the stored prompts exactly. Only the five changed answers use their new blind reviews. The other 55 keep their first-pass answers and grades, including the cap failure. The policy was chosen **after** examining failures. This score is a same-panel diagnostic. It is not a new blind qualification.

The preceding repeat on `33097be` scored 53/60 with 32/36 multi-hop and 418/434 direct citations. The first pass generated one new answer per question. The recheck was selected by validation state, without scoring or ranking alternative drafts.

The new answers supported 20/20 decisions in Compute, 20/20 in Inference and 15/20 in Code. Relative to the sealed score, 5 previously missed decisions passed and 2 previously supported decisions did not. The tool opened all reference lines for 54/60. A complete set of lines does not guarantee a supported decision.

The five selected rechecks replayed 66,298 model-input bytes and took 32.88 seconds summed across tasks. Those bytes are separate from the original tool responses. The timing below includes those generation seconds and excludes setup and grading. The median exceeded the four-call target.

The repeat used 278 calls, with a median of 5, and 519,680 displayed bytes. Including failed attempts, that comes to 9,449 bytes and 16.53 seconds per supported decision. Warm request p95 was 89.46 ms. Service time, model time and end-to-end decision time differ. There was no new timed Git comparison.

The remaining five misses were all in Code. Two prior passes were lost. One exhausted the call budget. The other remained uncertain about an imported type. The additional misses involved the strength of a lexical match, an error branch on blob identity and the exact behavior of forward traversal. The two withheld dependency conflicts are among those unresolved cases.

Use this release for engineering assistance. For high-consequence claims, verify the selected runtime, look for a counterexample and run the relevant test. A static signature or version requirement cannot establish what a launcher imported. Two fresh passing panels on this exact release remain unverified.
