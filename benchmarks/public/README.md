# Public retrieval benchmark

Run this in a fresh source checkout with a POSIX shell, Git 2.29+, GNU or BSD
grep with `-C`, and Python 3.11+ with SQLite FTS5. Leave at least 1.1 GiB
available for the managed server's free-space check. The test itself uses a
small temporary repository.

```sh
./benchmark
```

For a machine-readable report, run `./benchmark --json`. Output goes to stdout.
A successful exit means all three methods ran and the checks passed. Compare
coverage separately. Run the harness tests with
`python3 -EsB -m unittest benchmarks.public.test_public`.

## What is compared

The [casebook](cases.json) exposes eight questions, hand-written expressions
for the two grep commands and 32 required source locations. These include a
superseded refresh, missing ownership, late results and two questions spanning
multiple files. Each method gets **one request per question** and up to
**8,192 visible bytes** by default. Use `./benchmark --kib 16` for the
managed server's usual 16 KiB allowance. This changes the budget for
all methods. Add `--terms` to either run to vary only the grep input.
All three read the same 12 Python modules from
[Nexa_Code's navigator](../../experimental/navigator), 1,612 lines in total.
No credentials, private repositories, model, network, paid compute or
preconfigured index are needed.

| Method | Input and output |
|---|---|
| Nexa_Code | One natural-language `investigate` over stdio on the prepared server in this checkout. Pass the temporary checkout, question, `context=[]` and byte limit. No symbol or path hints. Only opened `items` count toward coverage. Count compact JSON bytes of `structuredContent`, including session metadata and suggestions. |
| git grep | `git grep --threads=1 -n -i -E -C 4 -e "$pattern" HEAD -- <files>` on the pinned tree. |
| grep | `grep -n -i -E -C 4 -e "$pattern" <files>` on a byte-verified clean checkout. |

Both grep commands receive the same published expression and explicit sorted
file list. They get four adjacent lines on either side. Count stdout including
file labels, separators, context, newlines and Git's `HEAD:` prefixes. Only
complete records within the byte limit reach the scorer. Both commands finish
even if the output exceeds that limit. The cap applies to what the reader sees.
It does not bound disk reads or total transport.

## How much does the search expression matter?

Run `./benchmark --terms` to change just the grep input. This additional
diagnostic was designed after seeing the first results. Use `--terms --json`
to inspect the generated expressions. Lowercase each question, take distinct
ASCII words made of letters, digits and underscores with four or more characters,
then join in first-seen order with regex alternation. There is no stemming,
term weighting, stop list, path selection or search refinement. A developer
with domain knowledge can usually write a more selective pattern.

The `all_files` count requires at least one visible source line from every
required file for that case. It does not require the right lines. For both
grep methods the JSON also reports `raw_hits` and `raw_bytes` on complete
stdout before clipping. These fields explain losses in filename order.
They are scored after timing and never included in the capped score. The
MCP server enforces its allowance internally. No unrestricted result is
available for the same request.

The 0.6.3 [pattern run](../../site/results.json) and [question-word
control](../../site/terms.json) include per-case queries, required coordinates,
visible ranges, misses, truncation and timings. See the version in the JSON
before comparing an archived run to a new run.

## Replay the published comparison

From a Git checkout of `interactive-v0.6.4.dev1` containing the 0.6.3 commit, run one command per comparison. A shallow checkout may first need `git fetch --depth=1 origin tag interactive-v0.6.3`. The release tarball can run the three-way quick check above. The four-way mode needs Git history and `tar`.

```sh
./benchmark --compare fresh --kib 8
```

Select `original`, `transfer` or `fresh` and `8` or `16`. The command prints JSON and removes the temporary control and indexes when it exits. It uses the exact 0.6.3 revision and the same isolated index for both MCP servers. The [original questions](cases.json), [additional panels and regexes](panels), [six recorded runs](../../site/data) and [results](../../docs/0.6.4.dev1.md) are public. The independent panel was held out until this build was frozen. Future work should treat these questions as exposed.

## Compare a candidate to 0.6.3

Run from the candidate checkout with the release tag available. Use a separate
source copy for the control. Both servers use the same temporary index made by
the control. Each request checks the revision and the bytes delivered to the
reader. The two processes stay open and take turns with both grep commands.

```sh
control=$(mktemp -d)
git archive interactive-v0.6.3 -- experimental artifacts/retrieval-definition-context/source/nexa_code | tar -x -C "$control"
for cap in 8192 16384; do
  python3 -EsB -m benchmarks.public.compare --stable "$control" \
    --suite original --panel benchmarks/public/cases.json --cap "$cap" \
    > "$control/original-$cap.json"
done
```

The `original`, `transfer` and `fresh` suites pin trees of 12, 23 and 48
modules respectively. Supply a separate casebook with the same shape as
[`cases.json`](cases.json) for each tree. The suite name selects the tree
only. Keep new questions, expressions and keys outside the index. Pass
`--patterns FILE` for a JSON map of case IDs to regexes. A case without a
pattern uses the question-word control. The JSON records the actual regex.

Review `delta.lost_lines` and `delta.lost_pins` per question and budget.
The former counts every missing source coordinate, including lines outside
the answer key. A net gain can conceal a loss. The check covers the first
response only. It says nothing about the evidence a later call could retrieve.

## Reproduce and audit

1. [Fixture construction](fixture.py) uses fixed names, file modes, LF endings,
   Git identity and timestamps. It refuses a different commit than
   `6f1868fb2340620c8cbdf538f13e2ef83414f682`. This is a synthetic Git commit of
   public source files, distinct from a release commit. The casebook and keys
   stay outside the indexed tree. Compare the reported casebook SHA-256 as well.
2. The [readers](readers.py) use a temporary registry, HOME, profile and repository.
   The launcher verifies or prepares the ignored `experimental/.runtime-pin` dependency
   from the source archive. The temporary fixture and its indexes are removed on exit.
   A version mismatch, failed command, changed checkout or incorrect source aborts the run.
3. [Scoring](__main__.py) checks each delivered range against the corresponding
   Git blob's path, inclusive line numbers and exact text. Every required line
   counts at most once per question. A question is complete when all its required
   lines were delivered. The report includes retrieved ranges and missed lines
   so you can inspect scoring decisions directly.
4. One untimed pass warms each question and method. Three serial timed passes
   rotate which method runs first. The reported 24 timings per method exclude
   warmup. All four passes must agree on ranges, hits and byte counts. Coverage
   counts the eight distinct questions only. Mean bytes are per question.
5. Time runs from a request to receipt of its response, including local process
   startup for each grep command and JSON-RPC request and reply processing for
   the persistent MCP server. It excludes scoring. The median averages the two
   middle timings. P95 uses nearest rank, the 23rd sorted timing out of 24.
   Bootstrap, Git setup, initial indexing and MCP initialization are reported
   separately. Hardware, OS caches, Git, grep and SQLite versions can affect results.

## Interpret the result

This measures the source returned on a first request. A hand-written pattern
already encodes knowledge the natural-language query may lack. The fixture also
contains the tool's own code. It is small, public and exposed to development.
It cannot establish blind generalization, citation relevance, answer accuracy,
or an end-to-end speedup for engineers. Compare [decision evidence](../../docs/decision-evidence.md)
separately. Those studies require private inputs and cannot be reproduced
from this public fixture.
