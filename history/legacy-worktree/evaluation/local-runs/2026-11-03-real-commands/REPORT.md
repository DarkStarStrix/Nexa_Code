# Real command-construction evidence retrieval

The isolated candidate recovers the dependency check-mode source and captured-command assertion. Exposed V4 rises from 7/8 to 8/8 with all three abstentions preserved. This does not satisfy independent qualification. Installed source and the live index are unchanged.

At Nexa_Compute 0671b821283ee2303c9cfcb250e1c27a05a61495, tests/repo/test_resolve_deps.py asserts calls == [["uv", "lock", "--check"]] after invoking resolve_deps.resolve(args). scripts/repo/resolve_deps.py:40 selects (args.check, "--check"). The relevant test was third in lexical retrieval, but tokenization removes check as a generic word. That left only one name/path topic match, so the selector never inspected it. The first candidate failed for this reason; its source and replay are retained.

The candidate preserves the raw question only for captured-command option matching, without changing global stopwords or ranking weights. It recognizes a literal nested command assertion, a preceding monkeypatch capture on the called module's subprocess.run, an asserted module-function call, and a unique source option tuple in that function. One shared test topic plus the explicit option is required. Results remain unlinked candidates. This is bounded syntax navigation, not full command dataflow proof: the patch capture, tuple and subprocess call do not prove that every path passes that tuple into the captured command. Arbitrary monkeypatching and aliases remain unverified. No application test or external command was executed through the inspected code.

| Frozen set, now exposed | Complete pairs | Abstentions | Warm p95 ms |
|---|---:|---:|---:|
| V1 | 10 | 3 | 282.2 |
| V2 | 8 | 3 | 66.6 |
| V3 | 7 | 3 | 130.2 |
| V4 | 8 | 3 | 82.2 |

All earlier gold hits and empty states were preserved in 81 actual-corpus scale-protocol observations and 76 whole/stress observations. Their respective p95 values were 103.8 ms and 153.6 ms. Protocols differ and must not be conflated. The V4 replay uses one warm-up and three measured repetitions (33 timed calls), frozen questions/anchors and Git identity/text checks. Full requests and responses are retained in candidate-v4.jsonl. No new synthetic fixtures, index rebuild, CI, PR, training or live MCP restart.

Next: freeze a new disjoint real workflow qualification set before querying it, covering distinct workflows rather than paraphrases of these repairs. No source tuning during qualification. Documentation coverage and wrong-language handling remain unresolved; slower V1/V3 workloads also remain latency gaps. The 8/8 development score is not an independent result. Keep all failed qualification history and the full goal active.
