# Local engineering context

Experimental opt-in stdio server for one selected code relationship and a small set of source-backed leads. The default navigator and installed services stay separate. There is no hosted client or automatic capture.

[How Markdown and Supermemory fit together](../docs/developer-workflow.md#how-markdown-and-supermemory-fit-together) walks through a recovery decision and shows how to diagnose a missing rule.

## Prepare locally

From the Nexa_Code development checkout, use the same bootstrapped runtime, configuration and prepared code index as [interactive navigation](README.md). Set NEXA_CODE_INDEX_PATH to the approved active database if required. Replace the example paths with approved, committed documents and supported receipts in your registered repository. Use the same root for preparation and serving.

~~~sh
root="$HOME/.local/share/nexa-code/context-dev"
workspace="/absolute/path/to/checkout"
repo="registered-name"
sha=$(git -C "$workspace" rev-parse HEAD)
experimental/run -m experimental.navigator.context_index \
  --root "$root" --workspace "$workspace" --repo "$repo" --sha "$sha" \
  docs/recovery.md results/preflight.json
experimental/run -m experimental.navigator.context \
  --root "$root" --route-intent
~~~

The last command launches the server. Optionally add --prime "$repo" "$workspace" to restore an existing catalog at startup. Priming restores an existing prepared projection and fails if unavailable. Switching to an unprimed code revision retains the existing navigator's discovery behavior. Stop this instance and return to the default launcher to roll back.

Preparation replaces exactly one local snapshot's allowlist, using an atomic rename after successful construction. Supply the full desired list every time. Each snapshot has its own sidecar. There is no automatic retention or background refresh. Keep this directory private and separate from releases and benchmarks. Limits are 2,000 explicit committed files, 256 KiB each and 32 MiB total input. Git source policy applies. No network, untracked files or linked payloads are read. The command prints the commit, snapshot key and generation.

### Prepare a reviewed shared collection

For a repeatable expansion, keep a private `collection.json` outside the checkout. Use the registered repository name, full Git commit ID and explicit repository-relative paths. Include every approved Markdown document and JSON receipt. Use an empty receipts array when none are approved.

~~~json
{
  "repo": "registered-name",
  "sha": "<full Git commit ID>",
  "documents": ["docs/recovery.md", "docs/platform/runtime.md"],
  "receipts": ["results/preflight.json"]
}
~~~

The reference expansion retains all 36 decision records and pipeline documents and both observations. Its reviewed additions cover retention, model lineage, conventions, operating procedures, runtime architecture, deployment and testing. The resulting 60-document list lives in the private manifest. No directory scan or fixed count determines eligibility.

~~~sh
experimental/run -m experimental.navigator.context_index \
  --root "$root" --workspace "$workspace" --repo "$repo" --sha "$sha" \
  --manifest "$root/collection.json"
~~~

Use a separate development root for a new collection. Supply either the manifest or positional paths. Manifest preparation rejects an incorrect repository or revision, duplicate paths, missing inputs and removal of already indexed paths at that snapshot. Preparation checks committed blobs and supported receipt formats before publication. Serialize preparations for the same root. A new commit has a separate snapshot, so recheck the full list and update its pin before preparing again. Explicit positional paths still allow a deliberate replacement. Keep private manifests out of version control.

## Route one decision

- For code alone keep using discover, inspect and follow. Use existing [selected Connect](CONNECT.md) for a missing binding.
- For documentation call recall with repo, workspace, optional sha and scope, or just the current session, plus a focused topic. For example, use “recovery corruption before state application” instead of “training”. Use history=true for superseded material. A leading status or archive location is only a routing hint. Check the original section before relying on it.
- For operational observations use evidence with the same pin options and a topic. Add backend when known. Only indexed observations with that exact backend can match. A missing record is a gap in this collection. Check failed attempts, explicit limitations, tested revision and environment before making an engineering claim.
- When the caller is known, request only the missing facts in connect. Use the selected line's actual ref. Pass remaining_ms only when a controller knows how much of this same 200 ms round trip remains.

~~~json
{
  "session": "<discovery session>",
  "ref": "<rolling.select ref>",
  "line": 114,
  "mode": "decision",
  "needs": ["binding", "contract", "qualification"],
  "topic": "recovery corruption before state application",
  "limit": 1
}
~~~

The nested trace retains connect.v1 semantics. Read its own gaps independently of the outer gaps. Only the trace establishes static links. Recall and Evidence records are candidates associated by topic, never verified graph edges. Validate their paths, lines and blob identities. Inspect the code branch if the trace is partial. No generated summary counts as evidence.

The default cap is 2,048 structured bytes for standalone providers and 4,096 for decision mode, always bounded by remaining unreserved session bytes. Limit is per provider, 1–4, default 2. A combined call consumes one session call. Budget omissions are explicit. The local timer reserves 35 ms for overhead. It is cooperative, including SQLite progress checks, and cannot preempt every Git read or OS stall. The host still owns the end-to-end timeout.

## Project and historical guidance

Discovery uses shared guidance. For a project-specific decision, call Recall with an exact registry ID in `project` and a focused `topic`. This also works in Connect decision mode when requesting a contract. The ID applies to one call. Shared documents remain eligible within the requested scope. A topic mentioning a project does not opt in. Unknown IDs fail. Use the returned project, SHA, blob and line range to check applicability.

For a project collection add `"registry": "projects/registry.toml"` to the collection manifest and list the approved Markdown paths under `documents`. The registry at the pinned SHA maps project IDs to `documentation_root`, `executable_root` and `lifecycle`. Active and incubating projects require explicit selection. Archived and retired projects also require `history=true`. Missing lifecycle, overlapping ownership and unowned files under `projects/` or `docs/projects/` fail preparation. Check paths outside those namespaces manually against the registry before approval.

For ordinary paths, annotate dated reports and obsolete material in the manifest, for example `"history": {"docs/results.md": "report", "docs/old.md": "superseded"}`. These records require `history=true`. Archive directories and leading status markers also restrict retrieval. An unknown document status establishes no approval. A Markdown report stays in Recall and cannot become an Evidence receipt.

To change membership, prepare the full reviewed manifest offline. For removals build in a fresh context root, verify the new collection and point the launcher there. Keep the prior root for rollback. Requests never build collections. No code index rebuild is needed. Exact matches on distinctive filename words can route to a document. Inspect the cited text before treating it as an answer.

## Supported inputs and enrichment

The development index keeps line matches and separately searches Markdown headings and wrapped paragraphs before the candidate limit. A strong, unambiguous heading can introduce a document. Multiple terms spread across a paragraph can outweigh a weaker single line. Neither path widens the requested scope or opts into history.

Recall returns inclusive Git line ranges and heading ancestry. It groups wrapped prose and list continuations, keeping table rows and fenced example lines separate. If a whole passage cannot fit, check `recall:budget` and narrow the topic or increase the available bytes. Only routed discovery may fall back to a single matching line with sentence boundaries. It marks the row `partial=true` and reports `recall:partial`. Use standalone Recall to check the whole rule before acting. Read neighboring paragraphs when a condition spans multiple blocks. The parser recognizes hash-prefixed headings, not every Markdown dialect.

**Upgrade.** Prepare a new version 4 context collection with the complete approved list. The version changes the snapshot key. Keep the dev3 version 2 collection for rollback. Regenerate snapshot-bound aliases if used. No code index rebuild is required.

Supported JSON observations are NexaCFD runtime preflight v1 with explicit limitations, campaign gate_summary.json with a stop decision, and a local observation fixture with schema nexa.observation.v1 and required subject, backend, run, attempt, check, status, tested_sha and synthetic fields. Supported observation states are passed, failed, interrupted and unknown. No receipt independently proves qualification. When the tested commit is unavailable, revision_match is null.

Optional --aliases accepts a local reviewed JSON manifest with snapshot set to the preparation key, generation set to the unhinted preparation generation, and hints containing path, blob, line and alias. Each hint must resolve to a selected Markdown body line at the same snapshot. This allows offline vocabulary experiments with synthetic terms. It neither calls Supermemory nor accepts its output as fact. Omit --aliases on re-preparation to remove hints. Changed generations invalidate existing context sessions.

## Development check

~~~sh
experimental/run -m unittest experimental.tests.test_collection experimental.tests.test_context experimental.tests.test_passages
experimental/run -m unittest experimental.tests.test_connect
~~~

The following earlier measurements used a private fixture and a separate probe.

### Development measurements

One pinned checkpoint question, four prepared documents, one serial process and 30 alternating pairs on the existing Nexa_Compute index. Times in milliseconds, nearest-rank p95. No model inference, code changes or test execution included.

| Path | Median | P95 | Max |
|---|---:|---:|---:|
| Targeted Connect alone | 25.02 | 29.43 | 32.23 |
| Standalone Recall | 28.48 | 30.65 | 30.84 |
| Standalone Evidence, no match | 9.70 | 10.89 | 11.67 |
| Standalone Evidence, CFD preflight | 38.55 | 48.62 | 51.85 |
| Selected combined request | 45.70 | 58.07 | 62.03 |
| Discovery and combined request | 59.76 | 83.85 | 98.04 |
| Discovery and separate requests | 78.78 | 91.57 | 96.30 |

Primed initialization took 182.24 ms separately. An earlier unprimed run exceeded 200 ms once at 261.38 ms including discovery. Priming moves catalog restoration to initialization. The 24.1% median reduction is for this lookup only. Different tools and match counts, unprepared snapshots, short sessions, and other repositories may behave differently. The desktop transport, held-out decision quality, historical suite and release gates remain unqualified.

## Route an engineering question on the first page

Start the experimental context server with `--route-intent`. This leaves the installed navigator unchanged. For a new discovery with at least 2,048 available request bytes, the router recognizes explicit documentation, design, policy and rationale cues, or recorded outcomes such as receipts and preflight. It attaches a `context` object to the first reply. Subsequent calls reuse the session normally. An ordinary symbol query does not trigger a documentation search.

For example, ask “Under the rolling recovery ADR, when may select fall back to an earlier checkpoint, and how is the rollback distance calculated?” Start with compact discovery, a 3,700 byte first-page budget and 2,560 bytes reserved for inspection. The router allocates up to 45% of the first page (at most 2,048 bytes) for context before code discovery. It can use any remaining space after packing code. The combined reply consumes one call and is charged once. Inspect the implementation and cite the contract separately. If the returned passage covers a different rule, use a targeted recall request. Verify scope, commit and historical status before relying on the result.

### Choose the next call from the remaining question

With `--route-intent`, the first discover accepts an optional `context` array. Omission keeps automatic routing. An explicit choice overrides keyword matching. A nonempty choice requires at least 2,048 bytes on the first page. Keep the same session for follow-ups and leave one call for source inspection.

| Decision | First discovery | Continue only if needed |
|---|---|---|
| Which function implements this policy? | `context=[]` | Inspect a clear match. Follow guide or related for missing definitions. |
| Does the implementation honor the contract? | `context=["recall"]` | Compare the quoted rule with inspected code. Use targeted recall for a missing clause. |
| Did a backend pass a check? | `context=["evidence"]` | Filter evidence by backend. Check tested revision, status and synthetic flags. |
| Does the recorded run demonstrate the documented behavior? | `context=["recall","evidence"]` | Check both sources against the actual binding and revision. Report unresolved differences. |

If the only unknown is a Python call target, use connect on the inspected caller ref and line. If a contract or qualification is also missing, use decision mode to request it alongside the binding. Skip discovery entirely for standalone documentation or receipt questions with a known pin. Stop when the decision is supported. A missing receipt leaves execution unverified.

### Optional local Supermemory reranking

Configure both `--memory-port` and `--memory-key-file` independently of automatic routing. Use a trusted IPv4 loopback service with telemetry disabled, local providers and a private key file. Only an explicit `recall` request with `memory=true` can send its topic. Use this for unresolved vocabulary or rationale when there are competing local passages. Discovery, combined Connect, ordinary Recall and the remaining tools never query Supermemory. Scoped requests stay local to the index. The client never uploads documents or follows redirects.

~~~json
{"session":"0123456789abcdef01234","topic":"rolling recovery rollback distance","memory":true,"limit":2}
~~~

Replace the example session with the discovery handle. Memory cannot widen scope, enable history, or recover documents outside the verified candidate pool. If no passage matches, narrow or rephrase the local topic and check the allowlist.

Prepare the sidecar first. Its CLI prints the commit, snapshot key and generation. The namespace is `nexa-<first 24 hex of snapshot key>-<first 32 hex of generation>`. For the local v0.0.9 server, ingest the same approved committed Markdown into that namespace with `POST /ns/<namespace>/document` and JSON fields `content` and `taskType="superrag"`. Verify the returned ID, wait for `system.status="done"`, and compare the document content against Git. Keep receipts, private keys, answers and grading materials outside the document store. Changing the allowlist or commit requires a new namespace.

Recall checks up to eight local candidates before applying the output limit. With at least two candidates and enough time, it requests four hybrid results. A chunk can influence order only through a complete trimmed Git quote of at least 12 characters. Only verified local passages appear in the reply. The top-level `memory` field reports `reordered`, `confirmed_order`, `no_match`, `scope_excluded`, `disabled`, `no_alternatives`, `deadline` or `unavailable`. A miss or service error preserves local order. The socket timeout is at most 90 ms per blocking operation. The overall deadline is cooperative and an overrun can still yield E_TIMEOUT. Omit the memory flags for fully offline operation.

### Pending three-repository comparison

Compare the previous local router with adaptive navigation on the same 60 paired documentation and code decisions across Nexa_Compute, Nexa_inference and Nexa_Code. Pin commits, allowlists, model, byte budgets and call limits. Keep attempts isolated and grade blind. Record complete decisions, citation precision, paired gains and losses, p50/p95 tool latency, requests over 200 ms, bytes, calls and optional memory use. Separate model time from tool latency. Track whether reranking changed a citation. Attribute any overall gain to the workflow unless an identical adaptive control with memory disabled also runs. These are planned checks. Earlier timings above cover a different build.
