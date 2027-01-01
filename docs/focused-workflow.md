# Focused investigations with Nexa_Code

Start with **one engineering decision**. The next call should answer a specific missing fact. Stop when the answer is supported, even if more files are available.

## Working across worktrees

1. **Pin the decision.** Start `investigate` with the absolute checkout, a question and `context=[]`. Compare the returned SHA with `git -C "$workspace" rev-parse HEAD`. For a historical question compare with the requested pin instead. If you change checkouts or need a newer commit, start a new session.
2. **Choose the cheapest useful read.** For a lookup, stop when the owner and requested statement are clear. For a change, trace the caller, binding, condition and downstream effect. For a high-impact change, also trace an adverse path and the assertion that would catch it.
3. **Handle gaps deliberately.** A deferred row is an alternative you can open. If a response has a `resume` token, keep the first evidence, wait for `retry_ms` and send the token alone. If preparation fails, check `health` for that checkout. Read the missing lines from Git at the same SHA when permitted. Never silently use another checkout's index.
4. **Return a decision the developer can check.** State what happens, the smallest set of citations that connects the cause to the effect, what you ran and any remaining risk. Keep intended behavior, source behavior and observed results separate. Recheck HEAD and the local diff before editing.

## Choose a starting point

| What you know | Best first read | What to check |
|---|---|---|
| File and statement | `investigate` with `path` and either `literal` or an inclusive `start` and `end` | A literal returns one occurrence. Check who consumes it. |
| Exact Python definition | `investigate` with `symbols` | Include the full dotted path from the repository root, including `src` if present. A bare name may match several owners. |
| Behavior with one likely owner | `investigate` with `initial_files=1` | Read the condition and effect. The first file may be a test. |
| Competing implementations | Omit `initial_files` or browse candidates with `discover` | Find the factory, config override or import that selects the active implementation. |
| Proposed change | `review_change` with `repo`, full local `base` and `head`, and `comparison` | `pr` starts at the merge base. `direct` compares both trees. Check consumers outside the diff. |

For a new investigation, supply the absolute registered worktree and a question. Check the returned repository, SHA and scope. An explicit SHA overrides the worktree HEAD. Start over if the desired commit changes. Check local edits separately. The index represents committed files.

## Example · Can training survive a corrupt checkpoint?

Separate the decision to **select** a previous checkpoint from the ability to **resume** using it. Find the actual workflow first. If the caller is the LLM adapter and the selector is known, try this request.

```json
{
  "workspace": "/absolute/path/to/registered/worktree",
  "scope": "nexa_train/adapters/llm",
  "question": "In the LLM adapter, how does latest_checkpoint choose a step file and what if none qualify?",
  "context": [],
  "initial_files": 1,
  "declarations": "python"
}
```

Use `declarations` on initial natural-language Python discovery only. It can add class and import lines, a compact local constructor assignment or an adjacent package guard. These are source clues. Verify the selected runtime before concluding that a different signature would fail. Follow any reassignment through to the actual field read. Omit it for symbols, paths and relationship requests.

On the tested revision, both this request and an exact lookup for `nexa_train.adapters.llm.recovery.latest_checkpoint` opened `recovery.py` lines 53–68. The selector chooses the highest eligible step and raises if there are no candidates. It does not deserialize the bytes. A broader question combining validation, fallback and the next optimizer update opened an unrelated utility first. Reject such a lead before following its dependencies.

The scope above excludes the core loader. To continue into another module, start a **new** investigation with the same SHA and a scope covering both modules. Verify which loader the caller actually uses. Never change the scope of an existing session.

1. **Verify the owner.** Check the actual entry point, flags and earlier exits. If the first file contains a test, open the implementation and verify the import. A test name alone proves nothing about the call path.
2. **Fill the missing link.** Read the branch that handles corruption, the selected checkpoint passed to the loader and the effect on state. A missing file and corrupt bytes may follow different branches. Check whether a failure after partial restoration can reach a training step.
3. **Test the opposite outcome.** Look for a test with a bad latest checkpoint and a usable predecessor. Check what state it asserts before training continues. If the risk is VM loss, also verify which artifact survived outside that VM. A save receipt alone cannot establish successful restoration.
4. **Report the narrowest supported answer.** For example, “The selector can choose the previous generation. Optimizer restoration remains unverified because the test checks weights only.” This is an example of how to scope an answer. Verify the actual code before using it.

