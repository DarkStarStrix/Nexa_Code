# Nexa_Code direct proof replay

All calls used the local stdio MCP at Nexa_Compute remote main commit `ba09210c4385a6259c9b23dd65800cacad8029d0`. The repository and index were read in place. The edits are in the installed editable Nexa_Code checkout. Baseline, final responses, question sets, and checked patches are in this directory.

The tuple-fed candidate route now supplies a mutable list before the relevance gate reorders rows. The shared-model question reproduced the crash in all three baseline processes and abstained without error in all three final processes.

Four proof routes recover the imported implementation from the test call. They check the asserted exception and its guard or the parsed result and its transformation. The routes cover a missing override separator, extra equals signs in an override value, destination disk headroom, and a manifest input whose file size changes. Git verifies each returned excerpt. The strict publication gate still suppresses unsupported pairs.

| Set | Complete answers | Required abstentions | Tool errors | p95 |
|---|---:|---:|---:|---:|
| Frozen cross-module replay | 0/9 → 4/9 | 4/4 → 4/4 | 3 → 0 | 157.72 → 139.28 ms |
| Development batch frozen before edits | 0/6 → 4/6 | 4/4 → 4/4 | 3 → 0 | 98.50 → 90.98 ms |
| Separately authored, untouched paraphrases | 0/5 | 2/2 | 0 | 99.17 ms |
| Retained regression replay | 28/28 | 19/19 | 0 | 90.99 ms |

Each row counts unique questions for quality. Cross-module, development and untouched sets ran in three fresh processes with rotated starting questions. The error column counts calls. The retained replay ran once. p95 is nearest rank over stdio request/response time, excluding startup, discovery and the benchmark's independent Git checks. These small runs characterize the samples. All 102 returned final excerpts matched Git. 41 focused tests passed including changed guard, exception, input and diagnostic checks. The retained output includes exact class lookups.

The development wording helped define the supported request patterns. Its score measures bounded route coverage. The untouched batch exposes the cost of matching whole request shapes: even questions about code paths with working witnesses abstain when phrased outside those shapes. The case about a manifest file also leaves ambiguity about whether the artifact or its manifest changed. The batch intentionally preserves these outcomes.

Five original answerable gaps remain. Embedding shape needs a factory-to-adapter-to-runtime proof. Weighted bootstrap needs the reducer and resampling assertion linked. Shared-model rejection needs the spectral constructor, model loading and registry membership guard linked. Late release needs the same lease identities followed across calls and into the post-state assertion. The bounded outbox requires a proof of the selected ordering and batch cap. A useful pair requires both a resolved source path and a claim the assertion establishes.

The tuple fix is verified by the original crash replay. App-connected MCP verification and full-suite qualification are outstanding.
