<div align="center">

<img src="assets/brand/nexa-code-hero.png" alt="Nexa_Code — Find the code. Keep the context. A cyan bracket-N mark connects a highlighted source line to its committed origin." width="100%">

# Nexa_Code

**Code navigation for developers and coding agents.**

Ask about your codebase. Get relevant source, symbols, and commit-backed citations.<br>
Use that context to make the next change.

<img src="https://img.shields.io/badge/Workflow-Query%20%E2%86%92%20Inspect%20%E2%86%92%20Build-0C8E76" alt="Query, inspect, and build" />
<img src="https://img.shields.io/badge/Interface-read__evidence%20MCP-1F6FEB" alt="read_evidence MCP interface" />
<img src="https://img.shields.io/badge/Source-Committed%20Git-67E8D2" alt="Committed Git source" />
<img src="https://img.shields.io/badge/Status-Development-orange" alt="Development status" />

[Quick start](#quick-start) · [Query examples](#query-examples) · [Agent workflow](#agent-workflow) · [Evidence](#evidence) · [Brand assets](docs/BRAND.md)

</div>

---

## ⌕ Find your way through a growing codebase

Nexa_Code is a local source-retrieval MCP server. It searches registered, committed Git snapshots and returns bounded excerpts with file paths, line numbers, symbols, blob IDs, and the resolved commit.

- **Discover implementations** with a natural-language question, or anchor the search with exact Python symbols.
- **Follow the context** through relevant callers, helpers, and supported structural relationships. The `0.5.6` snapshot also retains schema defaults for statically bound, same-file dataclass projections.
- **Stay local.** Retrieval uses a local lexical and structural engine, with no external inference provider or code upload.
- **Keep the evidence attached.** Results identify the snapshot, server version, retrieval route, and evidence limits.

This private repository also preserves the development history: source snapshots, experiments, benchmarks, failed cases, and verification receipts.

> **Choose the right source.** The latest retained patch snapshot is **[0.5.6](artifacts/retrieval-definition-context/)**. The root [`nexa_code/`](nexa_code/) package is the historical **0.5.4** source. The quick start below installs the retained `0.5.6` snapshot. Focused verification is recorded; broader quality and performance qualification remain open.

<a name="quick-start"></a>

## ↗ Quick start

Requires **Python 3.11+** and **Git**. From this repository's root:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install ./artifacts/retrieval-definition-context/source
```

Create `~/.config/nexa-code/config.toml` with an absolute path to a local Git repository:

```toml
default_repo = "example"

[repositories.example]
path = "/absolute/path/to/your/repository"
```

Try a source query:

```sh
nexa-code query 'Which implementation restores training state?'
```

For an MCP client, use the absolute path to **`.venv/bin/nexa-code-mcp`** as the stdio server command. The server exposes one retrieval tool: **`read_evidence`**. Configuration can also be selected with `NEXA_CODE_CONFIG`.

A missing snapshot index is prepared internally; the first query may take longer. Keep following queries on the returned `sha` when investigating the same committed revision.

<details>
<summary><strong>Historical root package</strong></summary>

To reproduce the archived `0.5.4` root package in a separate environment, install with `python -m pip install -e .` from the repository root. Its original documentation is preserved in [serving-version-README.md](docs/serving-version-README.md). The `symbols` examples below target the retained `0.5.6` snapshot.

</details>

<a name="query-examples"></a>

## ⌘ One tool. A clear question.

Start with the behavior you need to understand:

```json
{
  "name": "read_evidence",
  "arguments": {
    "question": "Which implementation restores training state?"
  }
}
```

When you know a symbol, give retrieval a precise starting point. This example targets the registered Nexa_Compute codebase:

```json
{
  "name": "read_evidence",
  "arguments": {
    "repo": "nexa",
    "question": "What does LockedProtocol.acquisition_view hide from acquisition adapters?",
    "symbols": ["LockedProtocol.acquisition_view"]
  }
}
```

Only `question` is required. Add `repo` to select a registered repository, a full commit `sha` for a fixed snapshot, a repository-relative **directory** in `scope`, or `max_bytes` for the response budget. The default budget is 8,192 bytes; supported budgets range from 1,024 to 65,536 bytes. `symbols` accepts one to four distinct Python definition names.

<a name="agent-workflow"></a>

## → Query. Find. Build.

1. **Query first.** Find the relevant implementation before manually searching a large repository.
2. **Use the useful context.** Read the evidence and fill important gaps with a targeted query or direct file inspection, whichever is quicker.
3. **Make the change.** Inspect the actual checkout and its diff, edit the relevant code, and run appropriate verification.

Nexa_Code helps with navigation; perfect retrieval is not a prerequisite for continuing work. Uncommitted edits belong to the checkout and are outside the retrieved snapshot.

<a name="evidence"></a>

## ◇ Evidence you can inspect

For the acquisition-view example, the retained `0.5.6` receipt contains both the method and the original `Protocol` field declarations. Together they show which constructor arguments are omitted and what defaults apply.

- **[Patch and source snapshot](artifacts/retrieval-definition-context/)** — the focused change, complete package, and reproduction instructions.
- **[73-test verification log](artifacts/retrieval-definition-context/verification.log)** — the recorded passing fixture regression run.
- **[Installed MCP exchange](artifacts/retrieval-definition-context/installed-stdio-result.json)** — method plus schema retrieval, one-tool inventory, and a proof-abstention control.
- **[Committed-source replay](artifacts/retrieval-definition-context/replay-result.json)** — the retrieved passages and pinned source revision.

These records establish the tested cases. They do not establish general retrieval completeness or production readiness.

<details>
<summary><strong>Read the result at the right evidence level</strong></summary>

- `source_evidence` means relevant source passages were retrieved. It does not establish a complete answer or correct runtime behavior.
- `definition` identifies a source definition; inspect its context limits.
- `insufficient_evidence` means the requested evidence could not be established. It does not prove the implementation or behavior is absent.
- `budget_exceeded` means the required evidence could not fit the response budget.

Explicit test-proof requests use a separate strict relationship path. A retrieved test, a verified test relationship, and a test actually executed are different forms of evidence. Consult `runtime_verified`, `test_relationship_verified`, and `coverage_complete` where present.

The primary source-navigation path focuses on Python. Broad cross-language and documentation retrieval remain incomplete. Git verification establishes correspondence to the selected source snapshot; it does not establish semantic completeness.

</details>

## ⊞ Explore the repository

- **Retained patch:** [`artifacts/retrieval-definition-context/`](artifacts/retrieval-definition-context/) — `0.5.6` source and focused evidence.
- **Historical root:** [`nexa_code/`](nexa_code/) and [`tests/`](tests/) — the archived root implementation and tests.
- **Experiments:** [`artifacts/`](artifacts/) — candidates, benchmark inputs, results, and reports.
- **Earlier history:** [`history/legacy-worktree/`](history/legacy-worktree/) and [`verification/`](verification/) — previous source and migration records.
- **Visual library:** [brand assets](docs/BRAND.md) and [historical visuals](docs/VISUALS.md).
- **Archive provenance:** [`archive/export-manifest.json`](archive/export-manifest.json) and [`archive/git-fixture-bundles/`](archive/git-fixture-bundles/).

<details>
<summary><strong>Historical benchmarks and reproducibility</strong></summary>

The earlier fixed serving-runtime benchmark recorded 1,200 successful calls with unchanged answers. Repeated-pass median/p95/p99 were approximately 150/354/526 ms. The 150 development outputs matched the reviewed baseline: 92/311 relevant passages, 36/111 complete contexts, and 27/150 complete case passes. Those quality gates remained failed. These are historical measurements, not a benchmark of `0.5.6`.

Start with the [serving-runtime report](artifacts/nexa-code-production-benchmark-2026-11-17/REPORT.md), [pause checkpoint](artifacts/nexa-code-qualification-v8/CHECKPOINT.md), [retained candidate results](artifacts/nexa-code-qualification-v7/RESULTS.md), [frozen evaluation](artifacts/nexa-code-qualification-v4/evaluation/frozen/), and [inherited-failure audit](artifacts/nexa-code-qualification-v4/legacy-resolution-review.json). Later focused fixes do not supersede those broader qualification boundaries.

Historical records retain original absolute paths, source commits, hashes, and failed receipts. Source-backed replays require the separately registered repository at the recorded revision. Virtual environments, credential files, bytecode, and rebuildable SQLite indexes are excluded from the archive. Fixture repositories are preserved as Git bundles. No license or production qualification is implied by this private archive.

</details>

---

<div align="center">

<img src="assets/brand/nexa-code-mark.png" alt="Nexa_Code bracket-N logo" width="64">

**Find the code. Keep the context.**<br>
Local source navigation · Git-backed citations · One MCP tool

</div>
