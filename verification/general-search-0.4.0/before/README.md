# Nexa_Code

Standalone local code evidence MCP. No Lab Memory package, document ingestion,
PDF dependencies, notes, Obsidian export, or cloud inference.

The MCP server exposes exactly one tool:

```json
{"name":"read_evidence","arguments":{"question":"Where is HostInventory defined?"}}
```

Configure a repository allowlist in `~/.config/nexa-code/config.toml`:

```toml
default_repo = "nexa"

[repositories.nexa]
path = "/absolute/path/to/Nexa_compute"
```

Run `nexa-code-mcp` as a stdio MCP server. Set `NEXA_CODE_CONFIG` to select another
TOML config. Optional tool arguments are `repo`, full commit `sha`, repository-relative
`scope`, and `max_bytes` (1024–65536; default 8192). Unknown repositories, invalid
arguments, unavailable commits, and failed index preparation are errors.
Multiple repositories require `default_repo` or an explicit `repo`.

Each call resolves HEAD once unless a full SHA is supplied. Missing snapshot indexes
are prepared internally; a first call on a large repository can take time. Only
committed eligible regular text files are searched. Local uncommitted edits are
excluded. The source repository is never modified. The only retrieval-side write
is a rebuildable local SQLite cache. Queries do not contact remote services.

Results include repository, resolved commit, exact paths, line numbers, blob IDs,
and bounded excerpts. Existing conservative relevance and implementation/test
relationship checks remain in force. Insufficient evidence is returned explicitly;
ambiguous class definitions are not arbitrarily selected. Retrieval is static
source evidence and does not establish runtime success or scientific validity.

The cache defaults to `~/.local/share/nexa-code/nexa-code-index/v1.sqlite`.
Set `code_index_path` in TOML or `NEXA_CODE_INDEX_PATH` to an absolute path to override.
A cache is specific to repository identity, commit, Python extraction version and
exclusion policy. Exclusion rules always include the built-in sensitive-file and
binary-file policy; TOML `ignore_dirs`, `ignore_names`, `ignore_exts` add exclusions.

Administrative commands remain local CLI operations:

```sh
nexa-code query 'Where is HostInventory defined?'
nexa-code index nexa FULL_COMMIT_SHA
nexa-code --config /absolute/path/config.toml serve
```

The Python retrieval/navigation APIs remain internal building blocks; only
`read_evidence` is advertised or callable through MCP.

Migration verification: `verification/comparison.json` records the copied engine
suite comparison. Both baseline and extraction ran 137 tests, with the same 9
failures and 5 errors; these inherited retrieval gaps remain unresolved. The new
standalone contract suite passes 8 tests. Legacy document, administration, telemetry
and multi-tool MCP contracts are outside this replacement. Original work and
durable stores are retained; migration changes the active runtime, not their contents.

Checkpoint restoration walkthroughs
-----------------------------------

A bounded implementation-question route can return `partial_evidence` for the
checkpoint payload contract implemented by `resume_from_checkpoint` and the same
class's `fit` state loads. Candidate paths come from the commit index; validation
uses ASTs parsed from policy-eligible, hash-verified Git blobs. The route checks
model and progress assignments, strict flag forwarding, the optimizer-reset
condition, and ordered optimizer/scheduler state loads. Ambiguous or changed
contracts abstain. A byte budget failure returns no truncated evidence.

The result identifies its API variant and reports per-facet coverage. Missing-file
handling remains unresolved in these excerpts; a strict load call alone does not
prove incompatible-state failure behavior. This is static source evidence, not
a test/implementation proof or a repository-wide resume guarantee. Questions asking
for tests or adding unsupported qualifiers continue through the existing strict
evidence gates. `read_evidence` remains the only MCP tool.
