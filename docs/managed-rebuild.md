# Managed investigations · 0.6.2.dev1

This candidate adds `investigate` and `review_change` to the seven interactive tools.
The default launcher remains [0.6.1](0.6.1.md). Use a separate profile for trials.
No hook, app configuration or existing installation changes when you check out this branch.

## Try the candidate

Use the [development launcher](../experimental/README.md) after bootstrapping the pinned runtime. Set
`NEXA_CODE_CONFIG` to a local registry. Use an absolute, private, unsynced directory for the profile.
All commands below use that same directory.

```sh
profile="$HOME/.local/share/nexa-code/managed/v1"
experimental/run -m experimental.managed --home "$profile" health --workspace "$workspace"
experimental/run -m experimental.managed --home "$profile" serve
```

Use the second command as the stdio launcher. Health reports the resolved commit, policy,
source, navigation, approved context, storage sizes and last preparation result without
initializing a new profile. Source size includes the shared database and its WAL across all
commits and repositories. Navigation and context sizes apply to the selected revision.

The candidate ignores inherited index and ranking paths. Git is authoritative for every source
range. A workspace must belong to the registered repository. An explicit full SHA overrides
its HEAD. A full local ref resolves once. A remote tracking ref means the last local observation.
There is no fetch. Uncommitted files never enter the result.

## Make one decision

Start with a specific condition and the effect you need to verify. For example, in a repository
with a checkpoint loader, an agent could send the following arguments to `investigate`.

```json
{
  "workspace": "/absolute/path/to/registered/checkout",
  "question": "When the newest checkpoint is unreadable, how is a fallback selected and when is optimizer state restored?",
  "required_outcomes": ["fallback selection", "optimizer state before the first update"],
  "context": []
}
```

1. Read `items` as `[path, first_line, last_line, exact_text]`. Lines are inclusive. Repeated
   source ranges are suppressed within the investigation. `state=ready` describes retrieval.
   It gives no assurance that either outcome is true.
2. If the file is known, use `path` and `start`/`end` (at most 200 lines), or `path` and
   `literal` for one fixed-string occurrence. Use `symbols` for exact Python definitions.
   Ambiguous and truncated matches are choices. Select the file and definition line deliberately.
3. Ask about one missing link with the returned `session`, a new `question`, `at` and
   `relation` set to `callers`, `callees` or `test`. The row index `at` is zero-based across
   opened excerpts in delivery order. Use `line` inside it to pick a call. An exact selection
   persists for a follow-up about its tests. For a further page, repeat the selection with
   the returned `next_offset` as `offset`. At most 100 matches are addressable.
   Read imports, the implementation, assertions and effects. Static calls can leave dynamic
   bindings unresolved. Follow one verified hop per request. A call to production code in
   a test is insufficient to establish what the test checks.
4. To open a suggested range, send its `request` in `inspect.refs` with the same session and
   `compact=true`. A suggestion carries no proof until the read returns source.
   Use `add_outcomes` on a continuation to record a newly discovered prerequisite.
5. Omit `context` for intent routing. Request `["recall"]` for approved intent or `["evidence"]`
   for recorded observations. Check revision, backend and limitations. The managed launcher
   uses only local collections. It makes no hosted memory requests.
6. For uncertain or consequential claims, call `check_decision` with the session alone.
   Then send its packet and a JSON draft using the returned labels and outcome names.
   Omitted outcomes stay visible. New evidence or obligations invalidate old labels.
   `citation_status` describes a range check. `support_status=not_assessed` leaves the
   judgment with the agent. Explicitly report missing facts, conflicting source and any
   verification that still requires executing a test.

## Cold commits and repairs

The initial request owns 16,384 structured response bytes by default, eight calls and
300 seconds. It accepts explicit limits. Use 8,192 bytes to stress the ledger.
The same ledger charges source, metadata, progress, subsequent reads and decision checks.
It excludes JSON-RPC framing, prompts and model time. A single response may leave
insufficient room for a full decision check.

| Available locally | Initial response | Background action |
|---|---|---|
| Source and valid navigation | Source or explicit gap | None |
| Indexed source only | Bounded verified lead when possible | Rebuild navigation |
| Missing source with a known file | Committed Git range if eligible and within budget | Index the pinned commit, prepare navigation |
| Missing source and unknown file | Pending pin | Index and resume discovery |
| Unsafe storage, missing commit or forbidden file | Explicit gap or error | No substitute revision |

The worker serializes writes, rechecks after acquiring the profile lock and coalesces duplicate
pins. A failed worker triggers a 30-second cooldown in the server. Insufficient free space
pauses preparation. Recovery never evicts another pin. The server reopens the requested
revision and retains results in memory. Keep the same process alive.

