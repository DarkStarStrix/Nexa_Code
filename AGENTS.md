# Working with Nexa_Code

Use this workflow in a registered target repository. If the repository you are editing is unregistered, inspect its checkout directly. A search of the default repository cannot establish facts about another checkout.

## Choose the shortest useful route

- For a known Python definition, call `nexa_code.read_evidence` with the qualified name in `symbols`. Use this reader for explicit test-relationship requests. Run tests separately.
- For an unfamiliar feature or behavior, start with `nexa_code_interactive.discover`. Name the caller, condition and observable outcome. Ask one engineering question at a time.
- Supply the registered `repo` and absolute active `workspace`. Compare the returned SHA with the intended revision. An explicit full `sha` pins a historical revision. Inspect uncommitted changes locally.
- If the interactive tools are absent, use the reader and direct inspection. If the snapshot is missing, check the index for that commit. Never substitute a different branch silently.

## Spend the budget on source

1. Start with `compact=true`, `limit=8`, `budget=2800`, `reserve_bytes=2560` and `max_bytes=8192`. The default session allows four calls. Reserve at least one for inspection.
2. Reuse the returned `session` and exact handles. If the caller and implementation are clear, use `inspect` immediately. Otherwise use `follow` with `direction="guide"` for alternatives, `outline` for definitions and imports, or `related` for missing files.
3. Keep the path and reference mapping. Compact inspect rows point back to the zero-based input position. Narrow large reads to inclusive ranges. Check omitted indices and truncation before using a partial result.
4. Use a new discovery pinned to the same SHA when changing scope. If the source remains unclear, inspect the specific files directly and continue. Keep retrieval proportional to the decision.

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

## Maintaining this repository

The interactive implementation lives in `experimental/navigator/`. The root package is historical. Bootstrap and test using the [quick start](README.md#quick-start). Keep raw prompts, source reads, local indexes, credentials and participant records out of Git. Preserve frozen receipts. After runtime changes, stale results cannot qualify a new build.
