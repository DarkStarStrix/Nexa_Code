# Rejected helper-field filtering trial

## Reproduced failure

At Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, the rejected-timings question already has the required test at lexical rank 1 and Evaluator.assess at rank 2. observation_candidates instead scans other tests in the leading file. called_method_helpers chooses test_correctness_before_any_timing and its assess call, then follows self.check_numerics and selects its numerical tolerance comparison. This is upstream of the requested measurements-discard operation.

The gold source is evaluation.py:146, the conditional assigning an empty tuple to measurements when failure is present. The gold test is test_evaluation.py:50. The alternative test at line 130 also asserts empty measurements, so failure to retrieve the frozen test is distinct from semantic irrelevance of that alternative test. Nevertheless the returned source does not explain discarding timings.

## Trial and rejection

An isolated candidate requires question-relevant asserted field names to occur in the helper vocabulary. This suppresses the incorrect helper, but fallback returns test_evaluation.py:123-134 and evaluation.py:174-185: a return construction rather than the conditional assignment. Its status becomes static_pair, and the harness flags one false pair. V6 stays 4/8 complete and 2/3 abstentions; p95 98.6 ms. No transport errors or unstable outputs occurred. This timing is not a causal speed comparison.

Candidate is rejected and not adopted. No earlier suites were rerun because the target failure remains and confidence reporting worsens. Baseline/candidate source, full local MCP input/output, summary and log are preserved. Installed source, live index, repository work and prior accepted candidate remain untouched. No synthetic scaling or workload execution.

## Next implementation contract

Follow the assertion's field path into the resolved producer's returned constructor. For a named local value, follow its unique stable assignment within that function. For a conditional expression, cite the condition and selected branch; keep the actual test assertion. Do not treat lexical field overlap as a dataflow proof. Restrict the first implementation to explicit constructor keyword fields and stable direct assignments, and leave unsupported dynamic objects as candidates rather than static pairs. Test the real rejected-timings case, existing returned-field cases, and negative controls before retention. The batch is exposed development, not independent qualification. Goal remains unmet.
