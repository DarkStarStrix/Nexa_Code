# Nexa_Code whole-repository retrieval baseline — 2026-11-03

The engine searches the full indexed tree, but it is not ready to supply dependable evidence across this monorepo. Correct revision, bytes and scope were preserved in this run. Relevance and behavior-specific selection remain the main failures. No production retrieval behavior changed in this session.

## Identity and protocol

- Repository commit: `0671b821283ee2303c9cfcb250e1c27a05a61495`. Engine commit: `b425d47` on `codex/nexa-code-development`.
- Existing index: 2,859 eligible files, previously counted at 544,677 text lines. This session reused the index; it did not rebuild it or measure indexing cost.
- 13 behavior families across platform workflows, data runtime, training, CFD, shared models/inference, evaluation, infrastructure, native Rust, performance, repository scripts, Nexa Mol and NexaSci. Two wordings per family plus six scoped unsupported controls.
- Pinned implementation/test anchors, and documentation anchors for two families, were frozen before retrieval. Each anchor includes SHA, blob, path, line and exact text. No expected lines changed after retrieval.
- The workflow family was previously tested. Other topics may overlap earlier development. This is a broadened local regression baseline, not a blind benchmark or comprehensive proof of every module.
- Both arms share an 8 KiB source-output ceiling. Nexa_Code uses one installed stdio `evidence_workflow` call. Git uses a frozen manually selected literal and up to two excerpts. Git is a seeded navigation baseline, not a complete agent workflow. Nexa_Code may include additional navigation excerpts; top-two scoring uses only its first two.
- One excluded warm-up round, three measured rounds with seeded shuffled questions and alternating arm order. Timings exclude source-byte verification. Each measured arm has 96 calls. Repetitions do not create new independent questions.

## Results

| Metric | Nexa_Code | Seeded Git |
| --- | ---: | ---: |
| Pinned implementation/test in first two | 6/26 | 2/26 |
| First excerpt contains a pinned anchor | 10/26 | 18/26 |
| All requested evidence returned | 6/26 | 2/26 |
| Empty responses on scoped unsupported controls | 4/6 | 6/6 |
| Warm median, ms | 114.6 | 58.2 |
| Warm p95, ms | 183.7 | 68.1 |
| Measured tool errors | 0/96 | 0/96 |

Coordinates/status were stable across measured repetitions. All returned excerpts matched the pinned Git content and requested scope. These checks establish citation integrity for the observed calls, not relevance or perfect future reliability.

12 of 26 positive questions returned `static_pair`; 8 of those missed at least one required implementation/test anchor. A static relationship is not a verified answer to the question. The two documentation families returned none of their pinned documentation anchors.

## Per-family evidence coverage

Numbers are pinned anchors found / required anchors in all returned excerpts. A 2/2 here can still have an unlinked status. The exact required implementation/test pair in the first two is scored separately above.

| Family | Scope of behavior | Direct MCP | Paraphrase MCP |
| --- | --- | ---: | ---: |
| workflow | platform | 0/3 | 0/3 |
| input-size | data-runtime | 0/2 | 0/2 |
| inspection | training | 0/3 | 0/3 |
| cfd-mask | cfd-adapter | 2/2 | 0/2 |
| unknown-model | models-inference | 1/2 | 1/2 |
| ledger-epoch | evaluation | 2/2 | 2/2 |
| mirror-private | infrastructure | 1/2 | 0/2 |
| override-conflict | infra-training | 2/2 | 1/2 |
| native-alias | rust-data | 0/2 | 0/2 |
| perf-content | performance | 0/2 | 0/2 |
| script-owner | scripts | 2/2 | 0/2 |
| mol-empty | mol-adapter | 2/2 | 1/2 |
| sci-routing | sci-adapter | 1/2 | 0/2 |

## Observed failure mechanisms

1. Setup calls can displace the behavior under test. The CFD paraphrase selects `prepare_nexacfd_record` from the right test file rather than the later masked-loss comparison. The unknown-model question reaches the spectral loader test but returns `embed` rather than following construction to the registry guard.
2. Lexical similarity can cross owners. The native deduplication paraphrase returns NexaSci admission code. The Unsloth direct question returns cycle-7 admission code. The performance-artifact paraphrase returns the repository retention-policy validator. Those paths are at the right commit but concern different contracts.
3. Evidence windows can end before the needed assertion. The workflow paraphrase returns its correct test file through line 326; the downstream-blocked assertion is line 327. The graph-cache paraphrase returns the all-edgeless test instead of the empty-batch regression.
4. Documentation is not integrated with the implementation/test answer. Both three-role families miss their requested canonical documentation. Simply ranking all file types together does not establish a claim-to-code relationship.
5. Candidate return is not abstention. The wrong-owner evaluation question and the Rust Slack-alert question produce `unlinked_candidates`. The results remain within requested scope, but do not establish the requested behavior. The remaining four controls explicitly return `insufficient_evidence` and no excerpts.

## Next bounded change

First correct behavior-specific assertion and call selection, using the CFD loss paraphrase and spectral-loader construction chain as failure fixtures. Resolve the call feeding the relevant assertion rather than choosing an earlier setup call. Preserve exact-SHA and scope checks and explicit unresolved status when the relationship cannot be established. Rerun this unchanged corpus plus previous frozen suites; do not trade a relevance regression for lower p95.

After that, add claim-to-source documentation relationships with provenance, distinguish candidate retrieval from a supported answer, and expand the sample to remaining owners and interfaces. This sample does not yet cover every module, project, language, stale-doc interaction or nesting depth. Rust coverage here inspects returned committed source and the wrapper test; no native workload or regression test was executed.

## Evidence and limitations

- `frozen.json`, `frozen.sha256`: questions and pinned evidence before execution.
- `run.py`, `report.py`: executable replay, source verification, scoring and figure generation.
- `results.jsonl`: every successful replay input/output, timing and score; `summary.json`: structured metrics; `identity.json`: machine/source identity and UTC times.
- `attempt1-harness-schema-mismatch/`: retained initial attempt. Its harness incorrectly required encoding metadata and a trailing newline on navigation excerpts. The corrected replay validates navigation source using its actual citation contract. No engine behavior or gold labels were changed.
- HALO collector on `127.0.0.1:8799` was unavailable. The server reported 0/128 acknowledged evidence spans. Full tool inputs/outputs remain in the local JSONL. No successful HALO publication is claimed.
- No training, native execution, CI, PR, push or production code change was performed.
