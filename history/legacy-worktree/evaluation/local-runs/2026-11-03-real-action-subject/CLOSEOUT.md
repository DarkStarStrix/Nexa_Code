# Real-repository retrieval closeout

Stopping within the user's revised 15-minute limit. The goal is not achieved. Candidate source, rejected trials, exact requests/responses, frozen manifests and publication receipts remain local. The installed engine, document index, code index and Nexa_Compute source were not changed. No CI, PR, workload launch, new synthetic-size replay or external model call.

## Result

On the latest exposed eight-question set, complete source/test pairs increased from 6/8 to 8/8 and unsupported-question abstentions increased from 1/3 to 2/3. Warm p95 changed from 164.2 to 168.9 ms. These sequential timing measurements do not establish a causal latency change. Git's fixed-literal baseline returned 2/8 pairs, 3/3 abstentions and 91.3 ms p95 under the same replay.

The original independent V8 result remains 4/8 positives and 1/3 controls. Tuning it to 8/8 is development evidence, not a new independent pass. Across exposed V1-V8, 66/72 positive questions now contain the pinned pair, 23/24 controls abstain, and 3 pre-existing wrong static pairs remain. Aggregate coverage must not hide those failures.

## Changes retained in the isolated candidate

1. Test-boundary excerpt selection preserves the remote-cache setup instead of spending the window on a neighboring helper.
2. Explicit lowercase operation selection recovers detach; pair score is kept independent of the chosen excerpt. Capitalized constructor names are excluded following a reproduced Path false match.
3. A bounded fixture callback trace recovers the nonzero-gradient guard through a literal field assignment and exact expected diagnostic. It remains unlinked candidate evidence, not execution proof.
4. Scoped explicit-action selection now also checks the requested subject, rejecting the mistaken Path.replace answer to the NaN-repair premise. A real recovery replacement positive contrast still passes.

## Goal gate ledger

| Requirement | Current evidence | Disposition |
|---|---|---|
| Actual corpus identity | SHA 0671b821283ee2303c9cfcb250e1c27a05a61495; 544,677 eligible lines, 2,859 files | Pinned and source-verified |
| 23/23 known actual-corpus pairs | Replayed with all previous hits preserved | Pass on actual corpus |
| Four unsupported scale controls | 4/4 abstain on actual corpus | Pass on actual corpus |
| 26/26 whole-repository pairs | All 26 preserved | Pass on frozen cases |
| Actual stress floor | 23/32 pairs; six absent/outside controls abstain | Pass at specified floor |
| 1M/2M current candidate | Not rerun under latest real-repository-only instruction; historical evidence retained | Current candidate unqualified at synthetic sizes |
| Actual paired-protocol p95 <=115 ms | 94.5 ms for 81-observation protocol; separate whole/stress replay 139.8 ms and V8 168.9 ms | Protocol-specific pass; not a general latency claim |
| Independent qualification >=80% and all controls | Exposed V8 8/8 but only 2/3 controls; original independent V8 failed | Fail, no fresh qualification |
| Correct unsupported-claim handling | Remaining control returns rejecting guard as unlinked evidence | Fail; counterevidence classification unresolved |
| General reliability | No errors or unstable answers in these replays, but V1 retains three wrong static pairs | Partial evidence only |
| Local rollout compatibility | Candidate not installed or live MCP restarted; full release checks not performed | Unexecuted |

All prior gold roles and abstentions are preserved in V1-V8 and across 81 plus 76 older actual-corpus observations. Other previously existing controls also remain imperfect: whole-repository unsupported controls are 5/6; stress inverted-premise controls are 1/4. Those are not covered by claiming the six specified absent/outside abstentions passed.

## Remaining work when resumed

The next issue is classification of retrieved evidence as support, contradiction or insufficient support, with paired positive and negative questions frozen before changes. Do not add a broad lexical rejection filter just to pass one control. Then independently qualify on untouched real workflows, profile their slow queries, and assess compatibility before any installation. Do not promote this candidate based on tuned-set success.

See REPORT.md for per-set results, candidate.patch for the final incremental change, preservation.json for the preservation check, and publication-receipt.json for artifact hashes. Earlier retained candidates and rejected trials remain in sibling dated evidence directories.
