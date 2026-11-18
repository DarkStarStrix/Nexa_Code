# Pydantic validation candidates — November 3, 2026

The isolated candidate completes 5/8 exposed V3 pairs, up from 4/8, with all three controls empty. MCP p95 is 126.6 ms. These are development results. Independent qualification remains unmet.

The recovered split-sum case returns tests/config/test_config_units.py:38 and nexa_compute/config/schema.py:42. The test supplies fractions summing to 0.9; the validator raises the sum-to-one diagnostic. No training configuration or project runtime was imported or executed.

The existing constructor resolver knew ordinary initializers and dataclass post-init methods but not Pydantic model validators. It now admits a candidate after-validator only for one direct imported pydantic.BaseModel base, no class decorators/keywords, no explicit initializer/new method and one literal model_validator(mode="after") declaration. Other validators and inheritance shapes remain unsupported. The exception matcher accepts a non-shadowed built-in ValueError/TypeError/RuntimeError/KeyError/OSError under pytest.raises(Exception), with a matching diagnostic; this reflects the built-in hierarchy, not a claim about arbitrary custom exceptions. Diagnostic terms may be three characters, excluding generic filler, so sum is not discarded. The bounded exception-block search now examines six leading rows instead of only one.

Results are unlinked_candidates, not execution proofs. The static recognizer cannot establish Pydantic configuration/dependency versions, monkeypatches, custom metaclass behavior or that other validators allow this path to execute. The source/test excerpts establish candidate evidence for agent judgment. No project-specific names or gold lines are embedded in the implementation.

V1 remains 10/16 with 3/3 controls, p95 195.9 ms. Exposed V2 remains 8/8 and 3/3 controls, p95 59.6 ms. Final replays had zero tool/citation errors and zero unstable answers over three measured repeats after warm-up. V1 uses 57 timed calls per arm; V2/V3 33. Full requests/responses are preserved in candidate-v1-final.jsonl, candidate-v2-final.jsonl and candidate-v3-final.jsonl. Frozen fresh flags refer to original freeze status only.

Every prior gold hit and empty state is preserved across 81 scale-protocol and 76 whole/stress observations on the actual corpus, including 23/23 and 26/26. Scale-protocol p95 is 98.6 ms. Earlier unsupported-control failures remain failures. See regression-comparison.json.

Corpus: Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, 544,677 eligible lines and 2,859 files. No synthetic runs, training, provider calls, CI, PR, index rebuild or live server restart. The source stays isolated; installed source and local work are preserved.

Remaining exposed V3 gaps: legacy-directory source navigation, retention-time filter helper, and the known hydration definition-line scoring limitation. V1 remains incomplete, including documentation. Next trace the reranker test through its public lazy export and method to the private filtering helper; preserve all prior gold hits and controls. A new untouched real-workflow set is required before qualification. The full active goal remains incomplete.
