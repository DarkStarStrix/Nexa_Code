# Connected evidence for engineering decisions

**Experimental, disabled by default.** The baseline is Nexa_Code commit `b41b327b2790a37c247a1ca3174665ad89869c18`. This checkout adds a fourth interactive tool. The separately installed `read_evidence` tool still owns explicit test-relationship verification.

## Try it locally

Use the same bootstrapped Python runtime, registry and index as the [interactive server](README.md#preparing-a-commit). The requested snapshot needs the prepared navigation catalog. Start a separate stdio server from the repository root.

```sh
experimental/run -m experimental.navigator --enable-connect
```

Clients that restrict the tool list must allow `connect` on that experimental instance. Removing the flag and restarting restores the original three-tool surface. No migration, hook change or release installation is involved.

## Recommended workflow

Start with `discover` using `compact=true`, `limit=8`, `budget=2800` and `reserve_bytes=2560`. Use the registered workspace. Inspect directly when the candidates already contain the source you need. Use Connect when the missing piece is the binding between a Python call and its implementation.

Select the caller from the previews or a subsequent read. Pass its session, ref and the line where the call starts. Supply the exact dotted spelling in `callee` if multiple calls start on that line. Substitute real handles for the illustrative ones below.

```json
{"session":"0123456789abcdef01234","ref":"0123456789abcdef0123","line":42,"callee":"worker.save"}
```

The [selected call reader](navigator/connect_site.py) resolves one call in the pinned checkout. It skips global search and graph expansion. Read the selected caller at `edges[0].src`, its import or construction at `via`, and the implementation at `dst`. A static call only establishes the source relationship. The result stays partial because the call alone cannot establish a downstream effect. Any module literals are context with unresolved bindings. If no edge appears, check the gaps and use ordinary navigation. Dynamic dispatch, ambiguous calls and unsupported scopes can remain unresolved.

If a direct relative import points to one eligible Python module but the resolver cannot establish dispatch, the reply may include its import and a matching definition without an edge. Check the paths and unresolved gaps. An archived copy can contain a valid import in the wrong source tree. Prefer the implementation directory when choosing the initial caller.

This request shares the existing session's calls, deadline, pins and remaining bytes. The default response ceiling is 3,072 bytes. Optional `budget` accepts 1,024–8,192 bytes. The server caps it at the remaining allowance less the inspection reserve and declines below 1,024. A large destination may return a complete header with `truncated=true`. Use its ref with `inspect` for a narrower read, or follow a second selected call if the budget permits. Never pass repository overrides on a session request.

## Original one-shot workflow

For comparison, a fresh [request](navigator/contracts/request.schema.json) names a registered repository and an absolute checkout. Replace these illustrative values with a registered target.

```json
{
  "repo": "fixture",
  "workspace": "/work/fixture",
  "question": "When launch resumes, which configured command is selected and what happens if absent?",
  "symbols": ["sample.driver.launch"],
  "tests": true,
  "max_bytes": 8192
}
```

Use one question per decision. An optional first symbol identifies the preferred origin. Other symbols are hints. Omit symbols for discovery. An explicit full lowercase commit SHA pins the request, otherwise the checkout HEAD is captured once. Scope is a repository-relative directory. Uncommitted edits require separate inspection.

## Read the result

1. Verify `repo`, `sha` and `scope`. The [reply](navigator/contracts/reply.schema.json) lists paths and Git blobs once. Each quoted interval preserves committed bytes in the indicated encoding.
2. Follow each edge from `src` through `via` in order to `dst`. These indices refer to spans. A guard can describe an alternative or a blocking exit. A local name use cannot establish an opaque return object's contents.
3. Check `gaps` before drawing a conclusion. A field match or literal Python module argument always remains a candidate. A test call identifies a source association with an assertion or expectation. Only execution can tell you whether the test passes.
4. For a closer look, pass the returned session and a span's opaque ref to `inspect`. The ref is valid only for its enclosing definition or module statement. An exact reread can use `{"ref":"<span.ref>","start":10,"end":14}` inside `refs`. The source and session stay pinned even if HEAD changes.

`linked` describes connectivity in this trace only. `partial` includes useful evidence and explicit uncertainty. `insufficient` has no source spans. An error has no source or session. Correct invalid input or registration, prepare an unavailable snapshot separately, or discard a stale result. A new request starts a new investigation.

The one-shot allowance is 2,048–8,192 structured bytes over four calls including `connect`, with a 300-second lifetime and four live sessions. The wire also carries the text copy of the structured object. Fewer than 256 remaining bytes prevents a further read. The one-shot packer targets 1,024 free bytes for inspection and can spend that margin on a connecting unit or missing evidence. A whole statement may exceed the remaining budget.

## Implementation and limits

The [transport](navigator/connect_protocol.py) validates a fresh request. The [planner](navigator/connect.py) nominates locations using exact, definition and indexed text matches. It starts from a preferred origin, expands from relevant statements, checks imports and calls with the existing resolver, and uses [lexical analysis](navigator/connect_source.py) for conservative value and branch links. [Literal launch configuration](navigator/connect_config.py) groups adjacent mutations and inspects conditional consumers or a nominated module. It cannot infer the runtime mapping from a factory to a controller. No repository code is imported or executed.

[Evidence packing](navigator/connect_pack.py) coalesces overlapping blocks under one authorization. When the complete set cannot fit, bounded search compares alternatives and rebuilds indices, gaps and status on the selected set. [Session publication](navigator/session.py) checks the pinned catalog, Git blobs, deadline and charge before granting handles. The operation never builds a new index or persists a query log.

The planner is a bounded prototype. Search matches can miss a relevant implementation. It prioritizes one origin and a limited set of high-ranking field and module consumers. Complex control flow, repeated assignments, unpacked arguments, decorators and runtime receivers can produce conservative gaps. Read a partial result before using it for a consequential edit. Generalization to other repositories and a minimum-size guarantee remain unverified.

## Verify

Run these checks from the repository root with the pinned runtime. The replay commands require the private historical fixture root and an already prepared registered snapshot.

```sh
experimental/run -m unittest discover -s experimental/tests
experimental/run -m experimental.connect_replay "$FIXTURE_ROOT"
experimental/run -m experimental.qualify "$FIXTURE_ROOT"
```

The full qualification command includes unrelated release gates. Compare the historical workflow digest, protected lines and adversarial count separately. The negative-control replay checks shape, references, committed bytes and prohibited proof fields. It cannot review the semantics of every static edge, score the completeness of engineering answers or establish a latency percentile on fresh questions.

Promotion requires a separate decision after the frozen 60-question, three-repository comparison, blinded grading, safety review, charged-time confidence interval and warm/cold service trials. The two known development cases cannot count toward that gate.

## Selected call diagnostic

The earlier three-repository decision trial favored ordinary interactive navigation, 47/60 complete decisions against 31/60 for one-shot Connect with follow-ups. The selected call diagnostic reuses that opened set. It measures exact source coverage and omits discovery previews from the score. There was no new independent answer grading.

I selected 25 calls from 30 cross-module questions. Three had no selected call and two required a caller outside the first menu. The local replay charged discovery, the original caller range if needed, and one Connect read against the same four-call, 8,192-byte limit. It used the caller choices from previously seen traces, which gives it an advantage. The other two columns of evidence come from the complete recorded investigations on the same questions.

| Workflow | Cases with all required lines | Required lines returned | Calls | Median bytes left |
|---|---:|---:|---:|---:|
| Recorded interactive | 17/25 | 258/321 | 95 | 2,343 |
| Recorded one-shot plus follow-ups | 5/25 | 122/321 | 88 | 493 |
| Guided selected call | 17/25 | 246/321 | 66 | 2,898 |

Guided reads gained five complete line sets and lost five against ordinary navigation. Three selected callers were in archived trees. The resolver returned 19 static calls and six unlinked candidates. The warm follow-up alone took 29.76 ms median and 50.16 ms p95. These timings exclude discovery, caller reads and agent time. All 77 quoted spans matched Git. The 25 replies matched across two hash seeds after session normalization.

All 90 tests passed. Two SQLite resource warnings also reproduced in the installed baseline's incremental tests. The 400 historical workflow digests matched with all 2,697 protected lines reachable. Replaying the 60 recorded baseline investigations on the enabled server reproduced 195 responses including 30 existing rejections. All 100 original one-shot negative controls stayed partial. Those controls do not establish semantic correctness of the new path.

Keep selected calls optional. A fresh decision trial should let the agent choose discovery, ordinary inspection or a targeted dependency read and charge every action. The earlier runner forced Connect as the first action and prohibited using it later.

## Original one-shot development evidence

The implementation used the supplied request and reply schemas unchanged. The supplied example checker also validated a new reply from the candidate on its deterministic Git fixture.

| Check | Observed |
|---|---|
| Baseline and candidate suites | 57 and 82 passing respectively |
| Existing four-call workflow | 400 of 400 normalized result digests identical, with different Python hash seeds |
| Historical line coverage | All 2,697 protected lines reachable |
| Known decision A | 54 of 54 requested lines in the first 7,224 bytes |
| Known decision B | 52 of 52 requested lines in the first 7,102 bytes |
| Opt-in negative controls | 100 partial results, no proof fields, 1,262 verified spans |

Both development cases returned the same ordered evidence across two seeds after removing the session ID. One additional subrange read fit the remaining allowance in each case. Runtime identity remained unresolved in each reply. There was a first-request outlier above one second. These are development measurements from a single repository, with no claim of time saved on engineering decisions. The 400-case comparison measures response compatibility and reachability. It does not establish that an agent read all available lines.
