# Measuring code search for agent work

An agent resolves the revision it is investigating, passes its full SHA and a registered repository name to `search_code`, and uses the returned file and line to read the surrounding implementation at that same commit. Follow a symbol from its definition into callers and tests with further literal searches. Read a cited range from the immutable blob, for example with `git show <sha>:<path>`. A text occurrence alone cannot establish a call path. If the response is truncated, narrow the literal or raise the limit before making a claim about all occurrences. An unavailable SHA is an error; a complete empty result means the literal was absent from the eligible text at that revision.

## Initial local sample

One persistent MCP subprocess processed ten serial requests per query against Nexa commit `0671b821283ee2303c9cfcb250e1c27a05a61495` on the developer laptop. The source registry and SQLite store were temporary. Time covers request serialization through receipt of the completed stdio response. Server startup is excluded. Filesystem cache state was uncontrolled and the queries ran in the order shown.

| Query class | Result | Median round trip (ms) | Maximum (ms) |
|---|---|---:|---:|
| Rare definition, `class ResourceBroker:` | 1 line, complete | 127.0 | 158.1 |
| Absent fixture literal | 0 lines, complete | 123.7 | 126.0 |
| Broad literal, `def ` | 50 lines, truncated | 34.6 | 37.6 |

The full scans cost more in this sample. The capped query stops after detecting a 51st match. These values describe this commit and laptop only. Ten requests per class are insufficient for a reliable tail-latency target.

## On-demand evaluation

| Question | What to measure | Comparison |
|---|---|---|
| Does it return exact evidence? | Fraction of returned SHA/path/line triples independently verified against the Git blob. Count wrong-revision hits, false empty responses, and incorrectly reported truncation. | Derive expected lines from Git for rare, absent, renamed and deleted fixtures. Compare the same eligible corpus and match cap. |
| Is lookup fast enough? | End-to-end p50/p95 in ms by rare hit, full miss, and capped broad query. Separate first request from repeated requests. Record sample size, errors, repo size, eligible bytes, machine, Git version and cache state. | Alternate tool calls with equivalent pinned Git searches. Compare at the same output budget. Track CPU time and peak memory when scans dominate. |
| Does the agent find what it needs? | Time and tool calls to first verified relevant span, fraction of required implementation/caller/test files found within the budget, irrelevant bytes or tokens returned and final task success. | Replay pre-fix tasks with independently labeled evidence and the same agent and context budget, using direct Git search versus the MCP tool. Include wrong-repo and absent-answer tasks. |
| Would a persistent index pay for itself? | Build time, incremental edit/rename/delete time, local disk usage, and per-query latency saved on complete scans. | Estimate break-even queries as build and refresh cost divided by measured time saved per query. Recheck correctness at each SHA before adopting it. |

