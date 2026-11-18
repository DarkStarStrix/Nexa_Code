# Nexa_Code

Local codebase search through one MCP tool, `read_evidence`. Ask a natural-language
question and receive bounded, Git-verified source passages with paths, line
numbers, symbol names, blob IDs, resolved commit, server version and route.
No Lab Memory dependency, cloud inference, or external code upload is involved.

```json
{"name":"read_evidence","arguments":{"question":"How does checkpoint restoration work?"}}
```

## Configuration

Use `~/.config/nexa-code/config.toml` (or `NEXA_CODE_CONFIG`):

```toml
default_repo = "nexa"
[repositories.nexa]
path = "/absolute/path/to/Nexa_compute"
```

Run `nexa-code-mcp` as a stdio MCP server. Only `question` is required. Optional
arguments: `repo`, full commit `sha`, repository-relative directory `scope`, and
`max_bytes` (1024–65536, default 8192). Multiple repositories require an explicit
selection or configured default. Each call resolves HEAD once unless SHA is
supplied. Unknown repositories, invalid arguments and failed index preparation
are explicit errors.

## Retrieval contract

Ordinary source questions use general lexical discovery plus normalized symbol
metadata and AST inspection. Operation families guide discovery and filter inverse
save/load mismatches. A bounded same-class field write/read hop can add relevant
consumer context; it is a source-navigation hint, not a proven call sequence.
There are no checkpoint-specific payload keys, method templates or question
allowlists in this source route. The former restoration template has been removed.

`source_evidence` means relevant source was retrieved. It does not mean the whole
question was answered or that the behavior is correct. The response explicitly
sets `coverage_complete`, `runtime_verified`, and `test_relationship_verified` to
false. Multiple APIs can have different policies. Excerpts include context limits.

Exact symbol-location requests can return `definition`; absent or ambiguous
symbols abstain. Explicit test-source searches return cited test code with role `test` and
`test_relationship_verified: false`. A source request can ask for implementation
and tests together. These navigation results never become a behavioral proof.
Explicit proof requests and ambiguous questions asking which test verifies a
behavior use the retained strict relationship publisher. Those return linked
evidence only when a supported behavior proof is established; source proximity
never grants a proof. There is no source-search fallback when proof fails. Unsupported
requests return `insufficient_evidence` with no excerpts. A byte budget that cannot
fit the primary context returns `budget_exceeded` with no split lines. Lower-ranked
source contexts can be omitted to fit the source-search budget.

## Scope and remaining limits

- Committed Git snapshots only: working-directory edits are excluded.
- General source ranking currently verifies Python function and class context.
  Broad cross-language and documentation retrieval remain incomplete.
- This deterministic local lexical/structural engine does not reproduce Augment's
  proprietary semantic model or live working-directory indexing.
- Same-class field relationships do not prove dispatch, invocation order, or causality.
- Proof qualification remains narrow. The 14 inherited legacy test failures are
  individually audited and preserved, not hidden by weakening assertions.
- The frozen evaluation is authored and judged by the implementation agent; it is
  useful reproducible evidence, not independent blind qualification.

The only retrieval-side write is the rebuildable local SQLite index. Source,
experimental datasets, checkpoints and durable stores are never modified.
Default cache: `~/.local/share/nexa-code/nexa-code-index/v1.sqlite`; configure an
absolute `code_index_path` or `NEXA_CODE_INDEX_PATH` to override. Missing snapshots
are indexed internally and can make the first call slower. Built-in sensitive-file
and binary exclusions always apply; TOML exclusions are additive.

## Administration and verification

```sh
nexa-code query 'How does checkpoint restoration work?'
nexa-code index nexa FULL_COMMIT_SHA
nexa-code --config /absolute/path/config.toml serve
```

MCP advertises and accepts exactly `read_evidence`. Other Python functions and
administration commands are not additional MCP endpoints. Reload the MCP process
after package updates; each result includes `server_version` and `retrieval_route`
so a client can detect a stale running implementation.

The repository-backed frozen evaluation and per-case receipts live in the
Nexa_Local project's `artifacts/nexa-code-evaluation-v1` directory. Original
migration evidence remains in `verification/`.

Source excerpts retain complete functions when they fit the requested byte budget. For larger functions, context selection uses whole contiguous Python statements, including complete controlling blocks, and marks the result as truncated. Lower-ranked passages may be omitted to preserve the primary function. The final serialized byte limit remains enforced; an indivisible passage that cannot fit returns `budget_exceeded`.

Query interpretation keeps identifiers separate from verbs, supports private symbols and negated actions, and treats unresolvable CamelCase library names as search terms rather than mandatory definitions. Context selection favors distinct requested symbols and operations. These are source-navigation rules, not runtime or completeness guarantees. Git byte verification, explicit scope parameters and sensitive-file policy remain enforced. Natural-language interpretation and exclusions still have failures in the independent development evaluation. Structural analysis is reused only within a request; Git reads are batched. No embedding model or provider is required.


## Unpromoted qualification candidate

Version 0.5.5.dev3 is a local candidate, not a production qualification. The v4 evaluation in Nexa_Local freezes 300 primary questions and 100 adversarial cases before retrieval. Development results, historical failures, manual source judgments and withheld acceptance are recorded separately. No installed-preview update is authorized by a passing unit test.

Additional typed static witnesses cover literal exceptions, caught diagnostic returns, plain-object field writes, bounded factory/tuple receiver construction and narrow file creation. They do not assert runtime execution or universal behavior. Every consulted causal source and absent dependency lookup is checked against the selected eligible Git tree before publication. Indexed text is verified against the complete dependency blob, including unexcerpted wrappers and package initializers.

Unsupported imports, hooks, constructors, descriptors, branches, mutations and extra claims abstain. Field witnesses require one construction, one modeled method call and one exact assertion. The file witness requires a fresh built-in tmp_path fixture, exact Path normalization, a single supported JSON write and one existence assertion. Its literal model accepts integers of at most 1024 bits and ASCII basename components of at most 128 bytes. It does not establish durability, crash consistency, environmental resource availability or actual test execution. The exception-to-enum blocked-state, repaired filtering and no-launch proof mechanisms remain unqualified.


The v5 candidate separates locating test source from judging test behavior. Test-source navigation never grants a verified implementation relationship. Explicit proof/evidence requests and coordinated truth or verification requests stay on the strict proof route, with no fallback to source results. This intentionally revises the earlier Which-test routing policy; original expectations are retained in the v4 snapshot.

Discovery filters eligible Python source roles before its unique-symbol limit, retains both body and definition spans, and balances title/body pools. Extra excerpts must add requested context or another matching definition. Coordinated action clauses preserve their identifier conjunction within each clause; declared qualified fields require an actual eligible owner/member binding. These mechanisms do not establish completeness or production readiness.
