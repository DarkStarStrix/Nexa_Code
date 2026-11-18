# Real repository route-selection results — 2026-11-03

## Decision

The current candidate completes **10/16 exposed workflow pairs**, up from 6/16. The separately frozen real-repository qualification still fails at **2/8 pairs and 2/3 empty-answer controls**, against a minimum of 7/8 and 3/3. After using its failures for development, that exposed set reaches **3/8 and 3/3**. This later result is not independent qualification. Keep the candidate isolated; the installed MCP has not been changed.

These runs query the actual Nexa_Compute repository at remote main `0671b821283ee2303c9cfcb250e1c27a05a61495`, rechecked against GitHub before closeout. The index covers 544,677 eligible lines and 2,859 files. No synthetic 1M/2M fixtures were queried, and no project workloads or training were launched. The full goal is still open.

## What changed

The candidate follows literal compatibility-module redirects and selected, statically inspectable lazy package exports. It now considers pytest class methods as tests, identifies direct constructor guards, and follows an asserted object through a later mutating call instead of preferring only its setup assignment. These changes recover the legacy NumPy split guard, Unsloth argument inspection and Materials scheduler repositioning. Registry declarations can supply an unlinked callback guard for missing evaluation configuration; dynamic callback execution remains unverified.

The final development change follows a numeric assertion through a report dictionary to a same-module calculation helper. It recovers the force-metric improvement formula. A narrow unsupported-action filter rejects a deletion claim when the selected Python function contains no deletion operation. That filter can conservatively abstain on indirect operations and is not proof that deletion is absent from the repository.

Intermediate experiments introduced regressions in scalar selection, unknown-model selection and override-conflict selection. Their receipts are retained. Narrowing mutation precedence, requiring shared diagnostic topics and preserving the leading test's diagnostic resolved the observed regressions. An FTS tokenizer experiment did not improve the three diagnostic cases; it was rejected and is not part of the candidate.

## Results and timing

| Check | Previous isolated candidate | Candidate at independent qualification | Final development candidate |
|---|---:|---:|---:|
| Exposed v1 complete code/test pairs | 6/16 | 10/16 | 10/16 |
| Exposed v1 controls empty | 2/3 | 3/3 | 3/3 |
| V1 requested documentation | 0/2 | 0/2 | 0/2 |
| V1 linked results with neither gold anchor | 6 | 4 | 4 |
| V1 MCP p95, ms | 148.1 | 148.0 | 147.2 |
| V2 complete code/test pairs | 2/8 | 2/8, independent failure | 3/8, exposed development |
| V2 controls empty | 2/3 | 2/3, failed | 3/3, exposed development |
| V2 linked results with neither gold anchor | 1 | 1 | 1 |
| V2 MCP p95, ms | 101.0 | 94.9 | 95.8 |
| Tool/citation errors | 0 | 0 | 0 |
| Unstable answers across measured repetitions | 0 | 0 | 0 |

![Real-repository coverage and round-trip latency](real-workflows-route-selection.png)

The previous isolated candidate is the earlier 6/16 candidate, not the installed tool. The installed baseline was 4/16 in the preceding report. Do not combine those latency runs as a controlled three-arm comparison.

V1 has 57 measured calls per arm after 19 warm-up calls. V2 has 33 measured calls after 11 warm-up calls. Order rotates deterministically; p95 uses the nearest-rank empirical percentile. No confidence interval is inferred from this small replay. Final V1 latency changes by less than one millisecond and should be treated as essentially unchanged. Different task mixes have different costs.

Seeded Git found 2/16 V1 pairs and 1/8 V2 pairs, with all controls empty. During the final candidate run its p95 was 716.6 ms on V1 and 90.1 ms on exposed V2. The independent qualification Git p95 was 74.0 ms. This is a mechanical, preselected-literal baseline, not an adaptive human/agent Git investigation.

