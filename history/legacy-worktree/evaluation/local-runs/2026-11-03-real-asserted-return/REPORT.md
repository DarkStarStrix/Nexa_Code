# Real-workflow candidate: rejected

The candidate improves exposed V8 complete pairs from 5/8 to 6/8, but fails per-question evidence preservation. In V1 remote-cache, the returned test excerpt shifts from lines 36–47 to 37–48 and loses the pinned test evidence while gaining the implementation evidence. Aggregate complete-pair counts do not expose this trade. The candidate is not accepted or installed.

V8 unsupported-question abstentions remain 1/3; warm p95 is approximately 167 ms. These are development results, not fresh qualification. Older actual-corpus regression hits and empty states were preserved across 81 and 76 observations, but that does not override the workflow failure.

All work uses pinned Nexa_Compute commit 0671b821283ee2303c9cfcb250e1c27a05a61495: 544,677 eligible lines across 2,859 files. No synthetic-scale runs or ML workloads were launched. Requests, responses, candidate source, failed trial, and patch are retained here. Installed source and live index were not changed.

Next bounded work: anchor test excerpts to the relevant assertion and setup without displacing required evidence, then re-evaluate direct-assertion scoring. Also unresolved: detach implementation selection, nonzero-gradient control selection, two unsupported questions, and fresh whole-repository qualification.
