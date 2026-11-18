# Checkpoint and launcher relationship tracing

17 November 2026. Remote main was read directly with `git ls-remote` and resolved to `ba09210c4385a6259c9b23dd65800cacad8029d0`.

## Result

Two bounded assertion relationships now produce useful answers. The checkpoint route cites `tests/training/test_checkpoint_failure_paths.py:19` and `nexa_train/core/training/checkpoint.py:26`. It connects the same saved path and previous-byte variable, an expected serialization exception, and an unchanged-byte assertion to the resolved writer's staged serialization and replacement.

The launcher route cites `tests/training/test_unsloth_preview.py:94` and `nexa_train/launcher.py:90`. It resolves the test call through a finite lazy package export, checks the expected SystemExit code and stderr assertion, and locates the matching parser diagnostic under the unsupported-inspection guard. The parser factory must use the recognized argparse construction and literal argument declarations. A parser replacement abstains.

These are static source relationships. No Nexa_Compute workload or training code was imported or executed. The statements being returned describe the assertions and implementation, without claiming runtime execution was observed.

## Changes and limits

The runtime checkout `/Users/allanmurimiwandia/lab-memory-mcp` now includes `nexa_code/behavior_relationships.py`, a bounded route in retrieval, and a final response path that permits these validated witnesses while retaining strict abstention for unproven links. The matcher recognizes explicit AST shapes, import bindings, repeated variable identity, and diagnostics. This is deliberately narrow and does not establish arbitrary behavior relationships across the repository.

The missing-config-before-backend question remains unanswered because its requested regression relationship was not established. The existing source guard is visible, which alone does not establish that a test covers the ordering. The lease relationship also remains unproven by the tool.

## Frozen local comparison

`questions.json` pins expected citation anchors before either implementation runs. The two replay cases improved from zero complete pairs to two complete pairs. The ten fresh questions improved from one useful answer to four useful answers. Six fresh calls abstained. One answerable paraphrase, “Which test confirms an HF inspection error exits with code 2?”, missed the launcher route. It was retained without tuning. Several cases intentionally request unsupported or unproven relationships, so four of ten is response coverage and must not be reported as a general accuracy score.

All 11 returned excerpts matched the selected Git SHA, blob digest, range and text. Twelve calls completed through real local stdio without MCP errors. Observed median was 36.8 ms, with a 23.4–115.9 ms range. This small ordered run does not qualify p95 or establish a controlled performance improvement. Before and after ran in fresh processes on the same machine, with possible OS cache and ordering effects.

`before.json` and `after.json` retain complete input/output evidence and tool discovery. The initial run is preserved separately. Source backups and the file digest manifest are included alongside the targeted patch.

## Verification

Twenty relationship tests passed. Positive cases exercise real isolated Git/index/read_evidence entry points. Negative cases alter the assertion path, saved-byte path, destination write, replacement ordering, failing payload, dependency binding, diagnostic, exit code, call target, lazy package behavior, parser behavior, negated premise and unsupported requirements. Two strict-response tests, two literal-search tests, and four assertion-helper tests also passed. `git diff --check` passed.

## App connection

The four old app-managed Nexa_Code processes were stopped to load the new source. Codex did not recreate the connection. The connected tool reports `Transport closed`. No supported reconnect action was exposed by the app tools or installed `codex mcp` CLI. A newly launched executable initializes, discovers tools and serves the verified answers, but the current app connection remains unverified and requires a reconnect or new client session.

## Remaining work

- Reconnect the app and verify a supported checkpoint answer, a supported launcher answer, and an unproven question through the connected tool.
- Diagnose the retained HF paraphrase miss using this case as regression evidence, then freeze another independent batch.
- Extend relationship proof for leases and launcher validation ordering without loosening the final publication gate.
