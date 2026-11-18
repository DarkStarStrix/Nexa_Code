# Nexa_Code

Local code retrieval through one MCP tool: **`read_evidence`**. The server searches registered, committed Git snapshots and returns cited source or insufficient evidence. Source navigation and test-backed behavioral proof have separate contracts.

This private repository preserves the serving source, historical candidates, visuals, frozen benchmarks, raw results and verification records. **It is a development/evidence archive, not a production-readiness claim.**

## Current state

- Root package: the serving **0.5.4** source, copied without changes from the standalone installation checkout.
- Last retained isolated candidate: **0.5.5.dev5**, under `artifacts/nexa-code-qualification-v7/`. It remains below the quality gates.
- Broad discovery experiment **0.5.5.dev6**, under `artifacts/nexa-code-qualification-v8/`, was not selected.
- The production-qualification goal is paused. Uploading this repository does not install, deploy or promote a candidate.

The fixed serving-runtime benchmark replayed the existing 300 primary and 100 adversarial requests three times. It recorded **1,200 successful calls, zero changed answers**, and repeated-pass median/p95/p99 of approximately **150/354/526 ms**. All 150 development outputs exactly matched the previously source-reviewed baseline: **92/311 relevant passages (29.6%)**, **36/111 complete contexts**, and **27/150 complete case passes**. The quality gates remain failed.

## Repository map

| Path | Contents |
|---|---|
| [`nexa_code/`](nexa_code/) | Serving 0.5.4 package; sole public MCP tool is `read_evidence` |
| [`tests/`](tests/) | Original serving-version tests |
| [`verification/`](verification/) | Standalone extraction, installation and prior verification receipts |
| [`dist/`](dist/) | Preserved standalone release artifacts |
| [`artifacts/`](artifacts/) | Current-workspace benchmark inputs, raw results, reports, scripts and candidate snapshots |
| [`history/legacy-worktree/`](history/legacy-worktree/) | Earlier Nexa_Code source and evaluation history from its former parent workspace |
| [`assets/`](assets/) | Companion Nexa_Local project visuals, preserved with their original names |
| [`docs/VISUALS.md`](docs/VISUALS.md) | Gallery/index of preserved charts, images and PDFs |
| [`archive/export-manifest.json`](archive/export-manifest.json) | Source-to-export file hashes, exclusions and preserved fixture Git bundles |

## Start with these records

1. [Serving-runtime benchmark and assessment](artifacts/nexa-code-production-benchmark-2026-11-17/REPORT.md): fixed speed/quality protocol and fresh connected example.
2. [Pause checkpoint](artifacts/nexa-code-qualification-v8/CHECKPOINT.md): retained candidate, rejected experiment and exact resume boundaries.
3. [Retained candidate results](artifacts/nexa-code-qualification-v7/RESULTS.md): bounded property-context fix and development regressions.
4. [Frozen 300+100 evaluation](artifacts/nexa-code-qualification-v4/evaluation/frozen/): independently authored/source-reviewed inputs and answers established before candidate retrieval.
5. [Inherited-failure audit](artifacts/nexa-code-qualification-v4/legacy-resolution-review.json): preserved original failures and adjudication.
6. [Original serving-package documentation](docs/serving-version-README.md): retained byte-for-byte rather than overwritten by this archive index.

Older charts and reports use different corpora, candidates and protocols. Their historical passing results do not supersede the larger frozen benchmark or the current failed production gates.

## Install and run the root package

Requires Python 3.11 or newer:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
```

Register local repositories in `~/.config/nexa-code/config.toml`, using absolute paths:

```toml
default_repo = "example"

[repositories.example]
path = "/absolute/path/to/your/repository"
```

Run `nexa-code-mcp` for the stdio MCP server. The endpoint accepts a natural-language `question`, with optional `repo`, full commit `sha`, directory `scope`, and `max_bytes`.

The behavior-search route currently selects Python implementation candidates from committed snapshots. Do not assume support for dirty working-tree state, all implementation languages, complete behavioral answers or runtime proof. Consult the returned evidence flags.

## Evidence and reproducibility boundaries

Historical artifacts intentionally retain original absolute paths, source commit IDs, hashes and failed receipts. They are provenance records; not every old script can run unchanged in a new checkout. Replaying source-backed ML benchmarks requires the corresponding registered repository at its pinned revision and local path/config adaptation. The external ML repository is not vendored in full here; relevant benchmark excerpts and fixtures are preserved.

Virtual environments, OS metadata, environment credential files, bytecode and rebuildable SQLite indexes were excluded. Raw benchmark answers, frozen inputs, logs, source snapshots, charts and small release artifacts were retained. Small self-contained fixture repositories are preserved as ordinary Git bundles under `archive/git-fixture-bundles/`, so this repository contains no accidental submodule links. See the export manifest for bundle-to-fixture mapping and every excluded path.

The source workspaces and their Git histories remain unchanged. No license or production qualification is implied by this private archive.
