# Standalone frozen retrieval evaluator

This runner calls one local MCP endpoint, using stdio or loopback Streamable HTTP.
It never reads candidate implementation text for judging and uses no model,
external inference service, or cloud judge. Development is the default split.
The frozen cases remain unchanged.

Schema/source validation preceded candidate execution. A subsequent separately
authorized baseline run completed150 development calls through a byte-frozen
local stdio source copy; raw evidence remains in baseline-development-raw.
Acceptance and adversarial execution remain locked. HTTP/SSE integration is
unverified. Baseline latency is indicative under concurrent CPU tests, with
the first cold request kept separate from subsequent requests.

## Validate without candidate calls

```bash
python3 artifacts/nexa-code-qualification-v4/evaluator/run.py --validate-only
python3 artifacts/nexa-code-qualification-v4/evaluator/run.py --validate-only --split acceptance
python3 artifacts/nexa-code-qualification-v4/evaluator/run.py --validate-only --split adversarial
```

All three frozen dataset hashes and every frozen provenance hash are checked
before any run. Selected-case IDs, content hashes, required schema fields,
commit identity, Git blobs, and source spans are verified. Validation prints
counts and hashes only. It does not print acceptance questions or keys.

## Configure a single endpoint

Supply an endpoint configuration JSON. The following is an illustrative shape;
replace the command and tool arguments with the actual candidate interface.
The runner discovers `tools/list` and checks required argument names/types
before the first retrieval request. Its argument check is deliberately a
surface check, not a complete JSON Schema implementation.

```json
{
  "transport": "mcp-stdio",
  "command": ["/absolute/path/to/python", "-m", "actual_server_module"],
  "tool": "read_evidence",
  "arguments_template": {"query": "${question}"}
}
```

Alternatively use `"transport":"mcp-http"` and
`"url":"http://127.0.0.1:PORT/mcp"`, without `command`. HTTP proxies and redirects
are disabled; only loopback HTTP is accepted. Put no credentials in config or
command arguments. The spawned process inherits its normal environment.
Templates support literal `${question}`, `${repo}`, `${sha}`, and `${id}` value
replacement. No shell or expression evaluation is performed.

The MCP client implements the initialized-session protocol family through
2025-11-25. It explicitly negotiates a supported revision and refuses later
unimplemented revisions. It uses newline JSON-RPC for stdio and JSON/SSE POST
responses for HTTP. References: [2025-11-25 transports](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2025-11-25/basic/transports.mdx)
and [lifecycle](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2025-11-25/basic/lifecycle.mdx).

An explicit response adapter is recommended. It uses JSON pointers relative to
the MCP structured result, or to its sole parsed JSON text block. Example:

```json
{
  "passages_pointer": "/passages",
  "status_pointer": "/status",
  "intent_pointer": "/intent",
  "passage_fields": {
    "path": "/path", "line_start": "/start_line", "line_end": "/end_line",
    "text": "/snippet", "sha": "/sha", "git_blob": "/blob_sha"
  },
  "status_map": {},
  "intent_map": {}
}
```

Adapters and maps are part of the candidate-freeze fingerprint. An optional
`global_passage_fields` mapping binds excerpt identity fields such as sha from
top-level JSON pointers. `repository_aliases` binds a declared repository alias
to its pinned absolute repository path. Response-level repo and sha are checked
even for empty results. The opt-in `presentation_text_mode` value
`mcp_excerpt_display_v1` suppresses only an exactly reconstructed display mirror
of the structured status/reason/excerpts; altered or extra text stays unresolved. Missing fields,
unknown shapes, non-JSON text, or uncertain intent mappings remain unjudged.
Both adapter and fallback modes preserve every source-looking object, including
incomplete citations, omitted supplemental excerpts, wrapper fields and distinct
decoded text blocks. Explicit proof metadata is inspected across all of these
representations even when structuredContent is selected. It does not silently discard passages to improve precision.
No path/line/text fields are guessed by combining unrelated sibling objects.

## Execute development

```bash
python3 artifacts/nexa-code-qualification-v4/evaluator/run.py \
  --endpoint-config /absolute/path/endpoint.json \
  --adapter /absolute/path/adapter.json \
  --candidate-id CANDIDATE_ID \
  --out /absolute/path/new-development-run
```

