# Nexa_Code Interactive

The [dev7 six-tool server](../docs/dev7/README.md) runs alongside the 0.5.7 `read_evidence` reader. Start with the [setup guide](../README.md#quick-start), [agent workflow](../AGENTS.md) and [comparison](../docs/interactive-0.6.md). See [revision decisions](ITERATIONS.md) and [measurement records](results/).

## Checked decisions

[Turn opened source into a checked answer](CHECKED_DECISIONS.md) with one evidence record per requested outcome. This opt-in client leaves the installed server unchanged.

## Opt-in connected evidence

The [developer guide](../docs/developer-workflow.md) traces the changes from the 0.5 reader to the 0.6.1.dev7 preview, including a worked recovery example and measured limitations.

The separate [local engineering context server](CONTEXT.md) adds Recall, Evidence and an optional selected-call Connect mode. It uses a private prepared collection of committed documents and receipts.

For decisions spanning a Python caller, a value selection and an effect, see the [connect.v1 experiment](CONNECT.md). The tool is disabled by default. The installed reader, navigation defaults and commit hooks are unchanged.

## Prepare active worktrees

Run maintenance separately from the MCP server. Use the same registered configuration and index as the server. Run this after adding or switching worktrees if their commits are cold. The command processes one distinct commit at a time and can run in the background. Existing hooks are unchanged.

```sh
experimental/run -m experimental.prepare --repo "$repo" --worktrees
```

For approved context add `--context-root "$context_root" --manifests "$manifest_dir"`. Supply one reviewed `<full-sha>.json` per commit. A missing manifest reports `no_manifest` and leaves any existing collection alone. The optional absolute `NEXA_CODE_NAVIGATION_ROOT` selects a separate navigation directory for both preparation and serving. The shared source index still receives any missing snapshots. The server reuses the two most recent catalogs, rechecking pinned inputs after database writes. Open sessions keep their original commit. A context gap returns space to code previews. Check the gap and continue at the reported offset as needed.

### Evaluate Nexa_Code on itself

From this checkout, use an unused local path outside Git. Keep the generated registry private.

```sh
experimental/run -m experimental.evaluation_policy "$PWD" --sha "$sha" --output "$registry"
```

Use this registry with the same commit and unset any `NEXA_CODE_INDEX_PATH` override to use the separate SQLite path beside it. This checks Git filenames before indexing. It excludes known evaluation scripts, reports and archives, including mixed guides with results. Review new fixtures and renamed inputs before a blind run. Filename filtering cannot detect copied answers inside ordinary source. Keep question sets, answer keys, traces and grading outside all searchable collections and the agent session.

## Everyday index replay

The previous everyday run was deterministic across two hash seeds, yet its results differed from the frozen 0.6.0 pilot. SQLite scored 267,747 documents across 296 snapshots before filtering by membership. The benchmark commit contained 116,311 documents. Other commits could make terms common enough to discard or change BM25 ordering.

This build uses a per-commit full-text index alongside the shared incremental store. The refresh command also prepares the navigation catalog before the first query. Newly generated Git hooks run that command in the background. See [preparing a commit](#preparing-a-commit) for existing installations.

### Replay results

Both everyday runs used Nexa_Compute commit `c5f2c31f70b754d02bdd2b0e257477e90018c90e`, the same questions, definition facts and an 8,192-byte workflow limit. The candidate ran serially on an isolated copy of the everyday database. The earlier run lacked a prepared catalog for this historical commit. The timing comparison captures both changes together.

| Measurement | Previous | 0.6.1.dev1 | p95 change |
|---|---:|---:|---:|
| First request after initialization | 263.35 ms | 51.98 ms | −80.3% |
| Launch through first results | 374.50 ms | 158.31 ms | −57.7% |
| Warm discovery, first pass | 60.50 ms | 55.99 ms | −7.5% |
| Warm discovery, second pass | 60.19 ms | 55.90 ms | −7.1% |
| Four calls, first pass | 270.60 ms | 187.64 ms | −30.7% |
| Four calls, second pass | 262.15 ms | 180.02 ms | −31.3% |
| Single-call passages | 165.15 ms | 121.84 ms | −26.2% |
| Discovery on 40 held-out questions | 60.19 ms | 61.82 ms | +2.7% |

The 40-question discovery median fell from 51.96 to 45.74 ms. That cleared the 50 ms median gate. The first-request improvement cleared the 100 ms cold gate. All seven automated checks passed. Cold p95 is the slowest of ten fresh processes with ordinary OS caching. Preparing the historical commit took 7.70 seconds and 27.9 MiB. Each additional prepared commit uses more storage.

- Ordered workflow digests for both sets matched the frozen pilot. Both hash seeds gave identical responses on 400/400 cases. All 100 adversarial cases stayed free of proof claims.
- Checked ranges rose from 25,504 to 25,556. The separate passage replay restored two missing bodies, returning 431 Git-verified bodies covering all 2,697 protected lines. The four-call workflow could reach all those lines and its fixed inspection actually read 2,447.
- The regression suite passed 57/57 tests. A disposable Git repository exercised the post-commit hook. A separate main → historical → main check returned the correct commit each time and repeated the initial results.
- Independent citation review and timed edit trials belong to the original pilot. They have not been repeated for this prerelease.

Compare the [paired measurements and build digests](results/everyday-0.6.1.dev1.json) with the [frozen workflow](results/release-0.6.json) and [frozen passage replay](results/passages-0.6.json). To reproduce with the private inputs, prepare the benchmark commit on a consistent copy of the shared index, then run `experimental.qualify` and `experimental.passage_replay` as described below.

## 0.6.0 pilot decision

The [local pilot](results/production-0.6.json) passed the recorded checks. The experiment covers a single frozen repository and a repeated maintenance task. The maintenance task also informed client design. Treat this as a reason to expand testing before a broader rollout.

| Check | Measured result |
|---|---|
| [Independent decisions](results/decisions-0.6.json) | 33/40 complete, 15/22 multi-hop, 3/9 cross-module, 100/102 final citations relevant |
| [Historical replay](results/release-0.6.json) | All 2,697 protected reference lines reachable. Ordered responses repeated on 400/400 questions. No proof claims on 100 adversarial questions. |
| [Single-call compatibility](results/passages-0.6.json) | 431 verified bodies returned. All 2,697 protected lines present in the actual text. 124.63 ms p95. |
| [Read capacity](results/related-audit-0.6.json) | 38/40 missing files recovered, 22/40 complete ranges, 22/40 actual complete reads with the answer key, up from 10/40 |
| Initial response | Frozen median 48.28 ms, p95 60.23 ms. First query p95 46.78 ms over ten initialized processes. Launch through first candidates p95 153.34 ms. |

The four-call mechanical workflow took 325.57 ms p95 on the frozen questions. It exposed 36/40 full sets of anchor ranges, down from 37/40. Automatically inspecting the alternate reader's suggestions covered 11/40 sets of anchors. In the historical replay that fixed inspection left 250 protected lines unread in 11 cases. Use the independent decisions to evaluate an agent choosing its own ranges. Use single-call passages without compact mode for the original reader's source delivery. These are separate workflows.

### Verified edit timing

Each arm used fresh participants on the same pinned 0.5.7 edit fixture, eight calls, 16,384 structured bytes and 240 seconds. Times include all attempts through the successful verifier. The cache challenge ran independently afterward.

| Client | Local only | Nexa_Code only | Nexa_Code first |
|---|---:|---:|---:|
| [Separate requests](results/trial-0.6.json) | 14.402 s | 33.806 s | 30.100 s |
| [Bundled fixed windows](results/trial-lookup-0.6.json) | 13.376 s | 16.261 s | 16.581 s |
| [Bundled structural windows](results/trial-expanded-0.6.json) | 14.130 s | 10.939 s | 12.404 s |

The first row includes one hybrid budget overrun in the descriptive timing. In the final row one local control exceeded the cap by 651 bytes. We retained it and ran one fresh additional control. The original local median including the overrun was 13.671 s. The integrated median beat both comparisons. CLI byte counts were participant-reported. All nine in-budget final edits passed both checks. All three integrated participants used local search for gaps. One exclusive participant needed four verification attempts. Independent review found all 43 edit citation groups relevant, including partial support for three groups in the additional local control. Relevance alone cannot certify complete edits.

Use `experimental/run -m experimental.lookup 'search terms' --repo nexa --sha "$PINNED_COMMIT" --max-bytes 12288` for a single local interaction that retrieves actual source with line numbers. It bundles compact discovery, an outline when useful and an inspection. It prefers whole short definitions and merges overlapping reads. `--definitions` uses definition discovery directly. The default is 8,192 bytes. The 12,288-byte setting above is the first request allowance in the separate 16,384-byte edit trial. The frozen 40- and 400-question runs retained their 8,192-byte cap.

## Run locally

Use the same Python minor version as the existing index. These checks used Python 3.14 with SQLite FTS5. In a full checkout, from the repository root, run

```sh
python3 -I -B experimental/bootstrap.py
experimental/run -m unittest discover -s experimental/tests
experimental/run
```

The last command starts a standalone JSON-RPC server on stdio. Bootstrap reconstructs the frozen 0.5.7 dependency, verifies its digest, applies `runtime-pin.patch` and verifies the candidate separately in `.runtime-pin`. For sparse checkouts, supply the archived `artifacts/retrieval-definition-context/source` directory as the bootstrap argument. Alternatively, set `NEXA_CODE_057_SOURCE` to the trusted 0.5.7 source root **at bootstrap**. The launcher always uses the verified candidate directory.

### Preparing a commit

The 0.6.1.dev1 candidate uses the shared index. Set `NEXA_CODE_INDEX_PATH` to an absolute path to a consistent private copy for an isolated trial. A missing snapshot still fails explicitly.

```sh
experimental/run -m nexa_code.cli index nexa "$PINNED_COMMIT"
```

The command indexes or reuses the commit and then prepares navigation. The same step runs after successful enrichment. New hooks created by `experimental/run -m nexa_code.cli install-hooks nexa` use this launcher in the background. Installation refuses existing hooks. Older hooks continue to run their original commands. For an already indexed commit, prepare just the navigation data with

```sh
experimental/run -m experimental.prepare --repo nexa --sha "$PINNED_COMMIT"
```

Writers serialize preparation and publish one private SQLite file per pin by atomic replacement. It holds definition locations, postings and a commit-specific full-text index. Document counts, term frequency, MATCH and BM25 use the same corpus. Scope still filters eligible paths. Other commits can share immutable blobs without changing these scores. Reuse checks the repository, policy, commit, database identity, membership and Python call inventory. Active sessions retain their database and WAL generation checks.

Preparation costs disk space and runs outside the query path. A missing or stale projection can mean a slow first read while the server builds temporary ranking data. Serving never publishes a projection. Preparation failures surface after the shared snapshot has been committed. Rerun preparation after correcting the cause. Existing 0.6.0 catalogs and release receipts remain separate.

## Budgeting for source reads

Interactive 0.6 supports a session-level `reserve_bytes` on the first discovery. It defaults to zero for existing clients. Discovery and follow requests cannot spend that reserve. Each inspection reduces the outstanding reserve by its actual structured response size. Reserve a call as well as bytes. The four-call limit still applies.

Start with a compact page and inspect immediately when the implementation is clear. Use a guide when several files or helpers compete. An optional second discovery with `passages=true` runs the pinned 0.5.7 source lookup on the question. It is slower and rechecks Git identities. It returns candidate source only, including when the underlying implementation checked a test relationship. With `compact=true`, passages return addresses only. Otherwise a null text value means the address is available for inspection but its body was omitted. A truncated guide or passage page represents a partial search.

A four-call example, using session and reference values from the actual responses

```json
{"question":"Where does the trainer take and clear a checkpoint request?","repo":"nexa","compact":true,"limit":8,"reserve_bytes":2560}
{"session":"<session>","question":"Where does the trainer take and clear a checkpoint request?","passages":true,"compact":true}
{"session":"<session>","direction":"guide","refs":["<first discovery ref>"]}
{"session":"<session>","compact":true,"refs":[{"ref":"<selected ref>","start":105,"end":107}]}
```

Compact responses declare columns. Discovery retains the same ranked definitions and preview lines while omitting call lists. The guide combines local alternatives, imports, other ranked paths and neighboring definitions. Its file column uses a zero-based position in the supplied refs for known files and −1, −2, … for entries in the new files list. Use the returned handle verbatim. Compact inspection identifies each input by its zero-based position and returns inclusive lines, exact text and encoding. Keep the original request and path mapping with each read. All modes use the same session pin and byte accounting.

## Workflow

1. Start `discover` with a concrete engineering decision, an absolute registered `workspace` when needed and a small first `budget`. The returned session pins repository, policy, SHA and scope. An explicit full commit wins. Read dirty edits separately.
2. Check the caller and distinguish adjacent implementations. Use `follow` with `direction="outline"` and one or more whole refs to list alternate definitions, decorators and module setup in those files. Set `compact=true` on an outline to save space for reads. The five columns are the zero-based position in the supplied refs, the new reference, inclusive start, inclusive end and name. Use that position to recover the original path. Use `mentions` and an `identifier` present in the selected span for literal field uses, including imports. These hits can include unrelated bindings, comments or strings. They cover up to 100 ranked indexed spans per ref.
3. If a file is missing, use `follow` with `direction="related"` and whole discovery refs. It interleaves Python imports, distinct definition matches and full-text hits within scope. Each additional path appears once per search. Compact rows contain path, ref, inclusive start, inclusive end, name and match channel. A matching import is a lead. Check the binding and inspect the relevant code before relying on it.
4. For Python call paths use `callees` or `callers`. Check static edges against the caller. Dynamic targets can remain unresolved. Partial inventories and text-only results carry no guarantee of exhaustive coverage.
5. Use `inspect` for exact lines. A whole reference can be narrowed with inclusive `start` and `end`. If a requested span is omitted, use `omitted_indices` to identify the input positions and retry smaller ranges. Repeat the same request with the returned `next_offset` to continue a page. Use a new question in the session for another lead. Verify claims against the source before editing. Use local inspection for gaps.
6. A static edge cannot prove runtime behavior. Run the relevant tests. Report missing evidence and distinguish it from evidence of absence.

Example tool arguments, replacing the session and ref with actual values

```json
{"question":"Where does the trainer take and clear a checkpoint request?","repo":"nexa","budget":2800,"max_bytes":8192}
{"session":"<session>","direction":"related","compact":true,"refs":["<ref>"],"budget":1400}
{"session":"<session>","direction":"outline","compact":true,"refs":["<ref>"],"budget":1500}
{"session":"<session>","refs":[{"ref":"<ref>","start":105,"end":107}]}
```

Limits are per session, defaulting to 8,192 structured JSON bytes, four calls and 300 seconds over MCP. Choose the total up front. Use a small first reply to leave room for source. MCP framing, mirrored text and model thinking cost extra. Up to four active sessions share a serial process. New discoveries resolve HEAD again. A detected database or WAL change can conservatively expire a session even if a different snapshot changed. Time checks occur at operation boundaries and during traversal. They do not interrupt an in-flight Git or SQLite operation.

## Interactive 0.5.0 release decision

**Blocked.** The [release screen](results/release-0.5.json) failed historical preservation and frozen discovery median. This is a separate experiment. The installed 0.5.7 package and MCP configuration are unchanged.

| Pinned Nexa_Compute workload | Prior interactive workflow | With optional related navigation |
|---|---:|---:|
| Required files found | 185/225 | 219/225 |
| All required ranges reachable | 185/225 | 201/225 |
| Protected 0.5.7 lines missing | 208 across 16 cases | 99 across 8 cases |
| Warm discovery p95 | 74.42 ms | 64.82 and 66.12 ms |
| First request p95 after initialize | 237.04 ms | 56.64 ms |
| Process launch through first candidates p95 | 337.44 ms | 161.25 ms |

The [historical comparison](results/real-0.4.json) starts from the same ordered discovery digest. Both new runs returned identical ordered responses on 400 questions including 100 adversarial cases, ignoring session tokens. Checks covered 3,200 Git previews and 27,607 candidate range bounds. No proof fields were returned in these operations. The extra related request cost 51.82–54.17 ms p95. All navigation calls together took 132.12–140.15 ms p95. Cold measurements compare [0.4.1](results/cold-0.4.1.json) and 0.5.0 on ten matching starts each with a precompiled runtime. The new projection used 8,122,368 bytes and took about 328 ms to build once.

Of 40 missing files, eight were displaced by repeats, 15 ranked 9–32, 15 ranked lower and two had no indexed definitions. The [four-call read audit](results/related-audit-0.5.json) recovered files for **34/40**, exposed complete ranges for **17/40** and returned all exact lines for **10/40** within 8,192 bytes even with the final ranges supplied by the answer key. Its mixed outline reserves an inspection call, so it tests a different allocation from the table above.

On the 40 frozen questions, initial candidates covered all anchors for 23. Expanded navigation covered 37, including 19/22 multi-hop and 6/9 cross-module. Warm discovery median was 54.50 ms against 50 ms, with 86.85 ms p95. Total navigation p95 was 180.93 ms. These counts describe addresses available to the client. They do not measure answer precision or verified task completion. The [open pilot replay](results/stdio-0.5.json) reproduced all eight earlier request sequences with unchanged items and complete source coverage. No new timed edit trial was run after the machine gate failed.

## The 51 same-file misses

The [0.4 replay](results/real-0.4.json) retained the exact 0.3 discovery digest. In a single 400-question run, warm discovery p95 was 74.42 ms, first discovery was 232.01 ms and outline p95 rose from 1.56 to 3.73 ms. At the original limits of 8 results for discovery, 32 for outline and 8,192 bytes combined, the outline exposed every required range in **185/225** cases, up from **134/225**. It preserved every previously reachable required line. The remaining 40 cases lack at least one required file. Compared with the historical single-response baseline, 208 protected lines are still unreachable in 16 cases.

The [per-case trace](results/outline-trace.json) uses hashed IDs, with no source or prompts. We captured 0.3 before editing and verified the reconstructed page against each of the 225 scored responses, allowing for random session IDs. For alternative reference sets, classify the smallest remaining gap among groups with all files present. The same historical workload informed the changes, so this is regression evidence.

| Root cause | Cases | Change |
| --- | ---: | --- |
| Decorators start before the indexed declaration | 25 | Derive context from Python syntax and retain declaration coordinates for reverse resolution. |
| Module setup, imports or assignments outside definitions | 12 | Expose bounded runs of adjacent module statements. |
| Indexed target fell beyond the byte or item limit | 6 | Prefer local helper calls up to two hops, matching names and nearby definitions. Keep alternatives pageable. |
| Both module setup and a paged target | 1 | Combine both changes. |
| Only blank separators absent | 7 | Permit contiguous reads of nearby selected declarations. Report these separately from code gains. |

### Source delivery

The evaluator selected exact subranges using the answer key **after** retrieval. It independently compared all 99 ranges against Git. The [full outline](results/inspect-full.json) left enough space in 4/51 cases. [Compact rows](results/inspect-compact.json) reduced median address bytes from 8,050 to 5,133. [Strict stdio replay](results/inspect-strict.json) confirmed 50/51 complete reads under 8,192 structured bytes. The remaining request would cost 12,390 bytes in this workflow. These results measure whether a client can read known targets. They do not establish which ranges Codex would select or final answer precision.

Reproduce with the private inputs described below. The first command emits both the current benchmark and the trace. The remaining commands use the saved case IDs.

```sh
experimental/run -m experimental.outline_trace ../Nexa_Code/artifacts
experimental/run -m experimental.inspect_audit ../Nexa_Code/artifacts experimental/results/outline-trace.json
experimental/run -m experimental.inspect_audit ../Nexa_Code/artifacts experimental/results/outline-trace.json --compact
experimental/run -m experimental.inspect_audit ../Nexa_Code/artifacts experimental/results/outline-trace.json --compact --strict
```

### Fresh edit trials

The [0.4 rerun](results/trial-0.4.json) used the same nine-session order, task, fixture commit and limits as the original pilot. Every edit passed both checks. The independent cache check ran separately after the timed verifier.

| Discovery | Previous pass count | New pass count | Previous median | New median |
| --- | ---: | ---: | ---: | ---: |
| Local tools | 3/3 | 3/3 | 22.21 s | 21.44 s |
| Interactive only | 2/3 | 3/3 | 33.27 s | 31.78 s |
| Interactive with local fallback allowed | 3/3 | 3/3 | 33.51 s | 41.50 s |

All six navigation sessions used mentions. One also used the outline. No hybrid participant needed local discovery. The sample covers one maintenance task, and the updated instructions explained the new tools. The 0.4.1 compact format and omission positions were tested separately. The edit trials do not isolate an outline effect or demonstrate a speed advantage.

## Release checks

```sh
experimental/run -m experimental.qualify ../Nexa_Code/artifacts
experimental/run -m experimental.related_audit ../Nexa_Code/artifacts
experimental/run -m experimental.passage_replay ../Nexa_Code/artifacts
experimental/run -m experimental.production
```

Run serially on a prepared private index. Qualification verifies the runtime, frozen inputs, Git previews, range bounds, scope, ordered results and total bytes. Two stdio processes replay 400 questions with different hash seeds. Ten new processes time the same ten fixed questions, one per launch. These are process starts with ordinary OS file caching. Launch time starts at Python process creation. It excludes the client and model.

For 0.6, the replay separately checks the original first-page digest. It runs two fresh processes through compact discovery, compact passage lookup, the guide and a reserved inspection. The selected reads in this mechanical replay are the passage list or a short window around the first preview when no passage was available. The full workflow includes the cost of the slower lookup. `navigation` counts reachable ranges. `inspected` counts only returned Git-checked source. Neither score measures decision quality.

The 40-case missing-file audit uses the same discovery, passage lookup and guide. Only its final inspection uses reference labels to select exact lines. It checks returned bytes against Git. It is a capacity diagnostic. The independent decision workflow instead uses `experimental.decisions` to show participants questions and numbered candidate menus. Participants select their own reads, submit answers and cite only ranges they received. `experimental.decision_review` validates those citations and binds independent marks to frozen packets. Keep all prompts, menus, source, submissions and review files private.

The production command checks the recorded reports against the current server, client and fixture verifier source identities. It does not run the participants again. The earlier machine-only qualification exits 1 for a failed machine check and 2 for pending independent review after machine checks pass. No automated run authorizes promotion. The frozen 40-case report gives aggregate anchor coverage only. The baseline returned excerpts, while navigation returns candidate ranges. Relevance, completeness, exception review and a repeated controlled comparison on the current build remain separate.

## Earlier measurements

The historical replay uses the pinned Nexa_Compute revision `c5f2c31f70b754d02bdd2b0e257477e90018c90e`. It includes 400 questions, of which 100 are adversarial and 225 have required line groups. All initial searches use only the question and the same repo and revision, with eight candidates and 4,096 bytes. The process starts cold after MCP initialization. Each pass then has 399 new warm discoveries. Scoring checks the cited previews against Git separately.

| Experiment | Cold first call | Warm p95 | Evidence |
| --- | --- | --- | --- |
| [Interactive 0.1](results/real-0.1.json) | 718 / 306 ms | 113.01 / 107.17 ms | 111/225 complete sets reachable in initial spans |
| [Interactive 0.2](results/real-0.2.json) | 242 / 256 ms | 72.78 / 74.23 ms | 111/225, 3,200 previews checked, identical ordered results across seeds |
| [Interactive 0.3](results/real-0.3.json) | 236 ms | 75.46 ms | Same first-page digest as 0.2 in one pass. With one outline, 134/225 complete sets reachable. |

The 0.3 replay added one outline of up to 32 other definitions across the returned files. Both replies shared 8,192 bytes. This made 23 additional complete sets reachable and reduced missing prior reference lines from 613 to 343 across 47 cases. The second call took 0.99 ms median and 1.56 ms p95. This is availability of locations. No credit is implied for actually reading or understanding them, and full follow-up inspection may require more budget.

0.2 reuses the bounded 0.5.7 verified source and parse caches, walks each cached syntax tree once for calls and defers reverse lookup initialization. The first page included every required file in 185 cases. It lacked 613 previously covered lines across 68 cases. A candidate span only indicates what could be read. The separate [compatibility run](results/compatibility-0.5.7.json) checked the original 0.5.7 server. Its zero-loss result applies only to that original implementation.

On the [open question pilot](results/pilot.json), one agent using interactive discovery obtained all required lines on 8/8 questions, including 6/6 cross-module. The single 0.5.7 response achieved 1/8. Each task allowed 8,192 bytes. The [0.3 stdio replay](results/stdio-0.3.json) reproduced the 22 choices. This small open exercise does not establish held-out precision. The [synthetic capacity check](results/scale.json) used repeated Python modules with explicit symbol queries. It cannot predict natural-language performance on one million distinct lines.

## Controlled maintenance trial

[One isolated policy edit](results/trial.json) ran in nine fresh sessions using a fixed order, identical source, task and verifier. Timings are participant-reported medians in seconds, measured from the first tool command. They include launching the navigation client when used. Conventional output bytes were self-reported. Local fallback byte totals in the hybrid arm were not independently verified.

| Discovery workflow | First useful evidence | Original verifier | Passed both checks |
| --- | ---: | ---: | ---: |
| Local tools | 2.62 s | 22.21 s | 3/3 |
| Interactive 0.1 only | 4.57 s | 33.27 s | 2/3 |
| Interactive 0.1 plus local fallback | 4.84 s | 33.51 s | 3/3 |

All nine passed the original verifier. One exclusive trial missed the separate in-memory membership key. The [additional challenge](check_policy.py) reused a process across policies at one SHA and exposed the stale result. It was added after observing trial 3B and applied separately to every fixture. Timings end at the original verifier. The task was small, participants could use blind edits, and the navigation client ran via terminal. These measurements do not establish a general speedup. The subsequent mentions operation found both keys when following the existing field. Fresh end-to-end trials of that change are still required.

## Benchmark storage

Use a single prepared index and its matching navigation projections for
read-only comparisons at a fixed commit and policy. Keep the original paths
and verify the saved input digests before and after testing. Use a separate
scratch copy for any candidate allowed to mutate the index. Never point
fixture builds at a release or change a frozen input to satisfy a check.

New scale scratch and edit trials use the private local directory
`~/.local/share/nexa-code/benchmarks/active/` by default. Run
`experimental/run -m experimental.trial prepare` to allocate a trial.
The directory is printed to stderr. Keep it until all worktrees are reviewed.
An explicit fresh `prepare DIR` still works. Scale scratch is temporary.

The launcher rejects historical `.local-benchmark-runs` index paths and
checks explicit index overrides and their SQLite sidecars for placeholders.
On macOS it disables file materialization for the process and children.
Use the launcher for development commands, including local verification
scripts. This policy does not change the installed MCP, Finder or unrelated
processes. Stage a compatible resident input separately if a check fails.
Never recursively copy the archive to prepare a run.

Admission allows 1 GiB for a fixture above a 10 GiB free-space reserve.
Within active storage, allocated files plus the fixture must also fit the
6 GiB budget. The overrides `NEXA_BENCHMARK_FREE_GIB` and
`NEXA_BENCHMARK_LIMIT_GIB` take positive whole GiB. An explicit directory
outside active storage gets the free-space check only. These are startup
checks. Run one job at a time.

## Reproduce the checks

```sh
experimental/run -m experimental.real ../Nexa_Code/artifacts
experimental/run -m experimental.scale
```

The real benchmark requires the private frozen archive and registered checkout. It starts separate stdio processes and sleeps between searches. The scorer checks input digests, uses the rubric only outside the server, and writes aggregate JSON to stdout. A second argument of 1 requests a single pass.

For the open pilot, freeze inputs into an empty private directory with `experimental.freeze ARCHIVE/context-quality/development DIR`. Run `experimental.control DIR` and use `experimental.pilot DIR/tasks.json DIR/interactive.jsonl` with a fresh participant. Keep the rubric isolated. Use `experimental.score DIR` and `experimental.replay DIR` for offline grading and protocol replay. Invoke these modules with `experimental/run -m`. For an isolated edit trial, use `experimental.trial prepare DIR` once, then `experimental.trial navigate FIXTURE` in groups B and C. Run `experimental.trial verify FIXTURE` and `experimental.check_policy FIXTURE` independently. Keep task fixtures separate from the product.

The local pilot does not deploy or authorize production changes. Repeat on additional tasks and repositories before making broader performance claims. Current structural coverage focuses on Python. Other eligible text is searchable with `text=true`. Native call resolution, background preparation and cross-process sessions remain outside this pilot.

### Directed reads (dev18 experiment)

Start a code-only investigation with `discover`, `read="seed"`, `context=[]`, a
question and `max_bytes` (at least 5360). Set the workspace or explicit pin on
this first call. Omit the separate page budget and reserve. One response
contains the exact source windows that ordinary compact discovery and
inspection would have selected, plus any optional suggestion addresses.
Internal previews never leave the service. Each source row contains path,
first line, last line and text. The session charges the full structured reply.

Read through the effect of the guard. For a regression question check the
input, the call and the assertion. When something is missing, state that
specific gap before the next call. Reuse the session with a new `question`
and one of these `read` values.

| Read | Use | Arguments |
| --- | --- | --- |
| `before`, `after` | The relevant block is clipped | `at` selects an earlier excerpt |
| `find` | A referenced constant or other occurrence in the same file is missing | `at` and a case-sensitive single-line `literal` |
| `code` | A definition or implementation is missing | Optional one-element `symbols` for an exact name, optional `at` to prefer the same file |
| `test` | A regression case or assertion is missing | Optional one-element `symbols` for a lexical caller lead |

Number directed excerpts from zero in the order returned across the session.
Ordinary inspection of a suggestion is separate from this numbering.
Searches return one unread excerpt by default, with a maximum of three via
`limit`. An empty result means no unread match fit. A test that mentions a
method is a lead. Verify the object, invocation and effect before citing it.
Stop as soon as the decision is supported or report exactly what remains
unknown. Cite only source you have read. Distinguish an inspected regression
from a test you ran.

The optional client in `experimental.directed_reads` records each question
or stop decision before acting. It renders numbered lines and checks citation
boundaries against one returned excerpt. It does not judge relevance.

### Agent-directed inspection (dev17 candidate)

When you plan to inspect the whole compact discovery page immediately, use
`addresses_only=true` with `compact=true`. The service first fits the same
page and any context into the discovery budget, then drops the preview
column. Refer to the returned column names. The anchor line, range and
match are unchanged. Follow a continuation with the same option. Keep
ordinary previews when deciding which references to open.

Use the same session for compact `inspect` with `expand="suggest"` and the
full list of discovery handles in order. This preserves the earlier source
packing limit on this call. The saved bytes are available for suggestion
metadata and another read. All replies count toward the session cap.

Identify the condition, effect, binding or assertion still needed. If the
evidence already answers the question, stop. If only a test assertion is
visible, verify the actual input and failing operation before using that
test to support the claim. An adjacent prefix of the same test can supply
the missing setup. Choose a relevant range and send its request in another
compact inspect. Check omissions and exact returned ranges. Report a gap
when the right lead is absent. Suggestions are never citations.

The client helpers in `experimental.flow_reads` build the initial window,
identify possible missing test setup and record a specific read or stop
decision with `gap_request`. The caller provides a local recorder. No server
telemetry or background follow-up is enabled.

### Path planning (dev16 experiment)

Start with compact `inspect` and `expand="suggest"` when you want to decide
which additional code to read. This keeps the connected response and adds
up to two optional addresses in `suggestions`. Each includes a file, name,
reason (`match`), input index and a `request` object. A suggestion is a lead.
If one addresses the missing step, pass its request in `refs` in another
compact `inspect` on the same session. Each offered range should fit as a
single next read at the remaining session budget. The two together may
exceed it. If no further call is available, no suggestions are offered.

Use compact `inspect` with `expand="planned"` to automatically look for a missing Python
implementation between two candidates, a called function cut short by the
preview, or a deferred test. The opt-in mode uses the same discovery handles,
session scope, Git pin, v4 projection and response budget as `connected`.
Keep `expand="connected"` for the dev15 behavior.

The server reserves all requested and connected reads first. It builds a
bidirectional map of call sites across scoped candidates using the existing
statement index. A call name has to be unique within the shortlist. A
candidate between two inspected definitions must have an incoming and an
outgoing edge to distinct endpoints. Two visible same-file callers can also
point at a short shared helper. On test questions the planner can nominate a
test independently of a call edge. The response labels that lead
`test_candidate`. Its input index identifies the query seed when no call
was found.

The planner compares contiguous unread ranges before adding at most two
excerpts. If a range overflows it can try a shorter one around the matching
statement. It never overwrites a requested range. If explicit reads were
omitted there is no automatic expansion. Check the omissions before relying
on the result.

These links are search leads. A matching name can refer to different
receivers, and the call site can be outside the text already shown. Check
the binding and assertion before making a behavioral claim. The planner
cannot recover code outside the candidate set or guarantee that a test
exercised the requested path.

### Connected Python evidence (dev15 candidate)

Choose compact `inspect` with `expand="connected"` after a compact
natural-language discovery when the missing detail is a condition, a short
helper or the test of a decision. Keep the same session and pass distinct
references. For example, ask “What range does the importer accept for a
batch, and what happens outside that range?” Check both the comparison and
the value assigned to the limit. Read a missing caller or assertion
explicitly before relying on it.

The server preserves the requested excerpts and the `recover` leads. When
all requested reads fit, it can append up to two nonoverlapping excerpts
within the remaining budget. It checks short called bodies, delegated
returns, matching module bounds and guard or assertion blocks. An already
visible match can win, leaving space unused. A returned lead is a candidate.
A shared name cannot establish runtime dispatch or prove a test ran.
A missing lead does not rule out a dependency.

Dev15 keeps that ordering. When the dev14 connected pass adds nothing,
the remaining space can fund a second check of the same shortlist. No
additional call, new index format or larger byte limit is required.

- From a visible call, look for a guard and its consequence, an exception
  handler and its first effect, a binding followed by a subscript write, or
  a module constant and its consumer. A called class may lead to a
  matching `__post_init__` in the same file.
- From a visible operation, look for an assertion on its result. In the
  opposite direction, use terms shared by the test's assertion and a
  binding returned by the implementation.
- Check these excerpts as leads. The search uses names unique within the
  shortlist. Dynamic dispatch, branches, rebinding and aliases can still
  change what runs. The handler and subscript checks handle only simple
  single-line forms in the pinned source.

The fallback uses the first two inputs as anchors and follows calls from
the first input. Inspect the most relevant caller first. A missing owner
still requires another discovery page or a targeted source read. For a
focused check run `experimental/run -m unittest experimental.tests.test_structural experimental.tests.test_connected`.

Run the usual `experimental.prepare` step for each pinned snapshot with the
candidate runtime. The v4 navigation database stores Python statement
ranges, names, calls and enclosing branches from indexed text. It lives
beside v3 and costs extra disk and preparation time. This pass reads only
the shortlisted Python definitions up to 512 lines long. The existing
discovery, pagination and explicit read routes remain available for other
files and larger definitions.

### Global candidate discovery (dev13 candidate)

Start with compact natural-language discovery. The initial previews stay
stable. When more candidates are needed, reuse the same session, question
and compact mode with the returned `next_offset`. The server searches
implementations and requested tests separately across the pinned scope.
It combines query coverage with indexed callers and linked definitions.
The continuation retains the deferred results and can go beyond the
original 32 lexical matches within the session's call and byte limits.
On continuation, a filename with an exact topic and a second match through
initials or an inflected word can move forward. Page one stays fixed.

Compact `inspect` with `expand="flow"` on at least three initial references
can also fill unused space from this search after the requested reads and
earlier expansions. `global_test` and `global_implementation` are lexical
leads. Check the actual binding and assertion. For decorators and module
setup, use `follow` with `direction="outline"` on the relevant file.
Explicit symbols, text and plain inspection keep their original routes.

If competing definitions or tests leave an important outcome unclear,
choose `expand="recover"` instead of `"flow"` on that first compact
inspection. This includes the flow reads and uses any remaining space
for a bounded search of deferred Python definitions. It checks for
matching calls, values shared with assertions, and test inputs. It
can add context without finding the answer. Both modes keep the session
byte cap. A paginated candidate counts as evidence only once its source
has been read and verified.

For questions asking about tests, recovery can follow one more link from
the initial four supplemental excerpts. It can append up to two short
`linked_implementation` or `linked_test` excerpts. It checks a tested
exception against the called definition, looks for a context manager
shared by a patched call and a later effect, or pairs a typed field default
with a matching test assertion. These are leads. Check that the assertion
exercises the intended input and that the guard covers the failure in
question. A tight byte budget can return only part of the pair.

### Finding companion definitions (dev12 candidate)

Start with compact natural-language discovery. When a question needs both
implementation and test evidence, inspect the strongest candidates together
with `expand="flow"`. For three or more distinct references from the same
initial page, the server can revisit deferred definitions and follow clues in
Python source. This uses the remaining space after the dev11 reads, within
the same four supplemental excerpts of at most twelve lines each.

Examples include a test's parameter table, an imported flag, a diagnostic
matched to a raise, or a called method that updates a field the test checks.
These excerpts are marked `lexical_candidates_only`. Check the actual caller,
assertion and receiver before drawing conclusions. No additional reference is
issued for deferred candidates. If the budget runs out, narrow the inspection
or ask for the missing definition separately.

### Recovering clipped evidence (dev11 candidate)

Compact `inspect` with `expand="flow"` first keeps the requested reads and
ordinary expansions. If any of the four supplemental slots and byte budget
remain, it checks for additional Python leads.

- `guard` can restore a clipped early return or raise when a condition checks
  an identifier matching multiple question terms already seen in the read.
- `guard_input` can restore a nearby assignment from a call when a read
  starts with a condition on its result. `exception` can complete an error
  branch directly after a clipped success return.
- `method_name` can follow an explicit keyword in a visible call to a unique
  in-scope method on an imported class. Its signature must accept the named
  keyword. The receiver still needs verification.
- `test_example` can identify one sibling test in the same file with a
  matching multi-digit number and topic on one line. Check the assertion.

These are bounded navigation hints. They leave the discovery page, ranking,
pagination and explicit ranges unchanged. For missing evidence, use a focused
inspection, follow the call or resume discovery at the returned offset.

### Focused discovery and inspection (dev10)

When a compact natural-language search has eight or more competing definitions,
the first three leads stay in order. A later candidate needs more evidence
to earn a first-page read. Examples include an indexed link, several matching
name terms or a concentrated match in the implementation. A match in a long
function in an unrelated file carries less weight. The first implementation
remains available even when tests lead. Large enclosing definitions follow
the nested matches. Resume with the same question and `next_offset` to read
deferred candidates.

With `expand="flow"` and three or more refs, the server checks optional
excerpts for question terms. Short continuations and nearby returns, raises
and assertions can still qualify without repeating the question. Long prefixes
must add information beyond the requested source. The server marks skipped
expansions as truncated. Explicit inspection ranges retain priority. For a
critical guard, request the missing range directly or inspect one or two
selected definitions with flow expansion. A short page cannot prove absence.

### Compact discovery (dev9)

For a natural-language question with several competing definitions, the first
compact page can return fewer than eight previews. The server keeps the two
leading inspection seeds, favors strong matches in the implementation and
uses up to two places for linked Python definitions. Links come from the
same indexed commit and scope. Several references to the same target in one
definition count once. A test-only result keeps the existing flow inspection
route. Explicit symbols, literal lock pins, text search and noncompact pages
keep their original search behavior.

Inspect likely results immediately. If the needed definition is missing,
repeat discovery with the same session, question and compact mode using the
returned `next_offset`. The remaining lexical alternatives are still available.
A linked definition is a candidate. Inspect the caller and binding before
making a claim about runtime behavior.

### Preserve inspection windows and fill gaps (dev8 candidate)

Use whole definitions for a focused read. When several plausible candidates compete, keep the original windows and pass `expand="flow"` to compact `inspect` on the first page. Check that the server advertises this option. Python clients with a structured result from compact discovery can call

```python
from experimental.flow_reads import window_request

request = window_request(discovery, radius=14)
if request:
    source = call("inspect", **request)
```

The input order still maps to `items`. Discovery and inspection share one session budget. Set `budget` on inspection if a later call needs space. Expansion runs only after every requested read fits, with distinct refs and at least 512 bytes to spare. It can extend two clipped definitions in the leading files. For a clipped operation it can add callers or operations on the same call line. For a test-only page it can seek one possible implementation per leading test. The first two inputs get priority. With room left, one later clipped input can supply an additional link. For Python functions this can be a local helper whose return value feeds a condition. For test-only results it can be a method called by a later test. Check the binding and call site before drawing conclusions.

For a literal package version, ask a direct question such as “Which version of my-lib is pinned in requirements.lock?” Discovery searches indexed requirements locks for exact package names and `==` lines, preserving scope and the selected commit. Naming a lockfile narrows the search. A generic requirements lock question may return several files. Check which file the build uses. Use pinned Git for missing pins or other formats.

Read optional `expansion.items` separately. Each additional excerpt identifies its input index, match, target path, definition span and exact returned range. For links, `line` is in the originating file. The limit is four supplemental excerpts of up to 12 contiguous lines each. Shorter continuations get first claim on the remaining bytes, followed by prefixes and links. Caller excerpts stay centered on the call. For other long excerpts the server looks for a condition, assertion, error or return matching the question within the first 64 lines of the gap (last 32 for a prefix). Receiver method excerpts can also center on a statement matching several question terms. Without a match the server keeps the near edge. If `truncated` is set, compare the returned range to `span`. Inspect the original ref for a wider range or use `follow` for a linked ref. A missing expansion or empty list cannot establish completeness. These are lexical leads. Verify bindings before inferring behavior.

### Follow Python behavior across definitions

When a preview stops before an effect, try compact inspection of the whole definition first. If the caller controls the effect or discovery found tests alone, use the optional candidate page.

```json
{"session":"<session>","direction":"flow","refs":["<whole ref>"],"compact":true,"limit":4,"budget":1100}
```

Send this to `follow`. Compact rows contain input index, match, call line, enclosing caller for a sibling, target path, target ref, start, end and name. The line belongs to the input file. The range belongs to the target. Use the returned ref in `inspect`. Resume with the same inputs and `next_offset` as `offset`. Honor the session reserve. A small result may omit other relevant paths.

`caller` and `sibling` locate bare calls in the same file and operations sharing their enclosing definition. `local` and `import` match call spellings. `method_name` suggests a single in-scope implementation when receiver vocabulary and an imported class name agree. These are lexical candidates only. Shadowing, decorators, aliasing, nested definitions and dynamic dispatch can mislead them. No row proves execution, relative order or test coverage. Inspect the source and use static binding checks where available. Use guide or related for broader alternatives. All prior follow directions and exact inspection requests remain available.

Python MCP clients can opt into [flow_reads.py](flow_reads.py) for compact discovery pages. Use the same session, leave at least 1,100 bytes beyond the inspection reserve for the optional call, and retain the ordered pairs to interpret returned rows and omissions.

```python
request = flow_request(question, discovery)
page = call("follow", **request) if request else None
ordered = inspect_order(discovery, page)
if ordered:
    source = call("inspect", session=discovery["session"],
                  refs=[ref for path, ref in ordered], compact=True)
```

The helper assumes a client returning structured content and a server advertising flow. For large functions or omitted refs choose explicit ranges. Literal package pins are a separate agent-side Git lookup at the same SHA within the authorized scope.
