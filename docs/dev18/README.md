# Nexa_Code MCP server · 0.6.1.dev18

This pre-release runs locally over stdio. It gives an MCP client six tools for finding committed source, tracing a call, reading a design rule and checking a recorded outcome. The [stable release](https://github.com/DarkStarStrix/Nexa_Code/releases/tag/interactive-v0.6.0) remains available.

## Install the server

Use a POSIX shell, Git and Python 3.11 or later with SQLite FTS5. The release check used Python 3.14. Download the server archive and its checksum from the [dev18 release](https://github.com/DarkStarStrix/Nexa_Code/releases/tag/interactive-v0.6.1.dev18). Extract into a fresh directory.

~~~sh
shasum -a 256 -c nexa-code-mcp-0.6.1.dev18.tar.gz.sha256
tar -xzf nexa-code-mcp-0.6.1.dev18.tar.gz
cd nexa-code-mcp-0.6.1.dev18
experimental/serve --help
~~~

The archive includes the Python runtime modules for Nexa_Code. Bring your own Python interpreter, repository and approved documents. No cloud service or Supermemory account is required. For a source checkout, follow the [bootstrap instructions](https://github.com/DarkStarStrix/Nexa_Code/blob/interactive-v0.6.1.dev18/README.md#quick-start) first.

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
command = "/absolute/path/to/nexa-code-mcp-0.6.1.dev18/experimental/serve"
args = ["--root", "/absolute/path/to/context"]
enabled_tools = ["discover", "inspect", "follow", "connect", "recall", "evidence"]
~~~

Reload the client. Check that initialization reports `0.6.1.dev18` and all six tools appear. Ask about a condition in the guide with `repo="example"`, the absolute `workspace` and `context=["recall"]`. Check the returned SHA against Git. An empty evidence collection is expected until you prepare [supported receipts](https://github.com/DarkStarStrix/Nexa_Code/blob/interactive-v0.6.1.dev18/experimental/CONTEXT.md).

## Use directed reads

For code, call `discover` with `read="seed"`, `context=[]`, the repository, workspace, a specific question and `max_bytes=16384`. Inspect the exact source returned. If a guard is clipped, reuse the session with `read="after"`, the excerpt index in `at` and a question about the missing effect. Use `code` for a missing definition or `test` for an assertion. Stop once the requested facts are supported. Cite only the lines that establish them. See the [read contract](../../experimental/README.md#directed-reads-dev18-experiment).

## Results

One local code-only replay of 60 previously graded questions across three pinned repositories, with 233 required path, line and text matches. Each row covers the same questions. Complete means all required lines were seen. Excerpt precision counts excerpts overlapping a nonblank reference support line.

| Budget | Workflow | Complete | Exact lines | Excerpt precision | Mean bytes | Request / session p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 8 KiB | dev7 | 24 | 139 | 70/389 | 7,701 | 46.03 / 56.46 |
| 8 KiB | dev18 first read | 28 | 152 | 78/363 | 5,488 | 77.69 / 77.69 |
| 8 KiB | dev18 directed | 51 | 212 | 123/448 | 6,840 | 68.02 / 81.24 |
| 16 KiB | dev7 | 24 | 142 | 73/480 | 9,606 | 38.25 / 51.37 |
| 16 KiB | dev18 first read | 31 | 160 | 84/446 | 6,617 | 79.66 / 79.66 |
| 16 KiB | dev18 directed | 55 | 220 | 136/543 | 8,213 | 64.22 / 82.51 |

Dev7 used compact discovery and inspection up to 14 lines either side of previews. Dev18 replayed up to three agent-selected follow-ups from the sealed study. First-read figures use the initial response from the same session. All 120 directed sessions reproduced the recorded pages and byte counts. Warm stdio timing excludes indexing, model time and grading. Different navigation strategies limit attribution. Dev7 had no new agent or blind grade.

At 16 KiB directed reads retained every dev7 hit. At 8 KiB they lost three lines and one complete case. The first read alone lost 12 and 10 lines at 8 and 16 KiB respectively. Keep dev7 available for comparison.

The separate blind study found 51/60 and 54/60 supported dev18 decisions, with zero confidently wrong answers observed. Direct citation precision was 142/183 (77.6%) and 153/195 (78.5%). **The 85% citation gate remains open.** These samples cannot establish production reliability.

## HALO

The archive includes the [local adapter and setup instructions](../../benchmarks/README.md). Install halo-engine 0.3.5 separately for offline analysis of a compatible sealed study. HALO stays outside the MCP request path. The package excludes private inputs, grades, repositories and indexes. Run the self-contained checks with `experimental/run -m unittest discover -s benchmarks -t .` and `experimental/run benchmarks/audit/check_directed.py`. Historical replay and grading review require private fixtures.
