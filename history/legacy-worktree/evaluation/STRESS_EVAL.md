# Local retrieval stress replay

Run this on demand when changing candidate selection, pair resolution or abstention. The original historical replay remains available in `evaluation/replay.py`. This separate corpus was pinned against committed source before either arm ran. Once used to tune the engine, the corpus is a regression set. Use unseen families for subsequent generalization claims.

## Run

Use the Lab Memory virtual environment with Nexa_Code installed. Supply a local Git repository containing commit `0671b821283ee2303c9cfcb250e1c27a05a61495` and a code index built for that repository under the registered name `nexa`. These examples start in the installation directory. Building a disposable index avoids changing a live registry or document database.

```bash
REPO=/absolute/path/to/Nexa_compute
SCRATCH=$(mktemp -d)
.venv/bin/python - "$REPO" "$SCRATCH" <<'PY'
from pathlib import Path
import sys
from lab_memory_mcp.config import LabMemoryConfig, RegistrySource
from nexa_code import build_index
repo, scratch = (Path(p).resolve() for p in sys.argv[1:])
cfg = LabMemoryConfig(sources=[RegistrySource("nexa", repo, kind="repository")], db_path=scratch / "unused")
print(build_index(cfg, "nexa", "0671b821283ee2303c9cfcb250e1c27a05a61495"))
PY
.venv/bin/python evaluation/stress_replay.py --repo "$REPO" --db-path "$SCRATCH/unused" --output "$SCRATCH/run.jsonl"
.venv/bin/python evaluation/stress_score.py "$SCRATCH/run.jsonl" > "$SCRATCH/summary.json"
```

A different fixture revision can be passed with `--sha` if its index is available and every labeled blob and line is unchanged. The replay checks membership, scope and gold identity before asking either arm a question. It uses a temporary MCP configuration and a real installed stdio executable. The output path must be new. Raw rows record error, elapsed time, status, ranked positions, cited coordinates and gold roles. Errors remain in the raw output and summary. Interpret any error or unstable outcome before comparing accuracy.

## What the scores mean

Sixteen distinct implementation/test pairs cover serving, statistical evaluation, training, MS/MS shard writing, model registry validation, performance releases and workflow ownership. Each is asked once directly and once in different language. Pair coverage requires both pinned lines in the first two excerpts. First-hit accuracy requires at least one gold line in the first excerpt. Coverage is strict and an adjacent useful line can miss this metric. The two wordings of a family are correlated.

Four inverted premises have a specific contradictory implementation line. Empty abstention and returned counterevidence are separate outcomes. Three scoped operations have no known implementation under the requested scope, three refer to verified code outside that scope, and two ambiguous method names have multiple pinned definitions. An unlinked candidate is distinct from an affirmative pair and from an empty abstention. Ambiguity scores track whether a unique link was claimed, not whether every possible definition was enumerated.

Both arms return up to two excerpts of up to twelve lines with an 8 KiB ceiling. The MCP ceiling includes metadata. Direct Git gets one manually chosen case-insensitive search literal per family, searches the pinned commit, and reads the first eligible occurrence in each of up to two distinct files. The literals are frozen alongside the questions and are never sent to Nexa_Code. Git does not infer relationships; its empty result means the literal was not found. It is a seeded navigation baseline, not an unrestricted engineer using Git interactively. Source-byte verification is outside the timed interval. The Git path shares only the file-eligibility policy with Nexa_Code.

The scorer excludes the first full round, uses the nearest-rank p95 across successful measured calls and reports errors separately. Each measured round uses a seeded shuffled order and alternates arm order. Stability compares exact coordinates, order, status and link presence over measured rounds. One machine, a single sequential client and a synthetically expanded tree do not qualify cold builds, concurrency or independent repositories.

## One-call evidence and local HALO traces

An agent can request `read_evidence` with `compact: true` to receive status, uncertainty and cited source lines in the text view. The full structured result is identical to the default view. Both views use one evidence call.

To trace an agent session, launch the stdio server with `NEXA_CODE_HALO=1 nexa-code-mcp` while HALO Desktop is open. Each evidence request sends one metadata-only tool span to the loopback collector on port 8799. The span contains timing, retrieval status, excerpt count, text bytes and wire bytes. The optional response metadata gives its trace ID. Retrieval status describes the search outcome. The frozen scorer supplies the independent relevance judgment. The server reports unacknowledged spans on stderr at shutdown. It can continue to return evidence when the collector is offline.

For a scored replay, run the command below after preparing the fixture described above. Each MCP row records the text bytes and the trace ID when tracing is enabled. Join the row to HALO by that ID to inspect slow or misleading results without copying questions or source text into telemetry.

```bash
NEXA_CODE_HALO=1 .venv/bin/python evaluation/stress_replay.py --compact \
  --repo "$REPO" --db-path "$SCRATCH/unused" --output "$SCRATCH/halo-replay.jsonl"
.venv/bin/python evaluation/stress_score.py --brief "$SCRATCH/halo-replay.jsonl"
```
