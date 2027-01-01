# Engineering with Nexa_Code

[Focused investigations with nine tools](focused-workflow.md) · [Setup](managed-rebuild.md) · [Checked decisions](../experimental/CHECKED_DECISIONS.md) · [Agent instructions](../AGENTS.md) · [Pilot methodology](interactive-0.6.md)

A developer asks whether a training job can safely resume after its latest checkpoint is damaged. Finding a function called `select` is a start. The expensive part is establishing which selector runs, what it checks, when fallback is allowed and whether anyone has tested that behavior on the relevant backend.

Nexa_Code keeps the investigation on one Git revision. The developer supplies the decision and constraints. The agent chooses what to read next, checks the connections and reports what remains uncertain. The same workflow works for debugging, implementing a feature and reviewing a pull request.

## Close the investigation

Use directed reads for the first source and follow up only on missing links. When the decision matters, request a label map with `check_decision`. Separate “the selector chooses an older copy” from “the trainer can restore that copy.” Cite the implementation and the call that reaches it. Leave restoration open if you only saw selection. A test assertion describes an expectation. Report its execution separately.

## Where the time goes

| Engineering task | Ask a concrete question | What to bring back to the change |
|---|---|---|
| Debug a configuration override | If the user sets the step limit to zero, what reaches the trainer? | Parser default, override condition and final call argument. Test zero separately from an omitted value. |
| Add an adapter | Which factory selects the adapter and what does the caller expect on failure? | Construction site, interface, one existing implementation and the caller's error handling. |
| Review a refactor | Which callers still depend on the old return shape? | Verified callers, any ambiguous dispatch and tests covering both shapes. |
| Audit checkpoint recovery | Can we fall back after a failed state load? | Selection guard, state application boundary, documented recovery rule and a failure test. |
| Evaluate a rollout | Has this backend passed the required check at this revision? | Receipt, backend, tested SHA and limitations. A missing receipt leaves the claim open. |

The practical saving comes from carrying file references, scope and commit identity through the investigation. A reviewer can go straight to the branch that changes behavior. A developer can turn an uncovered condition into a test.

## What changed and why

