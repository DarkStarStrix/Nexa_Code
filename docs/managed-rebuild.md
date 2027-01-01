# Managed investigations · 0.6.3

This release adds `investigate` and `review_change` to the seven tools published in 0.6.1.
Use the [focused workflow](focused-workflow.md) when both tools are visible. Keep the
[0.6.1 launcher](0.6.1.md) and its data separate for rollback.
Checking out the release leaves existing installations, hooks and app settings alone.

[Decision evidence and measured trade-offs](decision-evidence.md) covers the optional
line labels, the latest three-way study and the criteria for changing the default.

## Start the managed server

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

To serve two independent local policies from one process, append
`--additional-registry /absolute/path/to/other.toml` to `serve`. Each registry keeps its own exclusions.
Use distinct repository names and Git stores with valid commits. Pass the actual worktree on the first request.
The server routes subsequent calls by session or resume handle. Restart after changing either
registry. Run `health` and `refresh` with `NEXA_CODE_CONFIG` set to the registry that owns the checkout.

If the client filters tools, include `investigate` and `review_change` alongside the original
seven. Check the initialized server version and the client's visible tool list. An older
session may need a client restart. Roll back both the command and the allowed tool list together.

The public `./nexa-code` launcher clears inherited index, ranking and navigation paths before it starts the managed profile. The development launcher `experimental/run` checks those paths first and refuses historical benchmark locations. Both respect an explicit registry and managed `--home`. Git is authoritative for every source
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
   For a top-level function, try its bare name or the full dotted path from the repository
   root, including a leading `src` directory when present. An abbreviated module prefix
   can produce `symbol_absent`. Check the path before applying a result to a particular caller.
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

### Spend less context when the alternatives are easy to distinguish

Use the full first read when ownership is unclear or several implementations
interact. For a question likely to have one owner, try `"initial_files": 1` on
the first `investigate` request. This keeps all selected windows from the first
distinct path, including later windows on that path. It does not read the
whole file or fill gaps between windows. If the leading file is a test,
open the implementation before drawing conclusions about runtime behavior.

Alternatively, use `"initial_windows": 2` to take the first two ranked windows
across paths. Both options accept 1–16. Use only one, without a path, symbols
or a relation. Neither changes ranking. If the path is known, read it directly.

When the first read is shortened, `state` is `partial`, `gaps` includes
`deferred_source`, and `deferred` lists `[path, first, last, name, ref]`.
Names are hints. Only `items` contain opened source. Pick the refs needed for
the decision and send them together in the next call to `inspect`.

```json
{"session":"<session>","compact":true,"refs":["<ref one>","<ref two>"]}
```

The first column of each compact row indexes the refs in this request.
Match the full path when picking the windows for a file. Preserve the input
order to map compact rows back to paths. Each new `at` index follows the order
source arrived, regardless of the earlier lead order.
The server keeps the full response if deferring would save no bytes or if a
single immediate compact read of every deferred ref could exceed the remaining
calls or bytes. Later requests spend that allowance. Opening everything adds
overhead, so measure the complete investigation before changing defaults.

For uncertain or consequential claims, call `check_decision` with the session alone.
Then send its packet and a JSON draft using the returned labels and outcome names.
Omitted outcomes stay visible. New evidence or obligations invalidate old packet labels.
`citation_status` describes a range check. `support_status=not_assessed` leaves the
judgment with the agent. Explicitly report missing facts, conflicting source and any
verification that still requires executing a test.

### Read known locations together

On a server advertising `ranges`, use a single `investigate` continuation for independent locations you already know. For offered windows, select multiple refs with `inspect`. To follow a call whose destination is unknown, resolve that edge first.

```python
for text in view.investigate(
    call,
    question="How does the caller handle a failed save?",
    ranges=[
        {"path": "pkg/checkpoint.py", "start": 45, "end": 57},
        {"path": "pkg/trainer.py", "start": 120, "end": 129},
    ],
    context=[],
):
    send(text)
```

The session fixes the commit and scope. Supply one to four inclusive ranges totaling at most 200 requested lines. Use this option alone on a code continuation. It accepts the shared byte limit and an empty context list. The server validates every address before delivering any part. A bad path or a starting line past the end rejects the batch. A successful read clears the previous traversal anchor. Use an explicit row index for a subsequent relation.

Rows arrive in request order with already opened lines removed. Only delivered lines become citable. A byte limit can interrupt a range. Resume at the zero-based `next_range` with the undelivered portion. If an end exceeds the file length, `short_ranges` lists pairs of request index and actual last line and the response reports `end_past_eof`. A short range can also be blocked by budget. Check the rows actually received. Count the request once and record the number of requested ranges separately.

### Handling incomplete reads

