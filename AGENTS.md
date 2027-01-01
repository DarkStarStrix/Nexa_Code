# Working with Nexa_Code

Use this workflow in a registered target repository. If the repository you are editing is unregistered, inspect its checkout directly. A search of the default repository cannot establish facts about another checkout.

## Frame one decision

Ask “In [workflow], when [condition] happens, what does [owner] do, what changes downstream, and what verifies it?” Start with the smallest part still unknown. Check the returned SHA against the intended worktree. Inspect dirty changes separately.

For a consequential decision, try to disprove the proposed answer once. For example, if the newest checkpoint is corrupt, trace selection through the actual restore and check the assertion for the older checkpoint. A save receipt alone cannot establish recovery. Stop when the evidence covers the effect and relevant failure path. State any remaining gap and distinguish an inspected test from an executed one.

For evaluations, keep the original task fixed. Compare broad, workflow-specific and condition-plus-effect wording at the same SHA and budget. Keep answers, target lines and grading keys out of discovery. Record wrong confident conclusions separately from explicit gaps. Count time and calls through the verified decision, including Git fallback.

## Start with focused investigation

On 0.6.3, use the [agent workflow](docs/focused-workflow.md#working-across-worktrees). Resolve the intended checkout once per decision. When a branch moves, start a fresh session for its new HEAD. An old session stays pinned. A partial response with only `deferred_source` needs a targeted read if the evidence is incomplete. A `resume` token indicates pending work. Avoid launching duplicate refreshes.

If the server offers `investigate`, follow the [focused workflow](docs/focused-workflow.md). Start with the absolute registered `workspace`, your question and `context=[]`. On natural-language discovery use `initial_files=1` for a clear owner and `declarations="python"` for Python. Omit the file limit when several implementations compete. Read known locations directly. Check the returned repo, SHA and scope.

Cover early returns and error branches within the requested scope. Trace any decisive stored field to its assignment and positional argument to its parameter. Verify the launcher and selected package before claiming two signatures conflict. If runtime identity is unavailable, separate what the local code does from what remains unknown.

Before another call, name one missing fact. Select deferred refs together with compact `inspect`, use a single `investigate` continuation for known ranges or ask for a specific relationship. Keep the same session. Only follow `resume` if issued. Preserve necessary setup, bindings, effects and exceptions even if that takes more than the suggested 6 KiB.

For a draft with invalid citations or unresolved outcomes, reconstruct the required facts once from already opened lines. Never retry a hard stop. If package selection is uncertain, verify the launcher and actual imports or leave the runtime claim unresolved. [Use the bounded recheck](docs/focused-workflow.md#recheck-a-blocked-answer-once).

For a consequential decision, check the adverse path and use `check_decision` on uncertain citations. Keep approved intent from `recall`, observations from `evidence` and implementation claims distinct. Use `review_change` for committed comparisons. Stop when you can support the requested decision or name the remaining gap. Run relevant tests separately.

## Browse candidates or use the stable fallback

- For a known Python definition use `investigate` with the full dotted name in `symbols`. For test relationships inspect the binding and assertion. Run tests separately. If only the legacy reader is available, use `nexa_code.read_evidence`.
- For an unfamiliar feature or behavior, start with `nexa_code_interactive.discover`. Name the caller, condition and observable outcome. Ask one engineering question at a time.
- Supply the registered `repo` and absolute active `workspace`. Compare the returned SHA with the intended revision. An explicit full `sha` pins a historical revision. Inspect uncommitted changes locally.
- If the interactive tools are absent, use the reader and direct inspection. If the snapshot is missing, check the index for that commit. Never substitute a different branch silently.

## Check consequential decisions on 0.6.1

Start with `discover` using `read="seed"` and `context=[]` for code. The server defaults to 16 KiB. Ask for missing evidence in the same session. For a consequential answer, call `check_decision` with the session alone, then submit a [draft against its packet](experimental/CHECKED_DECISIONS.md). Keep necessary bindings and exceptions. Report gaps and independently assess whether the cited statements support the conclusion. The checker validates references and selected contradictions. It does not run tests.

## Spend the budget on source

1. For a smaller candidate-first investigation, start with `compact=true`, `limit=8`, `budget=2800`, `reserve_bytes=2560` and `max_bytes=8192`. The default session allows four calls. Reserve at least one for inspection.
2. Reuse the returned `session` and exact handles. If the caller and implementation are clear, use `inspect` immediately. Otherwise use `follow` with `direction="guide"` for alternatives, `outline` for definitions and imports, or `related` for missing files.
3. Keep the path and reference mapping. Compact inspect rows point back to the zero-based input position. Narrow large reads to inclusive ranges. Check omitted indices and truncation before using a partial result.
4. Use a new discovery pinned to the same SHA when changing scope. If the source remains unclear, inspect the specific files directly and continue. Keep retrieval proportional to the decision.

## When the context tools are available

Check the advertised schema before using [adaptive discovery](experimental/CONTEXT.md#route-an-engineering-question-on-the-first-page). Choose only what the decision requires. Use `context=[]` for code alone, `["recall"]` for a documented contract, `["evidence"]` for a recorded result, or both when needed. Omit the field for automatic routing. Use `connect` at an inspected call line for an unresolved binding. Combine only the missing facts in decision mode. Stop once the evidence supports the change. Flag contradictions and missing verification.

Use explicit `recall(memory=true)` only when local passages leave terminology or rationale unclear and the topic is approved for local memory. Check the returned Git passages. Treat historical guidance and measured outcomes separately from current behavior.

## Check the connection across files

When a project maintains a file inventory, filter it locally at the selected commit. For example, in Nexa_Compute run the following from the target checkout, using the SHA returned by discovery.

```sh
git show "${sha}:agents/index/REPO_FILES.txt" | grep -Ei 'checkpoint|resume|restore'
```

Use `agents/index/REPO_INDEX.md` for entrypoints when available. These maps can omit paths. Use a relevant directory as `scope` when both ends live there. Try filenames in a focused query when several implementations compete. Search configuration and runtime separately when the scope would exclude one of them.

- **HTTP or adapter behavior** — Read the default constructor or factory binding, the implementation branch and the caller's error mapping. Check whether an injected dependency can change the answer.
- **Configuration** — Trace the declared default through parsing, overrides and normalization to the consuming call. Check omitted, zero and explicit values separately when they differ.
- **Distributed calls** — Verify the client type, the argument passed to each implementation and the aggregation step. A matching method name alone is weak evidence.

Before editing, identify any contract still unsupported. Before answering, cite the lines that connect the caller to its dependency as well as the lines that implement the behavior. Report gaps explicitly. Verify the actual change with focused tests.

## Trace a dependency gap

If the experimental server advertises `connect` with `session`, use it for a specific missing Python call after discovery. Check the caller's path first. An archived copy may have the same name as the live implementation. If all candidates are copies, narrow discovery to the implementation directory at the same SHA. Pass the existing session, caller ref and call's starting line. Add `callee` when several calls share the line. Check the import or construction in `via` and inspect the implementation before inferring behavior. A definition without a static edge is a lead only. For ordinary source reads use `inspect`.

For a clear call, use `follow` with `direction="callees"` on its line. For several Python callers or an unresolved method, the optional local helper batches selected call sites without changing the MCP server. Use the same registry, index, workspace, SHA and scope as discovery. From this repository, substitute actual caller locations for the example paths.

```sh
experimental/run -m experimental.dependencies --repo "$repo" --workspace "$workspace" \
  --sha "$sha" --scope "$scope" app/run.py:22-26 app/worker.py:91
```

- Select the lines where calls start. The helper accepts up to 16 ranges. Each page returns at most 32 calls and defaults to 8,192 JSON bytes. Count every page against the investigation budget. Use `--depth 2` for automatic expansion of statically linked functions.
- Read `site` as path, line and zero-based byte column. Targets and candidates list path, first line, last line and name. Check `via` for imports and construction. For an unresolved method, check `receiver_line_hint` and `receiver_hint` against the declaration, factory and possible overrides. A type hint alone cannot establish dispatch.
- If `truncated` is true and more evidence matters, repeat the same command with `--cursor "$next_cursor"`. Keep the SHA, workspace, scope, ordered ranges, depth and any confirmation fixed. A call and its candidates travel together. Increase `--max-bytes` only if one call cannot fit.
- To explore a first-hop candidate at depth two, inspect the pinned caller, binding and candidate body first. Repeat the original depth-two command without a cursor and add `--confirm "$choice"`, using the entry in `choices` at the same index as the reviewed candidate. This starts a separate traversal of that function or method only. Keep the confirmation on subsequent pages. The parent remains unresolved in `agent_choice`. Cite the review evidence separately from static links inside the body.
- Check `no_call_indices` for zero-based inputs without a call and `ambiguous` for more than four matches. Narrow a broad scope or inspect the source directly. The map covers only the selected Python calls. Verify configuration, callbacks and runtime wiring separately.

## Maintaining this repository

The interactive implementation lives in `experimental/navigator/`. The root package is historical. Bootstrap and test using the [quick start](README.md#quick-start). Keep raw prompts, source reads, local indexes, credentials and participant records out of Git. Preserve frozen receipts. After runtime changes, stale results cannot qualify a new build.

Use the GitHub CLI for authorized releases. Verify the signed-in account with `gh api user --jq .login` and the destination with `gh repo view DarkStarStrix/Nexa_Code` before publishing. Tag the verified main commit as `interactive-vX.Y.Z`. Package the pinned runtime from a clean bootstrap, check the archive in a fresh directory, and publish it with its SHA-256 file. Keep developer tests in Git and private benchmark state outside the package.

## Trace an effect or a failure path

- For an exact version pin, use a fixed-string Git lookup at the selected SHA within the authorized scope. Keep conflicting lockfiles separate. Confirm which manifest the consumer installs.
- Prefer inspecting a focused whole definition to clipping an arbitrary window around a preview. Read from the guard through the mutation, failure handling and observable result. For a large definition, request explicit ranges and check omissions.
- If compact `inspect` advertises `expand="flow"`, keep the selected source ranges and add this option when a window cuts off an effect or discovery returns only tests. Inspect `items` first, then check `expansion.items` and its truncation flag. A missing expansion says nothing about whether more dependencies exist.
- When the live schema offers `follow(direction="flow")`, use it for missing Python callers, companion operations or implementations behind tests. Start with whole discovery refs, `compact=true`, `limit=4` and `budget=1100`. Keep space for inspection. The call line is in the input file. Inspect the enclosing caller and confirm execution order, receiver identity and the relevant assertion before drawing conclusions. Use `connect` or static callers to verify bindings.
- Check the success, negative and failed-lookup paths separately. A failed check may fall through to the same mutation as a genuine negative result. A test that calls a method does not establish which outcomes it asserts.

## Benchmarking

For retrieval changes, start with `experimental/run -m benchmarks plan`. The
[local suite](benchmarks/README.md) identifies reusable work and checks
historical evidence before independent decisions. Keep case keys and receipts
in private storage. Report reused timing separately from new measurements.

For decisions based on directed reads, use the [decision checklist](benchmarks/halo/decision.md).
Before saying an alternative bypasses a check, trace it with the earliest
prerequisite failing. Follow the value through its last validation or return.
Apply the JSON response format only inside the evaluation harness.
