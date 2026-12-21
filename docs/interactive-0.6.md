# Nexa_Code Interactive 0.6.0

[Quick start](../README.md#quick-start) · [Agent workflow](../AGENTS.md) · [Pilot checks](../experimental/results/production-0.6.json) · [Comparison data](../experimental/results/comparison-0.6.json)

The pilot asks whether an agent can use committed source to make a supported engineering decision. The reader in 0.5.7 chose the excerpts. Interactive 0.6.0 returns short previews and stable references within a pinned session. The agent follows relationships, chooses source ranges and cites the lines that support the answer. This lets it spend more of the response budget on the implementation.

## Same questions, same commit, different selection

Independent reviewers evaluated 40 frozen questions across nine subsystems of one repository. The multi-hop and cross-module subsets overlap. Each investigation had an 8,192-byte structured response budget. The interactive trial used a candidate menu, a guide and a final participant-selected inspection. Reviewers required support for every requested condition and connection. A relevant citation can still leave an answer incomplete.

| Outcome | 0.5.7 | 0.6.0 | Change |
|---|---:|---:|---:|
| Complete decisions | 15/40 | 33/40 | 18 more, up 120% |
| Multi-hop complete | 2/22 | 15/22 | 13 more, up 650% |
| Cross-module complete | 0/9 | 3/9 | 3 more, up 33.3 percentage points |
| Relevant excerpts or final citations | 30/81 | 100/102 | Up 61.0 percentage points, or 164.7% relative |

Relative change divides the difference in rates by the old rate. A zero baseline has no relative percentage increase. The relevance comparison includes agent filtering in 0.6.0. The 98.0% figure measures [final citation relevance](../experimental/results/decisions-0.6.json). It does not predict the relevance of every discovery preview.

## What happened in the six misses

Five original candidate menus included both required files. One participant had already read the necessary lines and left the connection out of the final citations. A file list can help route a search, while the agent still needs to read and cite the connection.

The follow-up used the **2,144 paths** in the frozen commit's filtered inventory. It reused the installed 0.6.0 server. Each attempt allowed at most four calls and 8,192 structured reply bytes. Local inventory filtering, earlier menus and subsequent retries fell outside that allowance.

| Investigation | Evidence chains recovered among the six |
|---|---:|
| Focused queries without the map | 0/6 |
| First pass using map-derived filenames and directory scopes | 3/6 |
| Cumulative after a separate configuration search | 4/6 |
| Cumulative after reviewing missing constructor bindings | 6/6 |

Directory scope exposed the argument resolver. Filename terms exposed validation order and the federated client connection. Searching configuration separately recovered a default outside the runtime module. Reading server construction connected the two HTTP routes to their default implementations, even without the inventory.

These figures describe Git-verified line coverage in a post-hoc investigation. The later binding checks used review feedback. Selection varied across attempts. The independent result remains **3/9 cross-module decisions**. A fresh blind comparison with inventory cost included would be needed to measure the effect on decision quality.

## Timing and preservation

| Measurement | Result |
|---|---:|
| Frozen first discovery, median / p95 | 48.28 / 60.23 ms |
| First request after initialize, p95 over ten launches | 46.78 ms |
| Process launch through first candidates, p95 | 153.34 ms |
| Frozen four-call workflow, median / p95 | 193.26 / 325.57 ms |
| Single-call compatibility passages, p95 | 124.63 ms |

The [machine replay](../experimental/results/release-0.6.json) repeated ordered results on 400/400 questions and recorded zero proof claims on 100 adversarial cases. All 2,697 protected lines were reachable. The fixed inspection strategy left 250 lines unread in 11 cases. The [separate compatibility replay](../experimental/results/passages-0.6.json) actually returned all 2,697 lines across 431 Git-verified bodies. Source correspondence and executed tests are separate checks.

## Time to verified edit

The [three-way comparison](../experimental/results/trial-expanded-0.6.json) repeated one maintenance task with fresh participants, eight calls, 16,384 bytes and a 240-second limit. The client combined discovery, short definition reads and overlapping windows. All nine in-budget edits passed the original verifier and a separate cache check.

| Workflow | Median elapsed | Reduction vs local |
|---|---:|---:|
| Local tools | 14.130 s | Reference |
| Nexa_Code only | 10.939 s | 22.6% |
| Nexa_Code first, local follow-up | 12.404 s | 12.2% |

Timing includes retries through the first successful verifier. The separate cache check was untimed. One local attempt exceeded the cap by 651 bytes and remains in the data. A fresh control replaced it for the in-budget comparison. The original local median including the overrun was 13.671 s. Local byte counts were self-reported. Every hybrid participant used local follow-up. The task informed client design, so the observed savings need replication on new work.

The [release checks](../experimental/README.md#release-checks) explain how to validate the saved results. The public aggregate records exclude private question text, participant submissions and retrieved source.