The real-corpus replay preserved every previous gold hit and empty-answer state, including partial answers: 23/23 known pairs, 26/26 whole-repository pairs, 23/32 stress pairs, all six stress absence/scope controls and all four scale-protocol controls. The whole-repository set still has its two preexisting failed unsupported controls; preservation is not a pass. The old 23-pair timing workload had p95 101.1 ms, below its 115 ms ceiling. All 81 scale-protocol and 76 whole/stress observations per version used only the actual corpus. See `regression-comparison.json` for the full per-observation comparison.

## Protocol and evidence limits

Each task sends one local stdio `evidence_workflow` request. Primary success requires both frozen implementation and test anchors in the first two excerpts, at most 12 lines each. The structured result is limited to 8 KiB. Documentation is a separate obligation. The runner verifies each excerpt's repository, commit, blob, exact bytes, line bounds and scope. Full inputs, outputs and envelopes are retained in JSONL.

The eight V2 positive behaviors were selected and pinned before querying either arm, across all six module groups, with three negative controls. The manifest is `real_workflows_v2.json`, SHA-256 `edab1022b4e7a0a3939bfbdf599f33d9450418eaf00bf2ba4e6c7e5fe4fbdd47`. V1 stays frozen at `e73a90aa69aa19ff52f6c7a59784975fc72c56723abe329b14adac5c0188e943`. Their `fresh` fields record status at freeze; they do not make later tuned runs independent. V2 is now exposed and must be used only as development/regression evidence. A new untouched qualification set is needed before release.

`candidate-acceptance.jsonl` is the independent attempt, using the source reconstructed under `qualification-source/` and checked against all originally frozen hashes. `candidate-v2-exposed.jsonl` uses the final candidate after the numeric-helper and deletion-filter changes. The two unchanged connector modules were outside the original top-level freeze; their content matches the baseline. The final snapshot records every Python file recursively.

No underlying ML, GPU, provider, SSH, container or deletion operation was executed. These are real source-retrieval workflows, not validation that the underlying application behavior is correct. Three stable repeats and zero observed tool errors do not establish perfect reliability. Static links still do not prove semantic support for a question. Current regressions do not exercise every possible dynamic import or decorator shape.

## V1 per-workflow dispositions

| Case | Group | Before | After |
|---|---|---|---|
| cancel-ownership | platform | complete | complete |
| remote-cache | platform | partial | partial |
| legacy-array | data | miss | complete |
| stream-rollback | data | complete | complete |
| launcher-inspection | training | miss | complete |
| legacy-checkpoint | training | miss | miss |
| cache-expiry | serving-evaluation | complete | complete |
| eval-extension | serving-evaluation | miss | miss |
| image-removal | infrastructure | complete | complete |
| performance-staleness | infrastructure | miss | miss |
| rust-config | rust-scripts | miss | miss |
| ci-slice | rust-scripts | miss | miss |
| materials-resume-lr | training | miss | complete |
| msms-holdout | data | complete | complete |
| mol-digest | training | complete | complete |
| eval-config | serving-evaluation | miss | complete |
| cache-sliding-expiry | serving-evaluation | abstained | abstained |
| foreign-cache | serving-evaluation | abstained | abstained |
| foreign-vector | data | unwanted_candidates | abstained |

## V2 independent attempt and subsequent development

| Case | Group | Before | After |
|---|---|---|---|
| copy-headroom | platform | complete | complete |
| adapter-version | data | complete | complete |
| metric-goal | training | partial | partial |
| serving-readiness | serving-evaluation | miss | miss |
| ssh-arguments | infrastructure | partial | partial |
| cache-directory | rust-scripts | miss | miss |
| container-image | platform | miss | miss |
| native-empty-psi | rust-scripts | miss | miss |
| foreign-image-contract | data | abstained | abstained |
| readiness-repair | serving-evaluation | abstained | abstained |
| disk-space-deletion | platform | unwanted_candidates | unwanted_candidates |

After qualification, `metric-goal` changes from partial to complete and `disk-space-deletion` from unwanted candidates to abstained. Every other V2 outcome is unchanged. Both are development gains. The complete final per-case results are in `candidate-v2-exposed.summary.json`.