Google SRE recommends monitoring latency, traffic, errors and saturation and examining distributions. For this local tool, round-trip latency and errors are the immediate signals. GitHub’s code-search engineering account explains its use of indexes for a much larger corpus. A local persistent index should earn its maintenance cost on measured work here. [Google SRE](https://sre.google/sre-book/monitoring-distributed-systems/) · [GitHub code search design](https://github.blog/engineering/architecture-optimization/the-technology-behind-githubs-new-code-search/)

ContextBench evaluates retrieval quality alongside agent task success and efficiency. Agent Retrieval Bench evaluates what files an agent needs next from a fixed commit, including code-to-test and absent-context cases. Those are appropriate patterns for evaluating how an agent follows an exact match. This tool orders literal hits by tree position, so ranking scores would measure something different from its correctness contract. [ContextBench](https://contextbench.github.io/) · [Agent Retrieval Bench](https://arxiv.org/abs/2607.24882)

## Snapshot and citation contracts in Nexa_Code 0.2

Run the same explicit index command with the new full commit SHA after a commit. If its first parent is indexed under the same policy, the index compares their Git trees, carries forward unchanged membership, and examines only changed paths. Other revisions use a full inventory. Both paths reuse extracted Git blobs and publish membership and search entries in one SQLite transaction. The receipt reports the update mode, base SHA, and changed path count. A rename counts as an addition and a deletion and can reuse the existing extraction. The cache lives under `nexa-code-index/v1.sqlite` beside the configured document database. Its identity includes the registered repository name and root, commit, parser version and inclusion policy. A failed build can be retried without publishing a mixed snapshot. Parse failures retain lexical coverage and are reported by path. Exclusions include policy-skipped entries and binary blobs. An unchanged refresh reports zero extractions.

A Python symbol result gives its qualified repository name, enclosing scope and inclusive lines. A ranked result identifies the source span and the evidence for selecting it, including parsed imports or filename-based candidate tests. Relative imports are interpreted from the file's location in the requested snapshot. Matching modules are candidates and remain subject to project scope. Ranking uses lexical BM25 over path, name, documentation and body fields. Code and historical documentation may both match. Use `scope` to constrain the source directory when needed.

`read_code` takes one path and up to 200 inclusive lines within a 64 KiB excerpt. It reports the actual final line, the blob object ID and the text encoding used for the excerpt. Exact reads and literal search also work without a built index. The code-only workflow does not open the lab document database.

Run the historical evaluation on demand with the installed environment:

```sh
.venv/bin/python evaluation/replay.py /path/to/Nexa_compute > /path/to/local/report.json
```

The deterministic replay uses two pinned pre-fix snapshots, ten labeled questions, a known direct Git search term for each, and alternate execution order across five rounds. Both arms receive at most eight locations and twelve-line windows capped at 600 bytes each. Returned windows are verified against Git independently. Reported time to first evidence excludes scoring time. Irrelevant bytes are excerpt bytes outside the manually labeled lines. These narrow labels can miss other useful evidence. The replay measures the local retrieval APIs and scripted search/read behavior; it does not measure a model generating a patch or stdio transport latency.


## Initial promotion decision

On the Nexa laptop the cold build took 3.17 s (2,717 extractions). Updating the cache for the second historical commit took 89 ms (24 extractions and 2,781 reused entries). In the ten-question replay, including checkpoint recovery, the ranked lookup had a 26.3 ms median and 38.0 ms p95, versus 11.6 ms and 48.1 ms for direct Git. Ranked search returned 2 of 11 required lines and direct search returned 3. Median time to first verified line, counting only successful trials, was 89.9 ms for ranked and 30.0 ms for Git. The miss sets differ, so these conditional medians alone cannot establish superiority. Ranked excerpts contained 32,295 bytes outside the labels versus 24,336 for Git on one pass through the ten cases.

Ranked retrieval stays opt-in. The positive current-revision example is the release question above: the first ten ranked locations contained the workflow broker and its ownership tests. Finding `ResourceBroker.release` and reading its lines at the same SHA then showed the lease-ID comparison. Current-revision success is separate from retrieval on historical code before those fixes and tests existed.

## Passage-ranking replay

Ranked lookup uses local FTS5 candidates, searchable passages of up to eight lines, and additional candidates for exact Python definition names and textual calls in tests. Python passages retain their enclosing name and start a new passage after a function docstring. A matching method spelling can refer to a different class. Verify the returned lines at the requested SHA. The extractor version changed, so rerun the explicit index command for previously indexed SHAs.

On the same ten historical questions and unchanged excerpt budget, the revised ranking returned 10 of 11 labeled lines, compared with 2 for the earlier ranking and 3 for direct Git. Three of nine answerable questions had labeled evidence in the first result, up from one. The Rust KS loop remained outside the returned excerpts. Lease expiry moved from first to fifth. The median ranked lookup was 32 ms and p95 was 46 ms on the development laptop. Median time to first verified line among successes was 164 ms for ranking and 27 ms for Git. Each arm succeeded on a different subset. These questions informed the change and should be treated as regression cases. Ranked search remains opt-in pending independent task and scale measurements.

## Following a test to its implementation

For paired results, `static_test_call` identifies the test call line, the expression the test uses, and the target file and definition line. The first result is a test passage and the second is a candidate behavioral line inside the resolved definition. Nexa_Code resolves simple Python imports, aliases, explicit re-exports, and methods on directly constructed instances against the indexed snapshot and scope. Similar method spellings alone do not establish this link. A static call may be mocked at runtime, and the selected implementation line still needs verification. Ambiguous candidates retain ordinary lexical ranking.

For recognized source-to-target conversion questions, retrieval checks for an explicit directional Python call in the candidate passages. If it finds none, it returns an empty result with `status=insufficient_evidence`. That describes the search evidence. Arithmetic conversions, other languages, and paraphrases outside the recognized grammar can require independent inspection. This is a targeted check for a false premise, not general natural-language fact verification.

Questions explicitly asking where code silently or automatically performs an action likewise require a matching Python call. Returned matches have candidate status. An empty insufficient-evidence response applies only to the candidate passages and the supported syntax.

## Reading paired evidence in one call

Call `read_evidence` with a registered repository, a full commit SHA, a plain-English
`question`, and optional directory `scope`. The index must already contain that snapshot.
Both the Nexa_Code and legacy Lab Memory stdio servers expose this read-only operation.
The tool rechecks eligible paths in the Git tree, verifies the blob contents, and returns
whole lines from up to two excerpts. `static_pair` identifies a resolved Python test
call and a candidate implementation passage. Inspect their text to decide whether they
answer the question. `unlinked_candidates` supplies possible reading locations when a
unique link could not be established. `insufficient_evidence` applies to this search.
A missing index or inconsistent blob is a tool error. Parser failures are counted in
scope. Old snapshots remain usable while another revision is checked out.

`max_bytes` bounds the compact JSON structured result (default 8192, range 1024–65536).
The MCP envelope and its compatibility text copy add wire bytes. Context shrinks around
both anchors together. If the lines cannot fit, `budget_exceeded` returns no excerpts.

For guarded input failures, the link can include `forwarded_guard`. The direct
target remains the wrapper. Its first executable statement must call a statically
imported function with wrapper parameters. The additional citation identifies
the wrapper call line, the callee and the raise line. The two returned excerpts
are the test call and guard. The tool looks for a matching Python exception type
and literal message in a scoped test assertion. Competing guards, shadowed names,
dynamic calls and a second forwarding hop fall outside this resolution rule.
This is source evidence. It does not establish that a particular test ran.

When the selected test checks a literal diagnostic, `read_evidence` can use that
assertion to locate a matching raise in a module-local helper or a method on a
typed receiver. The optional `assertion_match` field records the two anchor lines,
the entry call and a bounded candidate route. These remain `unlinked_candidates`
with a null `link`. The two Git excerpts and matching diagnostic are evidence for
review. Runtime dispatch and the behavior of external code require separate judgment.
Scoped questions with weak subject support in the first two passages can return
`insufficient_evidence`. That status describes the retrieval attempt and does not
establish absence throughout the repository. No project modules or models are loaded.

For an agent, the default evidence loop is one call. Send the question, SHA and
known scope together. The tool selects and verifies the cited source. The agent
judges whether those lines support the user's claim or contradict it. If the
result is empty, report the scoped evidence gap. Make a second, targeted
`read_code` call only when a specific unresolved line or branch would change
the judgment. The tool never invokes an LLM or executes a workload to resolve a call.
