# Local retrieval evaluation

Nexa_Code returned the required implementation and test among its first two excerpts for 12 of the 26 positive whole-repository questions. Two distinct families improved.

| Local measurement | Previous | Updated |
| --- | ---: | ---: |
| Whole repository pairs | 10/26 | 12/26 |
| Whole repository p50 (ms) | 100.2 | 98.7 |
| Whole repository p95 (ms) | 136.5 | 133.0 |
| Whole repository empty unsupported controls | 4/6 | 4/6 |
| Earlier stress set pairs | 23/32 | 23/32 |
| Earlier stress set p50 (ms) | 75.6 | 74.7 |
| Earlier stress set p95 (ms) | 130.6 | 123.7 |
| Earlier stress set empty unsupported controls | 6/6 | 6/6 |

The expert dispatch question previously received setup from the correct test. The actual comparison ranked sixth. The updated selector cites that comparison in the same test. The catalog override paraphrase previously received two test excerpts. The matching raise ranked fifth in a helper called by the imported function. The new selection checks the exception class and literal text before returning the guard as an unlinked candidate. Neither change establishes runtime execution.

## Remaining misses

The table covers all 16 misses at the start of this investigation. Ranks are positions in the lexical pool before static pairing or excerpt selection. An absent rank means the required line was outside that pool for this query. The implementation line was absent in ten cases. Two cases below became complete, leaving fourteen incomplete.

| Question | Initial lexical ranks | Updated top-two pair |
| --- | --- | --- |
| workflow-direct | implementation absent, test 18, documentation 15 | No |
| workflow-paraphrase | implementation absent, test 4, documentation 47 | No |
| input-size-paraphrase | implementation absent, test absent | No |
| inspection-direct | implementation 33, test 28, documentation 20 | No |
| inspection-paraphrase | implementation absent, test 1, documentation absent | No |
| mirror-private-direct | implementation absent, test 1 | No |
| mirror-private-paraphrase | implementation absent, test 9 | No |
| override-conflict-paraphrase | implementation 5, test 1 | Yes |
| native-alias-direct | implementation 70, test 1 | No |
| native-alias-paraphrase | implementation absent, test 2 | No |
| perf-content-direct | implementation 10, test 3 | No |
| perf-content-paraphrase | implementation absent, test 51 | No |
| script-owner-paraphrase | implementation absent, test absent | No |
| mol-empty-paraphrase | implementation absent, test absent | No |
| sci-routing-direct | implementation 2, test 6 | Yes |
| sci-routing-paraphrase | implementation 10, test 4 | No |

The input-size paraphrase missed both files entirely. The native hardlink question retrieved its wrapper test first and its Rust guard at rank 70, beyond the twelve passages considered for linking. For the Unsloth direct question, all three required passages existed, at ranks 33, 28 and 20. These failures call for measuring recall by owner, evidence type and language before shortening the candidate list. A two-excerpt ranking budget also cannot by itself deliver three distinct source files.

## Protocol and limits

Both frozen suites used the same Git SHA (0671b821283ee2303c9cfcb250e1c27a05a61495), index, questions and labels as before. The two stdio MCP processes alternated order by question, with one warm-up and three measured rounds. The complete run contains 608 calls including warm-up across both versions. Every returned excerpt was checked against committed source outside the timer. The local timing estimates apply to this replay. The two improved prompts were inspected during development. This is regression evidence, not a held-out generalization estimate.

The first selection-only trial achieved the pair target but recorded a 148.3 ms whole-repository p95. Its receipts are retained separately. The final candidate also reuses scope traversals on immutable indexed Python syntax trees. This cache is attached to parsed trees and follows their lifetime. It does not cache question results.
