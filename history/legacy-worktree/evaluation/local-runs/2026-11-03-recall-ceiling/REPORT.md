# Nexa_Code candidate recall at the frozen benchmark ceiling

The updated local engine retrieved both required source lines for all 26 frozen questions. The earlier version retrieved both for 12. On other phrasings of these families, quality remains substantially lower.

## Goal and measurements

The four-week goal was to reach the 26/26 ceiling by December 1, 2026, preserve the existing pairs and abstentions, and hold whole-repository warm p95 to 138 ms or less. The benchmark uses the committed Nexa_Compute snapshot at `0671b821283ee2303c9cfcb250e1c27a05a61495` and the existing index of 2,859 eligible files.

| Local measurement | Previous | Updated |
| --- | ---: | ---: |
| Both anchors in first 12 lexical passages | 8/26 | 8/26 |
| Both anchors in bounded source candidates | 8/26 | 26/26 |
| Both anchors in first two returned excerpts | 12/26 | 26/26 |
| Requested documentation line returned | 0/4 | 4/4 |
| Whole repo warm median | 97.9 ms | 52.5 ms |
| Whole repo warm p95 | 135.1 ms | 109.3 ms |
| Whole repo empty unsupported controls | 4/6 | 4/6 |
| Earlier stress pairs | 23/32 | 23/32 |
| Earlier stress warm median | 75.9 ms | 72.2 ms |
| Earlier stress warm p95 | 127.1 ms | 124.4 ms |
| Earlier stress empty unsupported controls | 6/6 | 6/6 |

The source-candidate count measures the passages entering final selection after the test, package and import lookups. Each candidate contributes at most its first twelve lines to that score. The ordinary lexical pool is also measured separately. The Git verification step then checks membership, scope, blob identity and source bytes. These three stages can give different scores.

## What changed

- In the native hardlink case, the test supplies the Python extension name and the function invoked under an expected exception. Retrieval checks for a matching PyO3 registration and a call into a Rust helper containing the diagnostic. It returns the test and candidate guard. This route supports plain declarations and can decline ambiguous layouts. No native code is loaded.
- For Unsloth, the package name narrows the test search. The test calls a launcher entry point, which imports the argument validator. The result contains the assertion that the workload was never called, the matching raise, and a separate training-documentation excerpt when requested.
- Other routes connect mutations to diagnostic text, returned dictionary values to the computations feeding them, and parametrized test names to explicit method lookups. A state assertion can identify the package whose diagnostic should be searched. Each route is bounded and returns candidate evidence with its limits. A source match alone cannot establish runtime causality.
- When a test checks several adjacent assertions in the same block, the indexer retains their bounded source range. Excerpts near the end of a file use available preceding lines. Optional navigation skips redundant work for an already traced route.
- Source parsing still checks snapshot membership before consulting the process-local cache. Its key includes path and exact content. The cache limits source-key storage to 1.5 MiB and 128 entries. Python ASTs take additional memory. Timing runs reuse no question-answer cache.

In a separate four-query warm-cache probe, reparsing fell from 10 files to 1. Total process peak RSS was 89.3 MiB before and 103.0 MiB after. These are whole-process observations for the small probe, not steady-state memory limits.

## Transfer and remaining failures

| Held-back check | Previous | Updated |
| --- | ---: | ---: |
| Different wording in known families | 1/13 | 6/13 |
| Three additional behavior families | 1/3 | 1/3 |
| Empty response on additional controls | 2/4 | 2/4 |

The transfer set contains thirteen developer-authored phrasings of previously examined behaviors, plus three distinct behaviors and four unsupported or inverted controls. The questions and line labels were saved locally before their replay. An intermediate version was evaluated as well, so this is an internal transfer check, not a blind external benchmark.

The raw JSONL retains every request and response. Treat unlinked results as candidates for verification. An empty result, counterevidence and an unrelated candidate have different meanings. The experiment does not qualify unseen repositories, working-tree edits, arbitrary Rust syntax, dynamic Python dispatch or scientific acceptance.

## Reproduction and integrity

- The full replay alternates the previous and updated stdio servers, shuffles questions with fixed seeds, excludes one warm-up round and times three rounds. There are 608 calls including warm-up. Each returned excerpt was checked against the requested Git revision. Repeated answers and scoped control statuses were checked for stability.
- The transfer replay uses the same stdio protocol with one warm-up and one scoring round. It is included for quality analysis; the latency comparison above uses the full frozen suites.
- The Git baseline is the previous local engine at b425d470edaaf983f7284414864ab5f849c99be0 plus preserved local changes. `identity.json` records the previous and updated source fingerprints and affected files. `baseline-source.tar.gz` and `change.diff` retain the exact source baseline and the change for this checkpoint.
- `comparison.jsonl`, `transfer-release.jsonl`, `previous-recall.json`, `updated-recall.json`, and `outcome.json` contain the evidence underlying the figure. Trial receipts are retained under `trials/`. `installed.json` records the calls through the installed executable.
- The current suite result is recorded in `tests.log`. The local source code and evaluation receipts are separate from the existing document store and code index.