| Milestone | Problem encountered | Change for the developer |
|---|---|---|
| [0.5.5 → 0.5.6](../artifacts/retrieval-definition-context/README.md) | A projection method could show what it returned while omitting the record fields and defaults needed to interpret it. | Supported static projections gained related field declarations and defaults. An insufficient budget became explicit. |
| [0.5.7 reader](interactive-0.6.md#same-questions-same-commit-different-selection) | A single answer had to choose the excerpts before the agent could see competing definitions. | Keep `read_evidence` for known definitions and explicit test relationships. Use interactive navigation for decisions spanning several definitions. |
| [0.6.0 interactive](interactive-0.6.md) | The right files often appeared without the lines connecting them. | `discover` returns previews. The agent can use `follow` to find another definition and `inspect` to spend the remaining bytes on source. |
| [0.6.1.dev1](../experimental/README.md#everyday-index-replay) | Other indexed commits affected ranking. A first request could pay for building navigation data. | Ranking statistics became revision-specific. Index refresh prepares navigation ahead of the request. |
| [0.6.1.dev2](../experimental/CONTEXT.md) | Source alone could not establish design intent or a previous run's outcome. | Add `connect` for selected Python calls, `recall` for committed guidance and `evidence` for recorded observations. Optional local Supermemory can rerank verified Recall candidates on explicit request. |
| [0.6.1.dev3](../experimental/navigator/intent.py) | Incidental words could win the first documentation slot and crowd out the relevant rule. | Discovery can promote a stronger topic match before packing the reply. It reuses the verified candidates without a second search. |
| [dev4](../experimental/CONTEXT.md) | Headings and exceptions disappeared from short extracts. | Review complete passages with their heading ancestry. Keep projects and history opt-in. |
| [dev5](../AGENTS.md#trace-an-effect-or-a-failure-path) | A nearby definition could leave the effect of a guard unclear. | Follow Python flow leads, then inspect the effect and its assertions. |
| [dev6](../experimental/README.md#prepare-active-worktrees) | Switching branches could delay discovery. | Prepare distinct worktree revisions serially and reuse the two most recent catalogs. |
| [dev7](dev7/README.md) | Opening a cold code catalog left too little time for documentation. | Overlap both reads while preserving the deadline and source budget. |
| [dev18](dev18/README.md) | Fixed preview windows missed downstream behavior. | Start with source and request the specific missing effect or test. |
| [0.6.1](0.6.1.md) | A plausible answer could cite unopened lines. | Bind each outcome to inspected source and flag gaps before answering. |
| [0.6.2 workflow](focused-workflow.md) | Agents had to assemble a decision across several low-level calls. | Start with `investigate`, request specific missing evidence and review committed changes with `review_change`. |
| [0.6.3](0.6.3.md) | A restart could invalidate a valid catalog and hooks could refresh another profile. | Use one launcher for hooks and the client. Reuse unchanged blobs and prepare idle navigation on demand. |

### Why we stopped asking the ranker to decide everything

The [revision review](../experimental/ITERATIONS.md) records a useful failure. One experimental build reached 22 complete answers out of 40 while losing 477 protected reference lines across 30 cases. A higher total could hide regressions in workflows people already used.

The interactive design gave the agent a second decision after seeing the candidates. That matters when a call site, a factory and a default live in different modules. In five of six cross-module misses in the 0.6.0 study, both required files were already available. The missing step was often reading or citing the connection. The [follow-up investigation](interactive-0.6.md#what-happened-in-the-six-misses) recovered those chains over multiple attempts. The independent score stayed at 3/9.

## A damaged checkpoint

We asked how a trainer chooses a fallback checkpoint and reports lost progress after corruption. The agent supplied no symbol hints. Both versions found the same selector on a 2,800-byte first page.

| First page | What the agent saw | Consequence |
|---|---|---|
| dev2 | A document about output ownership matched “intact”, “rollback” and “copy”. The training passage ranked second and no longer fit. | A separate, narrower Recall query was needed to find the recovery policy. |
| dev3 | The training guide appeared alongside the selector. It describes fallback to a previous verified step and the rollback report. | The agent could proceed directly to checking the implementation. |

The distinction that matters for an edit is **when the failure occurs**. The selector can skip a missing or corrupt file before state application. The guide requires a fresh worker after a failed state load. An edit that retries every failure in the same worker would cross that boundary.

A review should check the following evidence at the same revision.

1. **Selection.** Read the branch that chooses a recovery point. Check the rollback calculation and the case where no copy passes.
2. **Ordering and integrity.** Follow the checks for identity, order and content. Determine which failures allow another candidate.
3. **Contract.** Compare the training guide with the decision record. Inspect the state loader separately before changing retry behavior.
4. **Execution.** A receipt from an unrelated workflow leaves recovery unverified. Test a corrupt newest copy, two unusable copies and a failure during state application.

### Try the workflow in your own repository

After [preparing the local collection](../experimental/CONTEXT.md#prepare-locally), substitute your registered repository and absolute worktree path in this `discover` request.

```json
{
  "repo": "example",
  "workspace": "/absolute/path/to/your/repository",
  "question": "If a checkpoint fails validation, where does the trainer resume and how much progress can be lost?",
  "context": ["recall"],
  "compact": true,
  "limit": 8,
  "budget": 2800,
  "reserve_bytes": 2560,
  "max_bytes": 8192
}
```

- Check the returned SHA against the intended worktree. The session keeps its original revision when the branch changes. Inspect uncommitted edits directly.
- Use `context=[]` for code alone. Omit the field for automatic routing. Choose `["evidence"]` when the decision depends on a recorded run. The field applies to initial routed discovery.
- If the implementation is clear, inspect it immediately. For a missing binding, pass the session, caller reference and actual call line to `connect`. An unresolved edge remains a question.
- Check omissions, budget gaps and historical status. Use a focused `recall` if the first passage misses a clause. Only opt into `memory=true` for an approved topic when competing passages need disambiguation.
- Stop when the decision is supported. Make the smallest change and run its tests. In the review, separate what the code does, what the contract requires and what actually ran.

## How Markdown and Supermemory fit together

A pipeline guide tells a developer what to do. An architecture decision record (ADR) explains why the rule exists and where it stops applying. The agent compares both with the implementation. A run receipt answers a separate question about what happened in a particular environment.

In the checkpoint example, the guide identifies a fallback. The decision record explains why two saved generations are worth the extra storage and why the worker must be discarded after a failed state load. Together they change the test plan. Simulate a corrupt file **before** loading and a partial failure **during** loading. Check that only the first case permits fallback in the same worker.

### What the agent can actually search

In the dev3 example, the team selected **36 Markdown files** across architecture decisions and pipeline guides, plus two JSON receipts. Other documents still exist in Git. An empty Recall result says nothing about those files.

1. **Prepare the collection.** Select committed paths for a specific revision. The [index builder](../experimental/navigator/context_index.py) stores searchable terms for Markdown passages, its heading ancestry, document status and path. Blank lines and headings have no separate quote. Links do not pull in other files.
2. **Find the rule.** Local full-text search filters weak matches and verifies selected lines against the Git blob. A scoped search under the training source directory excludes a separate documentation tree. Use a standalone Recall at the same SHA with the appropriate documentation scope.
3. **Check authority.** Read the surrounding section, especially exceptions on adjacent lines. The status parser checks the first six lines and recognizes archive directories. Proposed and unknown material can appear. Superseded, deprecated and historical records require `history=true`. A quoted proposal alone cannot establish an accepted policy.
4. **Verify the connection.** Use `inspect` for behavior and `connect` for a selected Python call. A document returned alongside a call is a topic match. Check the actual binding and the contract's stated scope before applying the rule. Use `evidence` for a recorded outcome.

The code index and document collection refresh separately. After a commit, [prepare the full approved list](../experimental/CONTEXT.md#prepare-locally) for the new SHA. Replacing a collection with only the changed file drops the other paths from that snapshot. Start a new session if the collection generation changes.

### When to ask Supermemory

**Start with local Recall.** In the live dev3 check, the recovery query returned the accepted decision record first. Repeating it with `memory=true` returned the same passages and `memory=disabled`. The training guide and the ADR were both found locally.

Use [optional local Supermemory](../experimental/CONTEXT.md#optional-local-supermemory-reranking) when several plausible passages compete and the team uses different words for the same concept. An operator must separately load approved documents into the matching snapshot and generation namespace. The MCP client never syncs the repository. Only explicit, unscoped Recall can send a topic to the configured loopback service.

| What happened | What to do next |
|---|---|
| The correct rule already appears | Read its conditions and inspect the implementation. Skip memory. |
| Several rules look plausible | If configured, repeat the same approved topic with `memory=true`. Compare the citations. `reordered` means the order changed. Check whether the new lead actually resolves the question. |
| The right vocabulary never matches | Check the pin, scope and selected files. Rephrase using a term from the code or add a reviewed [offline alias](../experimental/CONTEXT.md#supported-inputs-and-enrichment) for a recurring synonym. |
| The rule crosses lines or the quote lacks its exception | Open the adjacent Markdown lines at the pinned commit. A higher rank cannot restore missing context. |
| The code and ADR disagree | Report the conflicting lines. Confirm which policy applies before editing. A search score cannot settle the conflict. |

With memory enabled, [Recall](../experimental/navigator/context.py) can consider up to eight verified passages. With at least two and sufficient time, the [local client](../experimental/navigator/intent.py) requests up to four hybrid search results. A result can promote a passage only if it contains the entire trimmed Git quote of at least 12 characters. The agent still cites Git. A document outside that candidate pool cannot be introduced by memory.

### Writing documentation that survives retrieval

Keep the subject, condition and consequence in one paragraph or list item. Give the section a specific heading. Record the fuller rationale, alternatives and exceptions nearby. For example, a maintainer could write the following in a recovery guide.

```md
## Rolling checkpoint recovery
If the newest checkpoint fails integrity checks before loading, select the previous verified generation.
If state loading fails after it starts, discard the worker before retrying.
```

Use the same terms in the guide, decision record and tests. Link the guide to the ADR and include both paths in preparation. After changing a rule, query it using the developer's wording and verify that the cited passage still includes the limiting condition.

## What we measured

| Comparison | Observed result | Scope |
|---|---|---|
| [0.5.7 → 0.6.0](interactive-0.6.md) | Complete decisions rose from **15/40 to 33/40**. Multi-hop decisions rose from **2/22 to 15/22**. | Same commit and 8,192-byte budget across nine subsystems in one repository. |
| [Verified maintenance edit](interactive-0.6.md#time-to-verified-edit) | Median time fell from **14.130 s to 12.404 s**, a **12.2% reduction**. | One repeated task comparing local tools with Nexa_Code first plus local follow-up. |
| [Everyday index → dev1](../experimental/README.md#everyday-index-replay) | First request after initialization fell from **263.35 to 51.98 ms p95**. Four calls fell from **270.60 to 187.64 ms p95** on the first pass. | Includes both catalog preparation and ranking isolation. Held-out discovery p95 rose from 60.19 to 61.82 ms. |
| dev2 → dev3 local diagnostic | Median discovery **21.96 → 22.45 ms**. P95 **35.04 → 35.53 ms**. Code previews matched in **40/40 pairs**. | Eight questions repeated five times against one checkout. The checkpoint example improved. The other seven retained their document selections in the first comparison. |

The 0.6.0 reviewers found **100 of 102 final citations relevant**. That includes agent selection. It does not measure first-page precision. The dev3 comparison checks a specific failure and the cost of the fix. A fresh, independently graded comparison across repositories is still outstanding. No general developer-hours estimate follows from these measurements.
