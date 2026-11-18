# Independent real-workflow qualification V6: failed

The candidate fails qualification: 3/8 complete positives versus the required 7/8, and 2/3 negative controls pass. Source hashes match the pre-query freeze; there were no source edits during qualification. The seeded Git literal baseline returns 2/8 complete pairs and passes all three controls.

Eight obligations cover GPU monitoring, molecular graph caching, performance evidence, and YAML deployment assets. Exact anchors were checked against canonical and earlier workflow manifests before querying. Cases share some test files and are an engineering sample, not a population accuracy estimate. New question/anchor combinations are independent of tuning; related architectural patterns may be familiar.

Corpus is real Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, existing 544,677-line / 2,859-file index. One warm-up plus three measured repetitions (33 timed calls per arm), one evidence_workflow call per question, unchanged output budget and Git source checks. No source imports from the evaluated project, workloads, index rebuild, synthetic fixtures, model calls, CI or PR.

| Metric | Nexa_Code | Git literal |
|---|---:|---:|
| Complete pairs | 3 | 2 |
| Correct abstentions | 2 | 3 |
| p50 ms | 57.47983400215162 | 68.36024999938672 |
| p95 ms | 79.06220800214214 | 89.2302499996731 |
| Errors | 0 | 0 |
| Unstable cases | 0 | 0 |

## Case dispositions

| Case | Result | Evidence |
|---|---|---|
| Monitor stop event | Complete | Correct stop and test anchors |
| Missing pynvml warning | Complete | Correct warning and regression |
| Empty molecular graph batch | Complete | Correct guard and empty call |
| Repeated molecular graph order | Miss | Early route returns NexaSci sorted dispatch and LLM adapter; lexical_pool is not reached |
| Rejected performance timings | Miss | Required source/test are lexical ranks 2/1, but selection returns neighboring functions |
| Required raw observations | Partial | Source guard is present; test excerpt starts one line after required call |
| Monitoring loopback ports | Budget exceeded | Correct test and YAML are lexical ranks 1/3, but final rank selects generated XML test reports with oversized lines |
| Prometheus scrape interval | Miss | Correct YAML and test are lexical ranks 1/2; final candidates are unrelated experiment tests |

Controls for automatic pynvml installation and synthetic empty-batch padding abstain. The performance-retention query restricted to molecular training does not abstain; it returns information.py and information_eval.py. This is a failed negative control, not a supported answer.

The budget-exceeded result is an explicit tool status, not a transport exception; errors=0 does not mean all calls succeeded semantically. The selected oversized documents are docs/projects/Nexa_Sci/results/reports/cycle7-20261015/optimizer/implementation-tests.xml and local-hardening-tests.xml. Increasing max_bytes would retain the wrong evidence, so it is not the appropriate fix.

Next prioritize query applicability before early routes, source/test preference over generated result reports for implementation questions, and stronger scoped-subject abstention. The rank/route traces are post-evaluation read-only diagnostics; the source freeze remains unchanged. Subsequent work on V6 becomes exposed development and cannot rewrite this failed independent result. The full goal remains unmet. Installed source is unchanged.
