"""Post-retrieval citation audit. Answer-key-assisted reads never score as agent answers."""

from contextlib import contextmanager
from hashlib import sha256
import subprocess
import json
from pathlib import Path
import sys
import time

from nexa_code.config import load_config
from nexa_code.evidence import result_size, verified_blob
from nexa_code.repository import Revision
from nexa_code.retrieval import index_reader_session
from experimental.navigator.server import Navigator
from experimental.real import inputs
from experimental.replay import rpc


def select(group, items):
    """Cover each requested run with inspectable subranges, merging adjacent lines."""
    pending = {}
    for r in group["all_required"]:
        pending.setdefault(r["path"], set()).update(
            range(r["line_start"], r["line_end"] + 1)
        )
    refs = []
    for path, need in sorted(pending.items()):
        while need:
            a = min(need)
            candidates = [
                x
                for x in items
                if x["path"] == path and x["span"][0] <= a <= x["span"][1]
            ]
            if not candidates:
                return None
            item = max(candidates, key=lambda x: x["span"][1])
            b = a
            while b < item["span"][1] and b + 1 in need:
                b += 1
            refs.append(dict(ref=item["ref"], start=a, end=b))
            need.difference_update(range(a, b + 1))
    return refs


@contextmanager
def transport(config, strict):
    if not strict:
        with index_reader_session():
            yield Navigator(config).call
        return
    with subprocess.Popen(
        [sys.executable, "-P", "-B", "-m", "experimental.navigator"],
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:
        try:
            rpc(child, "initialize")

            def invoke(name, arguments):
                return rpc(child, "tools/call", name=name, arguments=arguments)[
                    "structuredContent"
                ]

            yield invoke
        finally:
            child.stdin.close()
    if child.returncode:
        raise RuntimeError("Server exited unsuccessfully")


def audit(root, trace, compact=False, strict=False):
    sha, cases, _ = inputs(root)
    config = load_config()
    rev = Revision(config, "nexa", sha)
    entries = {e.path: e for e in rev.entries()}
    target = {row["case"] for row in trace["cases"]}
    rows = []
    with transport(config, strict) as call, rev.reader() as reader:
        for case in sorted(cases, key=lambda c: c["id"]):
            k = sha256(case["id"].encode()).hexdigest()[:12]
            if k not in target:
                continue
            t = time.monotonic()
            # Keep both retrieval budgets frozen. Allow a separate validation read
            # beyond the cap so overflows can be measured and verified explicitly.
            a = call(
                "discover",
                dict(
                    question=case["question"],
                    repo="nexa",
                    sha=sha,
                    budget=4096,
                    max_bytes=8192 if strict else 65536,
                    limit=8,
                ),
            )
            b = call(
                "follow",
                dict(
                    session=a["session"],
                    direction="outline",
                    compact=compact,
                    refs=[i["ref"] for i in a["items"]],
                    limit=32,
                    budget=8192 - result_size(a),
                ),
            )
            if compact:
                if b["columns"] != ["input_ref_index", "ref", "start", "end", "name"]:
                    raise ValueError("Unexpected compact row format")
                locations = [
                    dict(
                        path=a["items"][idx]["path"],
                        ref=ref,
                        span=[start, end],
                        name=name,
                    )
                    for idx, ref, start, end, name in b["items"]
                ]
            else:
                locations = b["items"]
            items = a["items"] + locations
            lookup = {x["ref"]: x["path"] for x in items}
            choices = [
                refs
                for g in case["acceptable_alternative_groups"]
                if (refs := select(g, items))
            ]
            refs = min(choices, key=len)
            packets = [a, b]
            complete = True
            for i in range(0, len(refs), 16):
                selected = refs[i : i + 16]
                out = call("inspect", dict(session=a["session"], refs=selected))
                if (
                    out["sha"] != sha
                    or out["omitted"]
                    or len(out["items"]) != len(selected)
                ):
                    if (
                        not strict
                        or out["sha"] != sha
                        or not (out["omitted"] or "next_offset" in out)
                    ):
                        raise ValueError("Incomplete validation read")
                    complete = False
                    skipped = out.get("omitted_indices", [])
                    if [selected[j]["ref"] for j in skipped] != out["omitted"]:
                        raise ValueError("Unidentified omission")
                    selected = [
                        r
                        for j, r in enumerate(
                            selected[: out.get("next_offset", len(selected))]
                        )
                        if j not in skipped
                    ]
                for req, hit in zip(selected, out["items"], strict=True):
                    entry = entries[lookup[req["ref"]]]
                    lo, hi = req["start"], req["end"]
                    expected = b"\n".join(
                        verified_blob(reader, entry).split(b"\n")[lo - 1 : hi]
                    )
                    if (
                        hit["ref"],
                        hit["path"],
                        hit["blob"],
                        hit["start_line"],
                        hit["end_line"],
                        hit["text"].encode(hit.get("encoding", "utf-8")),
                    ) != (req["ref"], entry.path, entry.oid, lo, hi, expected):
                        raise ValueError("Incorrect source")
                packets.append(out)
            cost = sum(map(result_size, packets))
            if strict and cost > 8192:
                raise ValueError("Exceeded session budget")
            rows.append(
                dict(
                    case=k,
                    total=cost,
                    addresses=result_size(a) + result_size(b),
                    reads=sum(len(x["items"]) for x in packets[2:]),
                    fits=complete and cost <= 8192,
                )
            )
            time.sleep(max(0.08, 6 * (time.monotonic() - t)))
    if len(rows) != len(target):
        raise ValueError("Missing cases")
    return dict(
        sha=sha,
        compact=compact,
        strict_stdio=strict,
        verified=sum(x["fits"] or not strict for x in rows),
        fits_8192=sum(r["fits"] for r in rows),
        ranges=sum(r["reads"] for r in rows),
        cases=rows,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            audit(
                Path(sys.argv[1]),
                json.loads(Path(sys.argv[2]).read_text()),
                compact="--compact" in sys.argv,
                strict="--strict" in sys.argv,
            ),
            indent=2,
        )
    )
