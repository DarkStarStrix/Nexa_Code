<div align="center">

<img src="assets/brand/nexa-code-hero.png" alt="Nexa_Code — Find the code. Keep the context." width="100%">

# Nexa_Code

**Local code intelligence for engineering decisions**

[Interactive guide](https://darkstarstrix.github.io/Nexa_Code/) · [Quick start](#quick-start) · [Nine MCP tools](#nine-mcp-tools) · [Agent workflow](docs/focused-workflow.md) · [Benchmark explorer](https://darkstarstrix.github.io/Nexa_Code/#benchmarks)

</div>

Nexa_Code helps a coding agent find the implementation behind a behavior, follow calls across files and cite the exact Git lines that support its answer. Each investigation stays on one commit. You can switch worktrees while the agent reads without mixing revisions.

**[Preview 0.6.4.dev1](https://github.com/DarkStarStrix/Nexa_Code/releases/tag/interactive-v0.6.4.dev1)** · [Retrieval results](docs/0.6.4.dev1.md) · **[Stable 0.6.3](https://github.com/DarkStarStrix/Nexa_Code/releases/tag/interactive-v0.6.3)** · [Release notes and verified results](docs/0.6.3.md) · [Automatic worktree maintenance](docs/managed-rebuild.md#keep-active-worktrees-ready)

Start with `investigate` for one engineering decision. Follow the missing link, check the effect and cite the opened lines. Use `review_change` for a committed change or PR. Version 0.6.3 reuses prepared worktrees across restarts, shares unchanged source and defers navigation work for idle checkouts.

[Focused workflow](docs/focused-workflow.md) · [Setup and rollback](docs/managed-rebuild.md) · [Evidence and limitations](docs/decision-evidence.md)

## What that looks like

> If the latest checkpoint is corrupt, can training resume from the previous one?

1. **Find the decision.** Ask for the recovery entry point and the branch that selects a checkpoint. A storage listing alone cannot establish that training can resume.
2. **Trace the effect.** Follow the selected checkpoint into the loader. Check what happens if loading fails after the trainer starts applying state.
3. **Separate the evidence.** Read the recovery contract, inspect the regression test and look for a run record at the same revision. Each answers a different question.
4. **Check the answer.** Cite the decisive conditions, call and effect. If the agent can prove selection but cannot establish successful restoration, report that gap explicitly.

[Walk through the recovery example](docs/developer-workflow.md) · [See a checked answer](experimental/CHECKED_DECISIONS.md)

## Quick start

Use Git 2.29+, a POSIX shell and Python 3.11+ with SQLite FTS5. From a source checkout or the [small public toolkit](https://github.com/DarkStarStrix/Nexa_Code/releases/tag/interactive-v0.6.4.dev1), compare the server with Git grep and GNU or BSD grep in one command. The harness creates a disposable repository. It requires no credentials, model or private index.

```sh
./benchmark
```

Use [the public protocol](benchmarks/public/README.md) to vary the search terms and byte limit. For your own code, use `./nexa-code`. The launcher prepares the pinned dependency on first use. If you downloaded the older [server-only archive](docs/0.6.3.md#install), use `experimental/run -m experimental.managed` instead.

Add the following entry to `~/.config/nexa-code/config.toml`, preserving existing registrations.

```toml
[repositories.example]
path = "/absolute/path/to/checkout"
```

Prepare the selected commit. The default profile is private and local at `~/.local/share/nexa-code/managed/v1`. For a custom profile, pass the same absolute `--home` before the subcommand for both preparation and serving.

```sh
workspace="/absolute/path/to/checkout"
./nexa-code refresh --workspace "$workspace"
./nexa-code health --workspace "$workspace"
```

Use one interactive entry in `~/.codex/config.toml`. Replace the path with the absolute path to this checkout. Keep existing custom registry and profile settings when upgrading.

```toml
[mcp_servers.nexa_code_interactive]
command = "/absolute/path/to/Nexa_Code/nexa-code"
enabled_tools = ["investigate", "review_change", "discover", "inspect", "follow", "connect", "recall", "evidence", "check_decision"]
```

Reload the client and verify version **0.6.4.dev1** for this preview and nine tools. Give `investigate` the absolute registered `workspace`, a specific `question` and `context=[]`. Check the returned SHA against Git. [Prepare approved documents and receipts](docs/managed-rebuild.md) separately.

## Nine MCP tools

| Tool | Use it when you need to… |
|---|---|
| `investigate` | Start a pinned decision or read specific missing lines in the same session. |
| `review_change` | Compare two committed revisions or inspect a local PR diff. |
| `discover` | Start with source or browse candidate definitions. |
| `inspect` | Read exact lines behind a candidate, including guards and effects. |
| `follow` | Find related definitions, callers, tests and alternate paths. |
| `connect` | Trace a particular call and see where its binding remains uncertain. |
| `recall` | Look up the intended behavior in approved Markdown. |
| `evidence` | Find a recorded outcome and check its revision and limitations. |
| `check_decision` | Validate citations against opened code and flag missing or conflicting claims. |

The default navigation budget is **16 KiB per investigation**. Reuse the session to ask for a missing definition, adjacent lines or a test. A preview is a lead. Only directed source reads and inspected lines are available to the decision checker. [Agent instructions](AGENTS.md) cover follow-ups, scope and Git fallback.

## What we measured

**First read at 8 KiB.** On 30 questions about this repository, the preview kept all 3,151 source lines returned by 0.6.3, counting each line once per question. It added 26 required lines and returned 18% more bytes on average. Grep had the fastest median.

| Method | Required lines | Complete | Median | p95 |
|---|---:|---:|---:|---:|
| 0.6.4.dev1 | 88/131 | 17/30 | 27.56 ms | 36.56 ms |
| 0.6.3 | 62/131 | 11/30 | 35.43 ms | 42.56 ms |
| grep | 67/131 | 11/30 | 23.57 ms | 63.15 ms |
| git grep | 67/131 | 11/30 | 35.97 ms | 108.70 ms |

Eighteen questions informed development. On the 12 held back until the build was frozen, the preview returned 33/55 lines versus 29/55 for 0.6.3 and 22/55 for grep. **Every method missed evidence on all six independent cross-file questions.** Check the binding and downstream effect with a targeted follow-up. Moving to 16 KiB added three required lines across the full panel and completed no additional questions.

[Explore the six runs](https://darkstarstrix.github.io/Nexa_Code/#benchmarks) · [Reproduce the comparison](benchmarks/public/README.md#replay-the-published-comparison) · [What changed and what remains open](docs/0.6.4.dev1.md)

**0.6.3 after reopening Codex.** All five prepared worktrees returned the right Git commit. The live client made 18 calls, including a return to the original checkout. Every returned line matched Git, with 170 distinct revision/path/line combinations. No index rebuilt. First visits took 140–233 ms and immediate repeats took 48–87 ms. [See the test conditions, cold preparation cost and storage limits](docs/0.6.3.md#worktree-verification).

**Earlier decision studies.** These measured agent decisions with source citations across three repositories during development of the 0.6.2 workflow. The independent row measures unseen questions. The repeats measure recovery on known questions. These scores predate 0.6.3 and the 0.6.4.dev1 preview.

| Study | Supported | Multi-hop | Direct citations |
|---|---:|---:|---:|
| Focused repeat on panel H | 59/60 | 35/36 | 344/355 (96.90%) |
| Independent panel I | 52/60 | 33/36 | 399/414 (96.38%) |
| Final repeat on panel I | 55/60 | 33/36 | 456/476 (95.80%) |

The independent comparison used Git, the previous interactive workflow and focused investigation with Git fallback. The last repeat started with 60 new answers and blind reviews. The final policy used five tool-free rechecks on the same opened source. This adds model time and does not change the retrieval budget. [Read the methods and remaining gaps](docs/decision-evidence.md#final-local-release).

## Operating boundaries

- **Git owns source identity.** Only committed code is indexed. Inspect local edits separately. Start a new session for a different commit. [Prepare active worktrees](docs/managed-rebuild.md#start-the-managed-server).
- **The agent owns the conclusion.** A valid citation can still be irrelevant. Verify the actual call path and run the tests needed for the change.
- **Retrieval runs locally.** No hosted service is required. Your MCP client controls what it sends to its model. Optional local Supermemory supports document lookup when explicitly configured and requested.

[Setup and rollback](docs/managed-rebuild.md) · [Context collections](experimental/CONTEXT.md) · [Historical pilot](docs/interactive-0.6.md) · [Benchmark suite and HALO](benchmarks/README.md)
