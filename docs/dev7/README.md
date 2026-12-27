# Nexa_Code MCP server · 0.6.1.dev7

This pre-release runs locally over stdio. It gives an MCP client six tools for finding committed source, tracing a call, reading a design rule and checking a recorded outcome. The [stable release](https://github.com/DarkStarStrix/Nexa_Code/releases/tag/interactive-v0.6.0) remains available.

## Install the server

Use a POSIX shell, Git and Python 3.11 or later with SQLite FTS5. The release check used Python 3.14. Download the server archive and its checksum from the [dev7 release](https://github.com/DarkStarStrix/Nexa_Code/releases/tag/interactive-v0.6.1.dev7). Extract into a fresh directory.

~~~sh
shasum -a 256 -c nexa-code-mcp-0.6.1.dev7.tar.gz.sha256
tar -xzf nexa-code-mcp-0.6.1.dev7.tar.gz
cd nexa-code-mcp-0.6.1.dev7
experimental/serve --help
~~~

The archive includes the Python runtime modules for Nexa_Code. Bring your own Python interpreter, repository and approved documents. No cloud service or Supermemory account is required. For a source checkout, follow the [bootstrap instructions](https://github.com/DarkStarStrix/Nexa_Code/blob/interactive-v0.6.1.dev7/README.md#quick-start) first.

Add a repository to `~/.config/nexa-code/config.toml`, preserving any existing entries.

~~~toml
[repositories.example]
path = "/absolute/path/to/checkout"
~~~

Replace the paths below. Choose a tracked Markdown file at the commit being indexed. Keep the context directory private and outside the repository. Each preparation replaces the selected revision's document list, so include every approved path for that revision.

~~~sh
workspace="/absolute/path/to/checkout"
context="$HOME/.local/share/nexa-code/context"
sha=$(git -C "$workspace" rev-parse HEAD)
experimental/run -m nexa_code.cli index example "$sha"
experimental/run -m experimental.navigator.context_index \
  --root "$context" --workspace "$workspace" --repo example --sha "$sha" docs/guide.md
~~~

Configure your MCP client with absolute paths. For Codex, use the following interactive entry in `~/.codex/config.toml`. Preserve any separate `read_evidence` server.

~~~toml
[mcp_servers.nexa_code_interactive]
command = "/absolute/path/to/nexa-code-mcp-0.6.1.dev7/experimental/serve"
args = ["--root", "/absolute/path/to/context"]
enabled_tools = ["discover", "inspect", "follow", "connect", "recall", "evidence"]
~~~

Reload the client. Check that initialization reports `0.6.1.dev7` and all six tools appear. Ask about a condition in the guide with `repo="example"`, the absolute `workspace` and `context=["recall"]`. Check the returned SHA against Git. An empty evidence collection is expected until you prepare [supported receipts](https://github.com/DarkStarStrix/Nexa_Code/blob/interactive-v0.6.1.dev7/experimental/CONTEXT.md).

## Results

The first documentation lookup in a local recovery investigation timed out after code discovery had consumed part of the shared deadline. Dev7 starts the requested context lookup while opening a cold code catalog. It preserves the 165 ms context deadline, discards late results and skips the worker for code-only calls.

In a controlled delay test, dev6 lost both document leads at 197–200 ms. The patch returned both at 146–151 ms. The original live delay was never isolated. After restart, the frozen server returned the implementation, guide and decision index together on the first live attempt.

| Discovery after initialization | Dev6 median / p95 | Patch median / p95 |
|---|---:|---:|
| Cold code + docs | 55.43 / 62.73 ms | 51.59 / 62.83 ms |
| Warm code + docs | 20.40 / 21.44 ms | 20.21 / 24.01 ms |
| Cold code | 43.25 / 45.50 ms | 42.54 / 46.88 ms |
| Warm code | 7.98 / 8.39 ms | 7.85 / 9.33 ms |

The measurements cover one question, 20 samples per cell. Discovery and inspection outputs matched within each mode across 160 pairs after excluding session IDs. Neither build timed out naturally. The final build restored the original warm lookup path after this comparison. These numbers exclude process startup, inspection and agent reasoning. They do not establish a general speedup.

The patch also matched the reference response on the same probe across five worktree revisions. The dev7 source passed 146 tests. The earlier 400-case replay covered the dev5 and dev6 navigation core. Independent cross-repository decision accuracy remains unmeasured for dev7.

## Daily use

Start with one decision and one active checkout. Inspect the effect and failure path. Follow dependencies or use Connect when a binding remains unclear. Request a missing contract with Recall at the same SHA. Distinguish a recorded observation from a test you ran. Check uncommitted changes separately. If you need to roll back, restore the prior launcher and matching collection path.
