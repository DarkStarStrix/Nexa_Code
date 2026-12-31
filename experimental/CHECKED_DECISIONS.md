# Checked engineering decisions

The [0.6.1 server](../docs/0.6.1.md) exposes `check_decision` over MCP. You can also use the Python client directly. Neither makes model calls.

## Check an answer over MCP

1. Start with `discover(read="seed", context=[])` or open candidates with `inspect`. Include the question, registered repository and workspace on initial discovery. An ordinary preview, a document hit or a suggested location cannot authorize a code citation.
2. Call `check_decision` with only the returned `session`. The reply maps each visible range to a letter, path and inclusive line numbers. It returns a packet ID and drafting instructions without repeating the source.
3. Submit the same session and packet with a JSON **string** in `draft`. Give each requested outcome its own name. Each answer contains limiting lines, public proof and one sentence. Put decisive limits in the proof too. Use `null` for a missing result.

For example, suppose the label map includes `["A","app.py",1,2]` and line 2 reads `return value`. The MCP arguments could look like this.

```json
{
  "session": "<session from discovery>",
  "packet": "<packet from check_decision>",
  "draft": "{\"outcomes\":{\"return value\":[[],[\"A2\"],\"The function returns its input.\"],\"caller behavior\":null}}"
}
```

Review `decision.citations`, `audit.checks` and `audit.gaps`. If the opened lines already answer a gap, resend the same draft and packet with a JSON string in `correction` following the returned `repair` instructions. Only unresolved slots can change. If you need more code, read it first and request a new packet. New source invalidates old packets.

The checker uses only the session's opened lines. It does not search Git for more evidence. The labeled packet has its own 16 KiB limit, including the question and labels. Narrow the investigation if it does not fit. Each draft or correction is limited to 8,192 UTF-8 bytes. The checker cannot detect every missing outcome or prove arbitrary claims.

## Python client

Start with a question, the repository and commit, and the source lines you actually opened. Keep the condition, the implementation it selects and the effect together. For each requested outcome the model supplies limiting lines, direct citations and one sentence, or an explicit gap. A separate validator checks source visibility, malformed references and selected contradictions. Human or model review still has to decide whether the evidence proves the answer.

## Try it without a model

From this checkout run the following. The example reads a committed function and submits a fixed reply to demonstrate the format. It makes no network requests.

```sh
python3 -I -B experimental/bootstrap.py
experimental/run - <<'PY'
import json
from pathlib import Path
import subprocess
from experimental.decision_context import prepare

root = Path.cwd()
sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
path = "experimental/checked_decision.py"
text = subprocess.check_output(["git", "show", f"{sha}:{path}"], text=True)
lines = text.splitlines()
first = next(i for i, line in enumerate(lines, 1) if line.startswith("def _named("))
rows = [[path, first, first + 2, "\n".join(lines[first - 1:first + 2])]]
view = prepare(
    "How does _named handle an empty object?", rows,
    repo="example", root=str(root), sha=sha,
).checked_decision()
print(view.prompt)

# Stand-in for a model reply to this particular three-line excerpt.
raw = json.dumps({"outcomes": {"empty": [
    [], [f"A{first + 1}-A{first + 2}"], "An empty object returns None."
]}})
decision, audit = view.submit(raw)
assert not audit["gaps"]
print(decision)
PY
```

For a real investigation, give the pinned rows to `prepare`. The row format is `[path, first_line, last_line, text]` with inclusive one-based line numbers. Verify the text against the selected revision before passing it in. The packet can also include a bounded local Git lookup for a contract or an implementation. Inspect `view.payload` before sharing private source with any service.

Send `view.prompt` to your chosen model and pass its JSON reply to `view.submit(raw)`. Use the returned decision for the answer and the audit for unresolved facts and links. When `view.unresolved(raw)` returns a review, only the missing results can be replaced. Multiple missing named outcomes require matching names. Reject malformed replies. Keep any remaining gap visible.

## Development results

On a reused 60-question panel across three repositories, reviewers supported 59 decisions, including 35 of 36 multi-hop decisions. They credited 297 of 359 citations as direct. The original run rejected three responses that omitted an outer JSON key. The final decoder preserved the same evidence checks and accepted the three complete maps. The comparison reused 57 unchanged blind reviews and regraded the other three. The measured answer-generation p95 was 6.96 seconds. It excludes evidence retrieval and grading.

One repository scored 74.0% direct citations. The development targets of 80% per repository and 6.52 seconds p95 for generation remain open. The public package reproduced the prompts and checked answers from the saved inputs. These measurements cover the development panel only.
