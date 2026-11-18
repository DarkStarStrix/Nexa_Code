# Independent synthetic retrieval mechanism tests

These executable tests isolate four retrieval mechanisms. They use invented
courier, cellar, apiary, and museum-crate domains. They are **not** an expanded
qualification set, acceptance evaluation, or evidence of production readiness.
No frozen qualification questions, answers, or runtime routing rules are used.

The author did not inspect v5 production code or candidate outputs while
specifying these fixtures and assertions. V5 implementation began while the
tests were still being authored. Consequently these tests were independently
specified and frozen before candidate execution, **not frozen before all v5
implementation changes**. The same frozen tests must run against unchanged v4
and the new v5 candidate for an honest red/green comparison.

| Mechanism | Source-grounded assertion |
|---|---|
| Candidate-pool fairness | The only routine that writes `moth_lock` under the `expired_token is True` guard remains retrievable with zero title distractors, with 224 title-only distractors before it, and with source ordering reversed. Distractors return labels without mutating packets. |
| Extra-passage precision | `CellarLedger.close_cask` adds the cask and appends its closed event. An explicit operation-only request may return that method and its owner header, excluding constructor setup and neighboring same-domain methods. |
| Owner/field conjunction | `ApiaryLedger.origin_label` has default `garden`. `ApiaryLedger.harvest_code` does not exist, even though another owner declares that field and a similarly named class has it. The missing conjunction must abstain. |
| Two-facet completeness | Both survey approval to `dispatch_ready` and customs fee payment to cleared `customs_hold` are required. One operation, a reader/summary, or metadata-only references cannot satisfy both. |

There are five unittest methods: one independent fixture-semantics check and
four mechanism families. Parameterized families make **seven retrieval calls**
in a successful full execution. Independent fixture checks execute only the
small authored source; they make no candidate calls.

The tests accept smaller source chunks covering every actual required body
clause and do not demand identical chunk boundaries or incidental signature
lines. Every returned source excerpt must match its declared pinned Git blob,
line range and text. The precision and owner tests independently restrict extra
passages; the fairness test isolates body-candidate reachability, not overall
ranking quality or precision.

Inspect source semantics without launching any candidate:

```bash
python3 artifacts/nexa-code-qualification-v5/mechanism-tests/test_retrieval_mechanisms.py --fixtures-only
```

Run the identical frozen suite against an explicitly selected source copy:

```bash
python3 artifacts/nexa-code-qualification-v5/mechanism-tests/test_retrieval_mechanisms.py \
  --candidate-source /absolute/path/to/unchanged-candidate-copy \
  --run-dir /absolute/path/to/new-mechanism-run -v
```

The test never runs a candidate implicitly and refuses an existing run directory.
It launches the public local stdio CLI using an explicit `sys.path`, working
directory and isolated TOML configuration. It requires the sole public tool to
be `read_evidence`. Each invented repository is initialized locally with a
reproducible Git commit, no remote, and no inherited Git hooks/configuration.
Question/expectation records remain outside the indexed repository. Only its
invented Python source is indexed, through a separate local cache.

`authorship-freeze.json` pins the test, fixture, documentation and public MCP
transport bytes before either candidate run. It states the authorship chronology
and contains no candidate source. Runtime records preserve initialization,
tool listing, request results, source commits/blobs and expected source spans
written before the calls. Candidate Python source hashes are compared before
and after; the harness does not modify candidate code. No installed endpoint,
service configuration, frozen dataset, cloud provider or inference model is used.
