# Nexa Code qualification v4 independent evaluation

The primary inventory contains exactly 300 independently handwritten retrieval
questions. Six categories contain 50 questions each. Each category is split into
25 development and 25 acceptance questions by lexicographically ranking
SHA256(question UTF-8); this rule was fixed before candidate execution.

The author inspected only committed target source and tests at the pinned
Nexa_compute commit. No retrieval endpoint, candidate implementation, previous
retrieval outputs, or previous evaluation questions were consulted. Source
snapshots preserve exact committed text, blob identities, and source spans.

`draft/` is a mutable author/reviewer workspace. It is not a release fixture.
Only `frozen/` files covered by a freeze manifest after independent source review
may be executed. Acceptance question and answer text is restricted to the
evaluation author/reviewer; the implementation agent may inspect development
records and aggregate inventories. `acceptance-authoring/author_cases.py`
contains **both partitions**, and must not be read by the implementation agent.

Each primary record has request text, exact repository/commit scope, expected
intent and status class, semantic answer clauses, alternative groups with
source locations and blob/span digests, corrective context for abstention,
forbidden substitutions, and independent passage/context/abstention rubrics.
The question is authoritative: incidental exemplar details cannot exclude a
source-verified alternative satisfying the actual requested clauses. Every
extra passage must earn its own direct-answer or necessary-context relation;
gold-path overlap does not establish relevance.

`source_supported` denotes source relevance, `behavior_supported` denotes only a
complete local implementation/test-fixture argument for the stated behavior,
and `insufficient_evidence` requires abstention from a satisfying primary result.
None of these statuses claims the tests were executed in this evaluation-author
process, remote integration succeeded, or a runtime is ready for production.

Primary relevance, **every** returned passage's relevance, context completeness,
and abstention are separate judgments. Useful corrective context can be relevant
while the requested false premise remains unsupported. Proof requires binding
the invoked operation, relevant arguments/fixture, asserted outcome, and source
operation; test-name proximity cannot establish it.

Reproduce draft serialization (evaluation authors only):

```bash
python3 acceptance-authoring/author_cases.py
python3 validate_primary.py
```

`validate_primary.py` performs Git source/blob/span and inventory checks. It does
not replace semantic source review. A separate reviewer receipt identifies every
case reviewed against source and the precise file hashes approved for freezing.
Adversarial cases have their own inventory and review receipt; they are not part
of the primary 300 or its development/acceptance counts.
