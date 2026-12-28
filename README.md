<div align="center">

<img src="assets/brand/nexa-code-hero.png" alt="Nexa_Code — Find the code. Keep the context. A cyan bracket-N mark connects a highlighted source line to its committed origin." width="100%">

# Nexa_Code

**Find the implementation, follow its dependencies and read the exact committed lines.**

<img src="https://img.shields.io/badge/Stable-0.6.0-0C8E76" alt="Stable 0.6.0" />
<img src="https://img.shields.io/badge/Interface-MCP-1F6FEB" alt="MCP interface" />
<img src="https://img.shields.io/badge/Source-Committed%20Git-67E8D2" alt="Committed Git source" />
<img src="https://img.shields.io/badge/Qualification-Local%20pilot-45556C" alt="Local pilot passed" />

[Developer guide](docs/developer-workflow.md) · [Markdown and Supermemory](docs/developer-workflow.md#how-markdown-and-supermemory-fit-together) · [Everyday index](#everyday-index) · [Pilot results](#results) · [How it works](#how-it-works) · [Quick start](#quick-start) · [Agent workflow](AGENTS.md) · [Measurement details](docs/interactive-0.6.md)

</div>

---

Nexa_Code helps developers and coding agents trace a change from its entry point to the code that determines the outcome. It searches locally and keeps each investigation on one Git commit, even if the worktree changes while you search.

**Use it before an edit** to find the implementation, its callers and the contract a change must preserve. **Use it during review** to show which lines support a decision and which behavior still needs a test.

**[Download dev18 with optional HALO analysis](https://github.com/DarkStarStrix/Nexa_Code/releases/tag/interactive-v0.6.1.dev18)** · [Install and compare](docs/dev18/README.md) · [Benchmark suite](benchmarks/README.md) · [dev7 fallback](docs/dev7/README.md)

Dev18 can return source on the first call and let the agent request specific missing evidence. At 16 KiB, replaying recorded follow-ups recovered all required lines for **55/60** questions versus **24/60** with fixed dev7 inspection. The first dev18 read alone covered **31/60**. The workflows had different amounts of agent guidance.

This is a prerelease. At 8 KiB three dev7 hits were lost. Direct citation precision fell short of 85% in the latest independent study. Stable remains 0.6.0.

[**From 0.5 to dev7 — the developer workflow**](docs/developer-workflow.md) follows a real checkpoint recovery question through code, design decisions and run records. It also covers debugging configuration, adding adapters, reviewing refactors and checking rollouts.

> **Try a cross-module question**
>
> *If I set the training step limit to zero, which value reaches the trainer?*
>
> 1. **`discover`** searches for the argument parser and training backend. Use compact previews and reserve bytes for reading source.
> 2. **`follow`** helps locate the resolver between them. If the project has a file inventory such as `agents/index/REPO_FILES.txt`, the agent can use it to find other configuration paths.
> 3. **`inspect`** returns Git-verified lines for the default, the override and the value passed to the trainer. Cite all three before changing the behavior.

The [agent workflow](AGENTS.md) covers worktree selection, source budgets and when to inspect the checkout directly.

## Adaptive context · 0.6.1.dev7

Ask a question about one decision. For example, if the latest checkpoint is corrupt, which earlier step can the trainer use?

- **Find and read** with `discover`, `inspect` and `follow`. Trace an effect past its guard and check the relevant test.
- **Check the connection** with `connect`. Resolve a selected call or report an uncertain binding.
- **Check the contract and prior results** with `recall` and `evidence`. Search reviewed Markdown and run records at the selected revision. Specify a project or opt into history when needed.

Dev7 starts document lookup while the cold code catalog opens. In a controlled delay test the previous build dropped the documents. Dev7 returned both under the same deadline. [See the paired timings and limitations](docs/dev7/README.md#results). The independent study below covers 0.6.0.

<a name="everyday-index"></a>

## Everyday index · 0.6.1.dev1

**Cold first-request p95 fell 80.3%** on a 296-snapshot index. The 400-case replay and 40-question holdout both reproduced the frozen 0.6.0 workflow results. Previously, adding other commits could change the scores of code already indexed for a specific commit.

| Same everyday index | Previous | 0.6.1.dev1 |
|---|---:|---:|
| Automated checks passed | 5/7 | **7/7** |
| Source bodies verified against Git | 429 | **431** |
| First request after initialization, p95 | 263.35 ms | **51.98 ms** |
| Process launch through first results, p95 | 374.50 ms | **158.31 ms** |
| Four-call workflow, first pass p95 | 270.60 ms | **187.64 ms** |

The indexer now prepares navigation after a successful refresh. Word frequencies and BM25 scores use only the selected commit. The [benchmark record](experimental/README.md#everyday-index-replay) covers the preparation cost, a small holdout latency increase and the limits of the replay. The [stable 0.6.0 release](https://github.com/DarkStarStrix/Nexa_Code/releases/tag/interactive-v0.6.0) retains the original independent engineering review.

<a name="results"></a>

## ◇ What changed in 0.6.0

On 40 frozen questions from one repository, the interactive workflow supported **18 more complete decisions** than the 0.5.7 reader. Both used the same commit and an 8,192-byte structured response budget per question.

| Reviewed outcome | 0.5.7 reader | 0.6.0 interactive | Percentage points | Relative increase |
|---|---:|---:|---:|---:|
| Complete decisions | 15/40 · 37.5% | **33/40 · 82.5%** | +45.0 | +120% |
| Complete multi-hop decisions | 2/22 · 9.1% | **15/22 · 68.2%** | +59.1 | +650% |
| Complete cross-module decisions | 0/9 · 0% | **3/9 · 33.3%** | +33.3 | Undefined from zero |
| Relevant evidence | 30/81 · 37.0% | **100/102 · 98.0%** | +61.0 | +164.7% |

The last row compares returned excerpts with agent-selected final citations. It measures the change in the **whole workflow**. Initial candidate precision was not measured by that row.

**Time to first candidates** was 48.28 ms median and 60.23 ms p95. The four-call workflow took 325.57 ms p95. In one repeated maintenance task, the median time to a verified edit fell from 14.130 s with local tools to 12.404 s with Nexa_Code first and local follow-up, a **12.2% reduction**.

**The main remaining gap is cross-module work.** Five of the six misses already had both files available. A separate investigation recovered the required lines for all six over multiple attempts. The independent score remains 3/9. See the [comparison and limitations](docs/interactive-0.6.md) and [aggregate counts](experimental/results/comparison-0.6.json).

<a name="how-it-works"></a>

## ⌕ How it works

1. **Pin the code.** The 0.5.7 indexer records committed source in local SQLite. Interactive discovery resolves the registered worktree HEAD or accepts a full SHA. Each session keeps that commit, policy and directory scope fixed.
2. **Find candidates.** Search names, modules and indexed text. Compact previews leave room for source reads. The strongest structural support is for Python.
3. **Trace the connection.** Follow imports, callers or nearby definitions. Check where a dependency is constructed and which defaults reach it.
4. **Read and verify.** Inspect exact lines by reference. Cite the lines that establish each claim. Test the change against the working tree, including local edits that Git snapshots omit.

| Need | Tool | What to use |
|---|---|---|
| Find a starting point | `discover` | A question, ranked previews and a session ID |
| Explore alternatives | `follow` | A guide, file outline, callers, callees or related files |
| Read the implementation | `inspect` | Selected references or inclusive line ranges |
| Resolve a Python binding (preview) | `connect` | A caller reference and call line, with static links and unresolved gaps |
| Check intended behavior (preview) | `recall` | Committed guidance from a prepared collection |
| Check a recorded outcome (preview) | `evidence` | A receipt with its backend, tested revision and limitations when available |
| Look up a known definition or check a test relationship | `read_evidence` | The separate 0.5.7 reader with optional symbol hints |

The interactive server uses local search and Git. No external inference provider is required. The MCP client controls what happens to returned source.

<a name="quick-start"></a>

## ↗ Quick start

Use Git and Python with SQLite FTS5. For a sparse checkout, include `experimental/` and `artifacts/retrieval-definition-context/source/`. The pilot used Python 3.14. Run these commands from the Nexa_Code repository root. The root Python package is historical. Bootstrap verifies the archived 0.5.7 dependency and the patched runtime separately. The [downloadable server](docs/dev7/README.md) already includes the verified runtime.

```sh
python3 -I -B experimental/bootstrap.py
experimental/run -m unittest discover -s experimental/tests
```

The stored pilot results belong to 0.6.0. The production check rejects them for a changed build. Replaying the original questions requires private inputs.

Register the repository you want to search in `~/.config/nexa-code/config.toml`. Preserve existing entries.

```toml
default_repo = "example"

[repositories.example]
path = "/absolute/path/to/your/repository"
```

Index the commit to prepare the startup catalog and commit-specific ranking data automatically. Existing users can reuse a matching index. Set the same `NEXA_CODE_CONFIG` and `NEXA_CODE_INDEX_PATH` in the shell and MCP client if you use custom paths.

```sh
rev=$(git -C /absolute/path/to/your/repository rev-parse HEAD)
experimental/run -m nexa_code.cli index example "$rev"
experimental/run -m experimental.lookup 'Where is training state restored?' --repo example --sha "$rev"
```

Interactive sessions require an indexed commit. Existing hooks keep their original launcher. See [preparing a commit](experimental/README.md#preparing-a-commit) for background refresh and how to prepare a previously indexed revision.

### Connect an MCP client

For Codex, add the missing entries to `~/.codex/config.toml`. Use an absolute path to the launcher and ensure `python3` is available to the client. Keep an existing 0.5.7 reader registration if you have one.

```toml
[mcp_servers.nexa_code_interactive]
command = "/absolute/path/to/Nexa_Code/experimental/run"
enabled_tools = ["discover", "follow", "inspect"]

[mcp_servers.nexa_code]
command = "/absolute/path/to/Nexa_Code/experimental/run"
args = ["-m", "nexa_code.cli", "serve"]
enabled_tools = ["read_evidence"]
```

### Six-tool preview

For adaptive context, [prepare the approved documents and receipts](experimental/CONTEXT.md#prepare-locally) for your indexed commit. Replace only the interactive block above with this one. Use the same absolute collection directory during preparation and serving.

```toml
[mcp_servers.nexa_code_interactive]
command = "/absolute/path/to/Nexa_Code/experimental/serve"
args = ["--root", "/absolute/path/to/context"]
enabled_tools = ["discover", "follow", "inspect", "connect", "recall", "evidence"]
```

This setup works offline. [Local Supermemory](experimental/CONTEXT.md#optional-local-supermemory-reranking) requires additional configuration and an explicit Recall request. For a new Git revision, prepare the matching collection before relying on context results.

### Verify your setup

Reload the client. Check for three interactive tools with the standard launcher or six with the preview. The preview supports `"context": ["recall"]` on initial discovery to include documentation. Start with a concrete decision.

```json
{
  "question": "When resuming training, which checkpoint is selected if the latest one is incomplete?",
  "repo": "example",
  "workspace": "/absolute/path/to/your/repository",
  "compact": true,
  "limit": 8,
  "budget": 2800,
  "reserve_bytes": 2560,
  "max_bytes": 8192
}
```

Pass the returned session and reference IDs to `follow` or `inspect`. See the [agent instructions](AGENTS.md) for cross-module checks and the [protocol examples](experimental/README.md#budgeting-for-source-reads) for complete argument shapes.

## ⊞ Explore the repository

| Purpose | Where to look |
|---|---|
| Interactive navigation | [Implementation](experimental/navigator/), [tests](experimental/tests/) and [local dependency workflow](AGENTS.md#trace-a-dependency-gap) |
| Reader and indexer | [Bootstrap source](artifacts/retrieval-definition-context/) and [0.5.7 patch](experimental/runtime-0.5.7.patch) |
| Evaluation | [Pilot results](experimental/results/), [frozen cases](artifacts/nexa-code-qualification-v4/evaluation/frozen/) and [earlier decisions](experimental/ITERATIONS.md) |
| Historical 0.5.4 package | [Source](nexa_code/), [tests](tests/) and [installation metadata](pyproject.toml) |
| Visuals | [Brand assets](docs/BRAND.md) and [historical charts](docs/VISUALS.md) |

### Recover an earlier experiment

The [archive snapshot](https://github.com/DarkStarStrix/Nexa_Code/tree/53e5b130811f73379099fbafeab018a33a01f727) preserves the original experiment source trees, launchers and scripts alongside their results. Reports, run logs, manifests and [fixture bundles](archive/git-fixture-bundles/) remain here. Paths in historical instructions and the [export manifest](archive/export-manifest.json) refer to that snapshot.

To inspect or reproduce an earlier experiment, use a separate checkout from a clone containing that commit. This keeps the current installation and any local work intact.

```sh
git worktree add --detach ../Nexa_Code-archive 53e5b130811f73379099fbafeab018a33a01f727
```

<details>
<summary><strong>Historical benchmarks and reproducibility</strong></summary>

The earlier fixed serving-runtime benchmark recorded 1,200 successful calls with unchanged answers. Repeated-pass median/p95/p99 were approximately 150/354/526 ms. The 150 development outputs matched the reviewed baseline: 92/311 relevant passages, 36/111 complete contexts, and 27/150 complete case passes. Those quality gates remained failed. These are historical measurements, not a benchmark of `0.5.6`.

Start with the [serving-runtime report](artifacts/nexa-code-production-benchmark-2026-11-17/REPORT.md), [pause checkpoint](artifacts/nexa-code-qualification-v8/CHECKPOINT.md), [retained candidate results](artifacts/nexa-code-qualification-v7/RESULTS.md), [frozen evaluation](artifacts/nexa-code-qualification-v4/evaluation/frozen/), and [inherited-failure audit](artifacts/nexa-code-qualification-v4/legacy-resolution-review.json). Later focused fixes do not supersede those broader qualification boundaries.

Historical records retain original absolute paths, source commits, hashes, and failed receipts. Source-backed replays require the separately registered repository at the recorded revision. Virtual environments, credential files, bytecode, and rebuildable SQLite indexes are excluded from the archive. Fixture repositories are preserved as Git bundles. No license or production qualification is implied by this archive.

</details>

---

<div align="center">

<img src="assets/brand/nexa-code-mark.png" alt="Nexa_Code bracket-N logo" width="64">

**Find the code. Keep the context.**<br>
Local source navigation · Git-backed citations · Interactive MCP

</div>
