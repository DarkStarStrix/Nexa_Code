# Cross-module evidence replay

Local stdio verification used the registered Nexa_Compute repository at remote main commit `ba09210c4385a6259c9b23dd65800cacad8029d0`. Remote main was checked before and after. The changes are in the editable Nexa_Code checkout. The Nexa_Compute checkout and index were read in place.

The new bounded static witnesses follow the test's imported function or class and inspect the relevant calls and assertions:

| Behavior | Test-to-source path |
|---|---|
| Embedding shape | TorchScript fixture emits one vector. The test supplies two inputs and expects a shape error. The imported factory creates the embedding adapter, which calls prediction and the runtime shape guard. |
| Weighted bootstrap | The rate test checks the weighted point estimate and an independently sampled upper bound. The same nested reducer consumes records in the point estimate and resampling paths. |
| Lease release | The test allocates a replacement and confirms its ID differs from the original. Both broker instances address the same inventory and root. The release filter excludes only the supplied lease ID, and the test checks the surviving IDs. The unknown-ID test has a separate witness. |
| Outbox order | The test records four transfers with one worker. The priority prefix precedes ordinary work, the cap applies to the resulting order and the submitted work calls the recording transport. |

The witnesses recognize specific AST shapes. Refactors outside those shapes can produce false abstentions. The tests cover the given fixtures, including single-worker outbox ordering. The replay did not execute Nexa_Compute workloads.

| Batch | Complete answers | Required abstentions | End-to-end p95 |
|---|---:|---:|---:|
| New questions before edits | 0/5 | 4/4 | 101.35 ms |
| Same new questions after edits | 5/5 | 4/4 | 94.86 ms |
| Frozen cross-module replay | 9/9 | 4/4 | 84.98 ms |
| Earlier wording replay | 6/6 | 4/4 | 99.51 ms |
| Earlier independent paraphrases | 4/5 | 2/2 | 95.28 ms |
| Retained regression replay | 28/28 | 19/19 | 99.89 ms |

The new questions were frozen before source changes. They cover the targeted behavior families. Quality counts unique questions. The new and cross-module batches ran each question once in three fresh processes with rotated starts. Retained regression ran once. p95 uses nearest rank and excludes process initialization and the harness's independent Git checks. The new batch's complete answers alone measured 57.37 ms p95. All 198 final excerpts matched Git. There were zero MCP errors.

The earlier question about a changed manifest file still abstains because the test changes the artifact named by the manifest. The fresh negatives cover vector broadcasting, ignored weights, revoking a replacement lease and concurrent outbox ordering.

43 focused tests passed. Ten in-memory source mutations invalidated their proofs, covering a changed input, wrong sample count, wrong estimate, different bootstrap reducer, wrong lease ID, inverted lease filter, changed storage address, multiple workers, priority spillover and the wrong batch cap. The source mutations did not touch either repository. See `witness-checks.log` and `check-witnesses.py`.
