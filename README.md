<div align="center">

<img src="assets/brand/nexa-code-hero.png" alt="Nexa_Code — Find the code. Keep the context." width="100%">

# Nexa_Code

**Local code intelligence for engineering decisions**

[Quick start](#quick-start) · [Seven MCP tools](#seven-mcp-tools) · [Developer guide](docs/developer-workflow.md) · [Release notes](docs/0.6.1.md) · [Benchmarks](benchmarks/README.md)

</div>

Nexa_Code helps a coding agent find the implementation behind a behavior, follow calls across files and cite the exact Git lines that support its answer. Each investigation stays on one commit. You can switch worktrees while the agent reads without mixing revisions.

**Stable 0.6.1** brings the checked-decision workflow from dev19 to the interactive MCP server. The agent can now check an answer against the lines it actually opened, report gaps and correct a missing outcome without rewriting supported findings.

**Managed 0.6.2.dev4** adds `investigate` and `review_change` for local use. The [focused workflow](docs/focused-workflow.md) explains how to start with a single likely owner, open missing evidence together and verify a decision. See [setup and rollback](docs/managed-rebuild.md) and [measured results](docs/decision-evidence.md) for the distinction between the installed server and the evaluated agent workflow. The seven-tool launcher remains available.

## What that looks like

> If the latest checkpoint is corrupt, can training resume from the previous one?

1. **Find the decision.** Ask for the recovery entry point and the branch that selects a checkpoint. A storage listing alone cannot establish that training can resume.
2. **Trace the effect.** Follow the selected checkpoint into the loader. Check what happens if loading fails after the trainer starts applying state.
3. **Separate the evidence.** Read the recovery contract, inspect the regression test and look for a run record at the same revision. Each answers a different question.
4. **Check the answer.** Cite the decisive conditions, call and effect. If the agent can prove selection but cannot establish successful restoration, report that gap explicitly.

[Walk through the recovery example](docs/developer-workflow.md) · [See a checked answer](experimental/CHECKED_DECISIONS.md)

## Quick start

Use Git, a POSIX shell and Python 3.11+ with SQLite FTS5. From a source checkout, run the following once. The interactive server uses a pinned runtime under `experimental/`. The root Python package is historical.

```sh
python3 -I -B experimental/bootstrap.py
experimental/serve --help
```

Add your checkout to `~/.config/nexa-code/config.toml`. Preserve any existing entries.

```toml
[repositories.example]
path = "/absolute/path/to/checkout"
```

Index the commit you plan to investigate. Keep the context directory private and outside the checkout.

```sh
workspace="/absolute/path/to/checkout"
sha=$(git -C "$workspace" rev-parse HEAD)
mkdir -p -m 700 "$HOME/.local/share/nexa-code/context"
experimental/run -m nexa_code.cli index example "$sha"
experimental/run -m experimental.prepare --repo example --sha "$sha"
```

For Codex, configure the interactive server in `~/.codex/config.toml`. Substitute absolute paths, including your home directory. Keep any separate `read_evidence` registration.

```toml
[mcp_servers.nexa_code_interactive]
command = "/absolute/path/to/Nexa_Code/experimental/serve"
args = ["--root", "/absolute/path/to/context"]
enabled_tools = ["discover", "inspect", "follow", "connect", "recall", "evidence", "check_decision"]
```

Reload the client and verify that initialization reports **0.6.1** and seven tools. Ask a question about your checkout using `repo="example"`, its absolute `workspace`, `read="seed"` and `context=[]`. Check that the returned SHA matches Git. [Prepare approved documents and receipts](experimental/CONTEXT.md#prepare-locally) when you need them.

## Seven MCP tools

| Tool | Use it when you need to… |
|---|---|
| `discover` | Start with source or browse candidate definitions. |
| `inspect` | Read exact lines behind a candidate, including guards and effects. |
| `follow` | Find related definitions, callers, tests and alternate paths. |
| `connect` | Trace a particular call and see where its binding remains uncertain. |
| `recall` | Look up the intended behavior in approved Markdown. |
| `evidence` | Find a recorded outcome and check its revision and limitations. |
| `check_decision` | Validate citations against opened code and flag missing or conflicting claims. |

The default navigation budget is **16 KiB per investigation**. Reuse the session to ask for a missing definition, adjacent lines or a test. A preview is a lead. Only directed source reads and inspected lines are available to the decision checker. [Agent instructions](AGENTS.md) cover follow-ups, scope and Git fallback.

## What we measured

A development evaluation across three repositories tested the **agent plus the checked-answer workflow** on 60 reused questions.

| Measure | Result |
|---|---:|
| Supported decisions | 59/60 |
| Supported decisions requiring multiple steps | 35/36 |
| Direct citations | 297/359 (82.7%) |
| Answer generation, p95 | 6.96 s |

Citation precision varied by repository and fell to 74% in one. These results describe a development panel with reused reviews. They do not establish accuracy on unseen projects or measure the latency of the new MCP endpoint. [Review method and limitations](experimental/CHECKED_DECISIONS.md#development-results) · [Earlier retrieval comparisons](docs/dev18/README.md#results)

## Operating boundaries

- **Git owns source identity.** Only committed code is indexed. Inspect local edits separately. Start a new session for a different commit. [Prepare active worktrees](experimental/README.md#prepare-active-worktrees).
- **The agent owns the conclusion.** A valid citation can still be irrelevant. Verify the actual call path and run the tests needed for the change.
- **Retrieval runs locally.** No hosted service is required. Your MCP client controls what it sends to its model. Optional local Supermemory supports document lookup when explicitly configured and requested.

[Setup and rollback](docs/0.6.1.md) · [Context collections](experimental/CONTEXT.md) · [Historical pilot](docs/interactive-0.6.md) · [Benchmark suite and HALO](benchmarks/README.md)