When the end of an explicit path request goes past the last line, the response
includes the available committed source, `state=partial`, the gap `end_past_eof`
and `short_read` with `requested_end` and `actual_end`. A repeat can return
`already_opened` instead of duplicating the same lines. A start past the last line
and requests over 200 lines remain invalid. Check the returned `items` before
citing anything. The byte budget can still prevent delivery.

For a quick check of citation coordinates in an investigation, send only the
session and proposed ranges to `check_decision`.

```json
{
  "session": "<investigation session>",
  "citations": [["pkg/checkpoint.py", 18, 25]]
}
```

Propose up to 16 ranges of at most 200 lines each. The checker uses the session's
opened lines. If only an internal blank separator was omitted, it verifies that
gap against the pinned source, returns separate citations and records the skipped
lines in `skipped_blank`. An unread statement or edge withholds the affected
proposal. Read `missing` with the same session and check again. Independent Git
reads do not count as opened in this session. A ready response confirms coordinates
only. Use the packet and draft check for missing outcomes and review the claim
against the source yourself.

### Check the link that changes the answer

Suppose the question is whether a failed upload can remove the last recoverable
checkpoint. Identify which version is kept, when replacement becomes visible
and what cleanup runs on failure. Name those outcomes in the investigation.
The upload function alone cannot establish what happens to the previous version.
Look for the caller that decides to replace or delete it. Use the dependency
tools for that missing link and stop when the relevant effect is clear.

For an uncertain claim, optionally pass `review_claim` with the proposed citations.

```json
{
  "session": "<investigation session>",
  "citations": [["pkg/checkpoint.py", 18, 25]],
  "review_claim": "The cleanup branch keeps the previously published checkpoint."
}
```

For Python, `review.leads` suggests up to four lines to inspect. Its `citation`
is a zero-based index in the **returned** citations. A lead may point to the
class defining a field, an enclosing assignment, an omitted literal or an
effect just outside a cited branch. If `opened` is true, review the line you
already have. Otherwise request the missing range in the same session. Check
`truncated` and `unparsed` for limits. A suggestion never expands a citation.
An empty list gives no assurance that the claim is true. Remove extra claims
without evidence and state any requested outcome you cannot resolve.

When mixing Git and MCP, keep a single client ledger. Charge both tools' calls
and bytes, including errors. If Git used some of the remaining context, pass
`shared_bytes_left` on the next `investigate` continuation. It can only reduce
the session allowance. Reserve space for the final check. Reopen any decisive
Git lines through a pinned path read if the MCP checker needs to see them.

Local clients that already retain both transcripts can instead call
[`review_opened`](../experimental/managed_client.py). Supply the registry config,
explicit `repo`, full `sha`, `scope`, normalized `pages`, `citations`, `review_claim`
and `shared_bytes_left`. Each page must identify that same repository, commit and
scope and include only delivered `[path, first, last, text]` rows in `items`.
Keep previews and unselected suggestions out of the delivery log.

The helper checks every row against policy-eligible Git blobs. A changed byte
or pin aborts the check. The empty fragment after a terminal newline has no
citable line number. Correct the proposed end line if the Git reader counted it.
This local check leaves the MCP session unchanged. The client still owns the
delivery log, call count and aggregate byte limit. It must reserve a call and
charge the response before showing it to the agent.

### How long to spend looking

Use the following warm p95 targets for investigation design. These are proposed
service targets. The existing qualification thresholds still apply.

| Work | Target | Stop when |
| --- | ---: | --- |
| Exact path or symbol | 50 ms | The requested range is visible or ambiguity is explicit. |
| Ordinary discovery | 100 ms | A grounded first read gives the agent a place to start. |
| A selected dependency | 200 ms | The selected binding, consumer or test is visible, or the unresolved link is named. |
| A causal question | 350 ms total tool time | The condition, binding and effect have evidence, or the remaining uncertainty is explicit. |

Measure time to first source separately from the sum of tool times. Count Git
fallbacks, failures and follow-ups. Report model time and preparation separately.
Use extra time for a specific missing fact. Preserve useful early results and
finish an admitted read inside the session deadline. Do not spend the rest of a
time allowance once the decision has sufficient evidence.

For a typical multi-step read, aim to finish by 200 ms and use up to 250 ms
when a final check is needed. The 350 ms allowance is for a named unresolved
link. It does not trigger a sweep of callers, callees and tests. The requested
session deadline, bytes, scope and call count always take precedence.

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
pauses preparation. Active worktree snapshots are protected. The server reopens the requested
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

## Keep active worktrees ready

Use one stable launcher for both Codex and the [optional Git hook](../experimental/refresh-hook).
The hook expects `~/.local/share/nexa-code/managed/active/start` to run the configured
MCP server without arguments and forward CLI arguments to the same managed profile.
Pin the same Python minor version, registry and profile for both callers. Install only
in the shared Git hooks directory of the registered repository. Preserve any unrelated
hook logic. The tracked Markdown and file inventories have a separate lifecycle.

