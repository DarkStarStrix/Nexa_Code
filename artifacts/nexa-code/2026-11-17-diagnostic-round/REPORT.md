# Untuned retrieval diagnostic

17 November 2026. Remote main was verified directly at `ba09210c4385a6259c9b23dd65800cacad8029d0`. The implementation hashes match the previous candidate. Full inputs and outputs, per-question expected anchors, latency observations and miss traces are retained alongside this report.

## Fresh questions

Twenty questions were frozen before execution. Ten were answerable within the checkpoint-preservation and launcher-inspection families. Three returned both required spans. Seven abstained. Ten questions requesting unsupported guarantees or unproven relationships all abstained. Required Git anchors were fixed before the run. Every published excerpt was independently checked against the selected Git blob, line range and text.

Six of the seven answerable misses reached the right route but the final vocabulary filter rejected ordinary prose. Rejected words were `stay`, `show`, `following`, `demonstrate`, `have` and `checking`. The seventh reached the checkpoint route but failed its narrow intent wording check. This supports a diagnosis of false abstentions in request interpretation, despite an available assertion witness. It does not establish general recall outside these two families.

`checking` exposes an additional interaction. The inflection code derives `check`, but the tokenizer removes that base as filler. The filter consequently treats the inflected request verb as an unsupported obligation. This is the same mechanism as the earlier retained `checked` failure.

## Repeat consistency

A fixed mix of two supported questions and three required abstentions was repeated ten times per process across three fresh MCP processes. All 60 supported calls retained both expected spans. All 90 required abstentions stayed empty. Each of the five questions produced exactly one distinct structured response across its 30 repetitions, including citations and metadata.

This tests consistency for the known wording. The fresh answerable coverage remained 3/10. Repetition does not establish generalization.

## Latency and integrity

There were 170 recorded stdio evidence calls, with no MCP errors in those runs, and 126 published excerpts verified against Git. The fresh batch median was 57.5 ms, with an empirical nearest-rank p95 of 100.9 ms and a 325.7 ms maximum on its first evidence call. Twenty fresh calls provide a limited tail estimate.

The three 50-call repeat mixes had medians of 44.5, 45.0 and 50.1 ms. Their empirical p95 values were 66.5, 70.6 and 74.8 ms. These are a two-family repeat mix, not a production workload qualification. The latency target of consistently under 50 ms remains unmet.

## App transport

The connected tool still returned `Transport closed`. Stdio initialization, discovery and evidence calls exercised the installed executable directly. App-connected health remains unresolved.

## Disposition

The known assertion relationships are repeatable. Fresh wording remains the principal quality failure in this bounded test. The request vocabulary and intent gates need a coherent distinction between engineering claim terms and ordinary request prose while the evidence witness remains mandatory. Existing evidence and failed cases were preserved for that work.