## Remaining failure mechanisms

| Workflow | Observed failure | Bounded next check |
|---|---|---|
| Remote artifact cache | Correct test; implementation excerpt misses the URI-scheme rejection | Follow the exact exception/asserted input to the matching branch rather than a later validation block |
| Legacy checkpoint | Source/test available in prior lexical trace; unrelated distributed checkpoint pair selected | Keep the version-one rejection as an explicit evidence obligation |
| Evaluation extension | Registration path found but integration test and layering documentation missed | Trace the selected task's public registry and accepted adapter in one bounded relation |
| Performance staleness | Required spans were in the prior shortlist; project continuation code won | Rank the input/threshold contract ahead of a generic static relationship |
| Rust configuration and native PSI | Rust guard/test missing from selected evidence; unrelated Python pair returned | Retrieve native symbol definitions and Rust test assertions directly; do not require a Python test |
| CI slice | Correct file family, wrong classification branch/test window | Locate the asserted classification for the specified changed path |
| Serving readiness | Unrelated deployment test and wrong endpoint-test window | Follow endpoint registration and asserted response field |
| SSH argument quoting | Two excerpts from the same test; no `shlex.join` implementation | Follow the monkeypatched transport call back to the real method without treating the patch as execution proof |
| Cache directory removal | Static pair points at cache discovery/setup, not recursive deletion | Select the operation responsible for the post-removal assertion |
| Container image contract | Unrelated lineage evidence replaces the image guard | Resolve the decorated contract constructor conservatively and keep mutable-tag rejection in the query obligations |
| Documentation | Both requested documentation obligations still fail | Associate documentation with the selected public owner and requested limitation |

The failures are not evidence that larger indexes are required. Several correct candidates already exist but lose to an easier static pair. The next work should make assertion/trigger selection and cross-language retrieval more reliable. It must not equate a resolved call with an answered question.

## SMART continuation and adoption gate

Through November 10, keep development on the real pinned repository only. Preserve all known gold hits and controls; improve across the documented failure families; retain the original real-corpus p95 ceiling of 115 ms on the 23-pair workload. Separately report broader workflow MCP p95, which is currently 147.2 ms and not within that ceiling if applied universally. Before installation, freeze new disjoint real workflows and require at least 80% complete positives, all negative controls empty, no wrong-SHA/scope/text results and no tool errors. For eight positives this means at least 7/8. Do not use the now-exposed V2 score as acceptance.

First address cache cleanup's incorrect setup pair and SSH argument dataflow, with existing real tests as evidence. Next address native Rust retrieval and endpoint/decorator indirection. Then repair documentation selection. Only after those changes pass the exposed suite and regression comparison should a new independent qualification be run. Keep speculative inference separate from verified source spans throughout.

## Preservation and reproduction

The report contains baseline, qualification and final candidate package snapshots, patches, manifests, runner, metrics, graph source and full available local logs. The installed engine source, document index, registry and live MCP server remain unchanged. The real repository's local work remains untouched. No CI, PR, push, paid workload, extra model call or server restart was performed.

To replay an exposed set, use the saved `candidate-mcp` launcher with `workflow_replay.py`, the pinned clone and the existing index root, and choose a new output filename. The root `scale` directory is only a locator in staging; it is not copied into this report. If that disposable index is unavailable, explicitly build a separate index for the same registered clone and commit before replaying. Do not silently substitute the main working tree.

```bash
# Run from the Nexa_Code checkout; substitute the saved report directory as REPORT.
.venv/bin/python "$REPORT/workflow_replay.py" \
  --repo /private/tmp/nexa-quality.lDCGih/scale/repo \
  --db-path /private/tmp/nexa-quality.lDCGih/scale/index0/unused \
  --manifest "$REPORT/real_workflows_v1.json" \
  --binary "$REPORT/candidate-mcp" \
  --output "$REPORT/replay-new.jsonl" --repeats 3
```

All artifacts are local files. No downloadable GitHub artifact was created. The full goal remains active because independent qualification has not passed.