* In chat, keep the partial result, honor `retry_ms` and send only `{"resume":"<token>"}`
  to `investigate`. The final call is reserved for collection. A consumed or expired token fails.
* On a dedicated connection, [the Python client](../experimental/managed_client.py) yields the
  initial page and collects the final one with `collect="wait"` until the original deadline.
  A waiting call occupies that stdio connection. Pass a callback that accepts the tool name
  and keyword arguments and returns its structured response. Set the transport timeout accordingly.

For a hook or explicit refresh use the same registry and profile as the launcher.

```sh
experimental/run -m experimental.managed --home "$profile" refresh --workspace "$workspace"
```

Use `--manifest` only with a reviewed [collection](../experimental/CONTEXT.md) for that SHA.
A plain repair never enrolls documents. The rollout test exercises post-checkout, post-commit
and post-merge in a disposable repository. No live Git hook is installed by this command.

## Review a change

Use `review_change` with `repo`, full local `base` and `head` commit IDs and `comparison`.
Use `direct` for the two named trees or `pr` for the unique merge base against the proposed
head. The PR base tip stays visible. Supply an optional `topic` for contract lookup on
each side within the remaining allowance. The tool reads committed Git objects only.

Keep `before` and `head` citations separate. Look for callers or tests that still reference
a deleted file. Static caller analysis covers Python. Renames appear as deletion and addition.
Review is bounded to 32 paths, 128 KiB per blob, 1 MiB of changed input and 16 caller edges
per side. Gaps, truncation and unverified dynamic calls require targeted follow-up. A missing
index can be prepared after delivering the diff. Repeat the review on the same pins to see
newly available callers. No tests run as part of a review.

## Qualification and rollback

Run the [local checks](../benchmarks/README.md#managed-candidate) before any independent study.
Keep the study, its answer keys and all private receipts outside searchable roots. A release
requires separate approval and a matched, independently graded comparison.

For rollback, point the client and hooks back to the original launcher, registry and data paths
together. Restart the client, verify the seven-tool inventory and confirm a pinned source read.
Keep both profiles intact for diagnosis.

### Development checkpoint

On the pinned three-repository development panel, stable and managed returned **the
same distinct source lines on all 600 matched sessions**. Each question ran at both
budgets. Neither version lost or added any path, line number or line text relative
to the other. Both passed the historical retrieval gates. The two versions ran in
separate serial blocks, with prepared indexes and no document lookup.

| Result | 8 KiB stable → managed | 16 KiB stable → managed |
| --- | ---: | ---: |
| Complete evidence sets | 200 → 200 of 300 | 239 → 239 of 300 |
| Exact reference lines | 933 → 933 of 1,211 | 1,041 → 1,041 of 1,211 |
| Tool calls | 308 → 308 | 317 → 317 |
| Mean structured bytes | 5,358.5 → 5,245.3 | 6,294.1 → 6,128.2 |
| Excerpts containing supporting source | 24.14% → 25.29% | 23.00% → 24.31% |
| Warm median, ms | 33.63 → 53.91 | 31.35 → 53.21 |
| Warm p95, ms | 74.98 → 90.63 | 57.34 → 74.13 |
| Warm p99, ms | 90.19 → 118.93 | 73.76 → 98.99 |

The first candidate split overlapping windows into small fragments and failed the
excerpt precision gate. Assembling consecutive lines in source order before removing
previous reads fixed that fragmentation. The final version returned 12.6% and 15.4%
fewer excerpts and used 2.1% and 2.6% fewer structured bytes than stable.
An excerpt counts as useful if any nonblank line overlaps a supporting range.
Changing the boundaries changes this ratio. It does not establish improved claim
support or better decision accuracy.

At 16 KiB the first turn supplied 1,010 reference lines and completed 228 questions.
Seventeen archived follow-ups raised that to 1,041 lines and 239 complete questions.
The remaining 61 incomplete evidence sets require further investigation. The replay
held the selections fixed. It did not test autonomous choice of the next read.

Run `experimental/run -m benchmarks.audit.recovery` to time a separate cold control.
On a two-file fixture, a known Git path returned source in 39.0 ms and a verified
caller by 144.3 ms. An unindexed symbol returned pending in 19.7 ms and source with
the caller by 136.5 ms. Those are single observations after initialization, with
immediate blocking collection on a dedicated connection. They exclude the Python
client's retry delay and cannot predict index build times for large repositories.

**Release remains on hold.** A fresh blind comparison and representative reliability
measurements remain outstanding. The historical timing and coverage data cannot
establish the decision quality or efficiency targets.
