# Strict relevance investigation, 17 November 2026

Remote main was verified with `git ls-remote origin refs/heads/main` at `ba09210c4385a6259c9b23dd65800cacad8029d0`.

The changed runtime checkout is `/Users/allanmurimiwandia/lab-memory-mcp`. Existing files were backed up under `/tmp/nexa-relevance-tightening/original` before replacement. Existing unrelated edits were preserved. The separate production source worktree was left intact after its optional mirror failed a patch context check. `changes.patch` records the runtime change.

## Findings and changes

- ResourceBroker lookup previously selected a method within the class. Exact class location questions now use indexed definitions with snapshot and scope filters. An absent or ambiguous class abstains. Returned spans still pass Git verification.
- A static test call was accepted while the response said its relevance was unverified. The final evidence response now abstains when test or assertion evidence is requested, or a candidate relationship is present. Existing call, assertion and fixture metadata do not establish semantic proof. This deliberately suppresses behavior pairs, including relevant pairs, pending a stronger relationship verifier.
- The correct checkpoint source is `nexa_train/core/training/checkpoint.py`, with staged serialization at lines 19-28. The failure regression is `tests/training/test_checkpoint_failure_paths.py`, lines 14-23. Broad lexical relevance failed to recover the correct relationship. This remains unresolved.
- The launcher checks absent `--config` at `nexa_train/launcher.py:82-83`, loads configuration at line 85 and resolves backend parameters at line 86. The original question blends absent arguments and a nonexistent file path. A matching regression for the requested ordering was not established. This remains an abstention.

## Verification

The recorded stdio run used the actual app MCP executable and stored full inputs and outputs in `results.json`. Twelve calls completed without MCP errors. Five were replays and seven were fresh formulations. Three exact-class answers were correct and independently verified by SHA, blob digest, line range and text. Nine calls abstained with empty excerpts. The fresh portion had two answers and five abstentions. These counts measure response coverage, not a passing accuracy score.

Observed times ranged from 23.87 to 212.17 ms, with median 71.705 ms. Twelve single observations do not qualify p95 or production performance.

Focused regression coverage includes rejecting unproven call/assertion/fixture/unlinked relationships, exact class scope, ambiguous class names and absent class names. Two regression tests passed. Literal Git search and existing assertion helper tests were also run, with outcomes in the chat report.

## App connection limit

The connected app tool still returned the older `unlinked_candidates` response after the updated binary returned `definition`. The active connector has not reloaded the new module. Codex UI automation was explicitly unavailable for this app. The new behavior is verified through a freshly launched stdio process. A connector reconnect is still required before relying on these gates in the current chat.

The current change improves conservative abstention and exact class lookup. Semantic pair recall remains below the requested standard.
