# Checked engineering decisions

Use this opt-in Python client when one engineering question needs a source-backed answer. The caller chooses the model. The client runs locally and leaves the MCP endpoints, index and installation unchanged.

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
