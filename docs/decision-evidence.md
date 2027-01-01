# What does a supported decision cost?

**Keep 0.6.1 active.** The [line display](../experimental/decision_view.py) at `15eb95b` is an opt-in Python client for the [managed server](managed-rebuild.md). It leaves the server and its default replies unchanged. On a fresh panel the client supported 50 of 60 decisions, four short of the target.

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

## When can the default change?

Use two fresh 60-task panels with matched revisions, budgets and blind reviews. Freeze the build, prompts, cases and protocol before each comparison. Require the same build to pass both. Record every loss and keep the fallback installed. Activation is a separate decision.

- Require at least 54 supported decisions and 31 of 36 multi-hop decisions, 85% direct citations overall and 80% per repository. Match or beat both comparison workflows on support and citation precision. Accept zero confidently wrong answers, false premises or historical evidence losses.
- Require at least 15% less elapsed time and 25% fewer returned bytes per supported decision than Git, with a median of at most four calls to sufficient evidence. Report model tokens separately. Byte savings alone do not establish token savings.
- Aim for 100 ms on routine reads. Spend up to 350 ms on a named unresolved dependency only when the additional work saves a follow-up. Report cold preparation separately. Keep the original scores under their original rules.

[Managed operating guide](managed-rebuild.md) · [Stable release](0.6.1.md) · [Benchmark methodology](../benchmarks/README.md)