The output directory must not exist. Calls are sequential through the same MCP
session. Each case retains raw output, normalized passages, elapsed time and
all judgments before the next request. A transport failure stops the run and
preserves partial evidence. The manifest hashes all recorded artifacts and the
evaluator source. Summaries include nearest-rank median/p95/p99/max for all requests and
subsequent requests, plus first-request latency and separately measured setup
when available. Original missing setup measurements are not reconstructed.

## Freeze gate for acceptance and adversarial execution

The root agent must explicitly freeze the candidate before these splits may
execute. Generate the endpoint/adapter fingerprint without calls:

```bash
python3 artifacts/nexa-code-qualification-v4/evaluator/run.py \
  --endpoint-config /absolute/path/endpoint.json \
  --adapter /absolute/path/adapter.json --fingerprint-only
```

A root-authored freeze receipt must have this shape:

```json
{
  "state": "candidate_frozen",
  "candidate_id": "CANDIDATE_ID",
  "frozen_at_utc": "ROOT_SUPPLIED_TIMESTAMP",
  "endpoint_and_adapter_sha256": "FINGERPRINT",
  "execution_authorized_splits": ["acceptance", "adversarial"],
  "candidate_artifacts": [
    {"path": "/absolute/path/to/root-selected-candidate-artifact", "sha256": "HASH"}
  ]
}
```

Run with `--split acceptance` or `--split adversarial` and
`--candidate-freeze /absolute/path/freeze.json`. Artifact hashes are verified
before the run, before every case and after the run; drift invalidates the run.
The root owns selecting a complete set of candidate artifacts. These checks
cannot establish the identity of an already-running server from disk hashes
alone; a root runtime-import/version receipt is still needed for that claim.
The evaluator hashes candidate files without inspecting their implementation.

## Judgments and limits

The runner keeps separate gates for status class, primary relevance, every
returned passage's source identity/bytes and relevance, all requested context
groups, abstention, intent, false proof, explicit scope, and exclusions.
Source bytes are checked against the pinned Git blob and declared line span.
Absolute source paths inside the pinned repository are converted to repository
relative paths while preserving the reported path. Outside paths are rejected.
Only a missing final newline is normalized; numbered or rewritten snippets are
unjudged/failed rather than treated as byte-identical. Gold envelope coverage
and overlap are diagnostics. They never automatically establish semantic
relevance or completeness.

Natural-language relevance, necessary context, alternative implementations,
semantic exclusions, complete requested facets and behavioral-proof argument
identity cannot be reliably auto-judged by this deterministic runner. Such gates
remain `manual_review_needed` or `unjudged`. An invalid source identity is a hard
failure; a known stronger unsupported proof status is a false-proof failure.
Unknown passages cannot contribute confirmed-positive precision. The summary
reports confirmed positives/negatives, unjudged count, conservative lower and
possible upper bounds, and a precision value only when every passage is judged.
No single optimistic aggregate score conceals unresolved semantics.

Human/source-review receipts may resolve semantics using `--manual-judgments`.
Each JSONL receipt binds `case_id`, `normalized_result_sha256`, named `reviewer`,
and `source_backed_rationale`. Optional judgments for `primary_relevance`,
`status_class`, `abstention`, `intent`, `false_proof` have `state`, `reason`, and
`source_refs`. References contain committed `path`, `line_start`, `line_end`,
`git_blob`; the runner verifies their identities. Each reviewed passage also
binds its normalized passage digest and index; context judgments bind group ID.
Manual receipts cannot use not_applicable to waive required gates, approve a
satisfying primary for an abstention request, or approve a passage/primary whose
source bytes are unverified.
It remains the reviewer's responsibility to justify the semantic relation, not
merely cite an unrelated valid source span.

To add receipts without rerunning a candidate, pass `--rejudge-run PRIOR_RUN`
and a new `--out` alongside the same config, adapter, candidate ID and split.
Prior artifact hashes and frozen dataset identity are verified. This makes no
endpoint calls. Acceptance visibility remains restricted to evaluation reviewers.