## Choose the follow-up that closes the gap

| Missing fact | Next call |
|---|---|
| A window offered in `deferred` | Call `inspect` with the same `session`, `compact=true` and the selected refs together. Each deferred row is `[path, first, last, name, ref]`. Only opened rows can be cited. |
| Several known locations | Continue `investigate` with only `session`, a specific `question` and `ranges`. Supply up to four `{path, start, end}` objects totaling at most 200 lines. Only new lines return. |
| A caller, callee or assertion | Continue `investigate` with `session`, `question`, zero-based opened row `at` and `relation` of `callers`, `callees` or `test`. Add `line` to choose a call site. Check the target and actual receiver. |
| Which definition or edge to follow | Use `follow` for candidate navigation. With a compact discovery ref, use `connect` at the call line. Inspect unresolved guards and effects yourself. A static edge cannot establish runtime selection. |
| Intended contract or an observed outcome | Use `recall` for approved documents and `evidence` for recorded observations. Check the revision and run identity. Missing collections are an explicit gap. |
| Whether a citation was read | Call `check_decision` with the session and up to 16 inclusive `[path, first, last]` citations per request. Split by fact. Never span an unread gap. `ready` validates coordinates. The agent judges support. |

## Recheck a blocked answer once

If a draft cites unread lines or leaves an outcome open, first check whether the gap can change the engineering decision. If a package guard or a competing implementation leaves the active runtime uncertain, verify the launcher and import path. Keep the gap open when you cannot verify it. A second reading of the same signature cannot resolve that question.

Otherwise reconstruct the requested facts once from the lines already shown. Give each fact a complete citation or mark it unresolved. Keep timeouts and hard stops as failures. Never choose the better of two grades. For a direct MCP session this is an agent step. The MCP server performs no inference.

The Python client makes this check available for labeled drafts. The caller owns the time and tool limits. Pass the original question and draft, and use the resulting prompt only with an authorized reviewer. A review reuses the visible source and adds model context. Retain both drafts for audit.

```python
review = view.recheck(question, raw, stopped=hit_limit)
if review is not None:
    # One tool-free review, within the remaining time.
    decision, audit = review.submit(review_once(review.prompt))
else:
    # An invalid draft still fails normal validation. A hard stop stays incomplete.
    if hit_limit:
        raise RuntimeError("Investigation stopped at its limit")
    decision, audit = view.submit(raw)
```

The client validates coordinates and keeps gaps explicit. The agent must check that every requested outcome is still covered before accepting a new answer. Treat an invalid proposal as incomplete.

## Keep the investigation small

- Aim for roughly **6 KiB** of useful reading. Start with 8–20 lines around a known use. The managed defaults are 16 KiB and eight calls. Check `bytes_left` and `calls_left`. Expand when an essential condition, binding, effect or assertion is missing.
- Verify which code is actually loaded. A launcher may prioritize a pinned package over the checkout's root package. Check the launcher and import path before diagnosing a signature mismatch. A deferred method window may omit the enclosing class header. Read it separately if ownership matters.
- A partial result may simply defer alternatives. When the server issues a `resume` token, use it to collect pending work. Respect `retry_ms`. Use the returned session after collection. Without a token, address the named gap directly.
- If two reads circle the same gap, change the query or use targeted Git at that SHA within the allowed scope. Count fallback against the same investigation budget. Never switch silently to another branch or guess an owner from its name.
- For a routine lookup, stop at the decisive statement. For a risky change, check one credible failure path, run the smallest meaningful test, then verify the changed checkout. Mention what was read, what ran and what is still unknown.

The comparison used a Python client that adds compact line labels. Raw MCP clients should use the returned references and source coordinates. If only the seven 0.6.1 tools are visible, use `discover` with `read="seed"` and `context=[]`, then follow the [earlier workflow](developer-workflow.md).

[Server setup and limits](managed-rebuild.md) · [Results and trade-offs](decision-evidence.md)