The quick start works without hooks. For automatic maintenance, first check for an
existing `active/start` and reuse it if it already serves this profile. On a fresh
installation, create a private executable at that path with the following contents.
Replace the two example paths. Use the directory containing your chosen `python3`
binary so a minimal Git hook environment resolves the same interpreter.

```sh
#!/bin/sh
set -eu
umask 077
export PATH="/absolute/path/to/python/bin:/usr/bin:/bin"
export NEXA_CODE_CONFIG="$HOME/.config/nexa-code/config.toml"
profile="$HOME/.local/share/nexa-code/managed/v1"
if [ "$#" -eq 0 ]; then set -- serve; fi
exec /absolute/path/to/Nexa_Code/experimental/run -m experimental.managed --home "$profile" "$@"
```

Set the MCP `command` to the absolute path of this launcher and remove the previous
`args`. Verify `"$HOME/.local/share/nexa-code/managed/active/start" health --workspace "$workspace"`
before installing hooks. Resolve `git -C "$workspace" config --get core.hooksPath`
first. If unset, use `git -C "$workspace" rev-parse --path-format=absolute --git-path hooks`.
Install executable copies of `experimental/refresh-hook` named `post-checkout`,
`post-commit` and `post-merge` only in a repository-specific hooks directory.
For an existing hook, chain a separate executable with the matching basename
and forward its original arguments. Never replace unrelated hooks.

| Trigger | Work performed |
|---|---|
| Restart or return to a prepared SHA | Verify the pin and reuse the published catalog. No startup sweep. |
| Branch checkout, including detached | Prepare the selected commit. File checkouts are ignored. |
| Commit or merge in a recently queried checkout | Index changed source and prepare navigation in the background. |
| Commit or merge after 30 minutes without a new workspace investigation | Update source only. The next `investigate` can return a pinned lead while preparing navigation. |
| Uncommitted edit | Read the working diff separately. It cannot enter committed evidence. |

The hook waits one second, then runs `refresh --workspace "$workspace" --sha "$sha" --if-current`.
Commits and merges also pass `--when-active`. After taking the writer lock, the worker
skips superseded events and reuses completed work. Inspect `health` for the actual SHA.
A deferred catalog can show `navigation_missing` until the first investigation.
The last hook error is saved at `~/.local/share/nexa-code/managed/last-hook-error.log`.
Use a plain refresh to prepare one known workspace ahead of time. Approved context
requires a separate manifest for that exact commit.

The source database reuses unchanged blobs. A new snapshot needs its own membership
and ranking statistics. It can reuse statement data one Python blob at a time from
a validated catalog for the same repository and policy. Damaged payloads are re-extracted.
On macOS, a private origin record keeps the original device component of the v4 stamp
while the database inode and creation time match. The runtime still checks actual file
changes, including the WAL. On systems without creation time it uses the native device ID.

Each registry retains two recent catalogs in memory, plus references held by up to four
live sessions and any pending calls. Session expiry is checked on requests. An empty
timestamp file records recent workspace use, at most once per minute. There is no watcher.
The 30-minute window affects speculative work only. It never expires valid source.

Before new work, the managed writer reserves the larger of 64 MiB or the largest
navigation file. It pauses if the profile plus this reserve exceeds 1 GiB or the
filesystem would have less than 1 GiB free. These are admission checks. A large
individual build or its temporary files can exceed the estimate. The writer can retire
only matching, managed navigation files for inactive commits, keeping the two most
recent inactive files and anything published within an hour. It protects the requested
SHA, linked and detached HEADs, older unmarked caches, shared source, approved
documents and receipts. If retained source reaches the threshold, review usage before
allocating more space. Existing valid reads continue.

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
Keep the study, its answer keys and all private receipts outside searchable roots. See the [release results](0.6.3.md) for operational checks and the [earlier decision study](decision-evidence.md#final-local-release) for known limits. Two independent passing panels on one build remain outstanding.

For rollback, point the client and hooks back to the original launcher, registry and data paths
together. Restart the client, verify the seven-tool inventory and confirm a pinned source read.
Keep both profiles intact for diagnosis.

### Development checkpoint for 0.6.2.dev1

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

An earlier prototype split overlapping windows into small fragments and failed the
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

**That early candidate was held back.** In the subsequent 60-task blind comparison, the
first managed candidate supported 41 decisions, stable supported 46 and Git
supported 36. Managed opened every reference line on 55 tasks. Having those
lines available did not ensure the answer used them correctly. Replaying those
same choices after a change can test source retention and timing. Only a new
independent comparison can qualify another release.
