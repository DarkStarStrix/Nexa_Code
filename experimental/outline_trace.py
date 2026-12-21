"""Audit outline boundaries offline. The MCP server receives no reference lines."""

import ast
from collections import Counter
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path
import sys
import time

from nexa_code.config import load_config
from nexa_code.evidence import result_size, verified_blob
from nexa_code.repository import Revision
from experimental.navigator.search import Catalog
from experimental.navigator.session import digest
from experimental.real import inputs, measure


def legacy(catalog, first):
    """Reproduce the 0.3 source-order page and retain its unpaged order."""
    origins = {}
    known = set()
    for item in first["items"]:
        origins.setdefault(item["path"], item["ref"])
        known.add(item["ref"])
    order = []
    snapshot = digest([str(x) for x in catalog.key] + [""])
    for row in zip_longest(*(catalog.by_path.get(path, ()) for path in origins)):
        for loc in row:
            if loc is None:
                continue
            ref = digest((snapshot, loc.path, loc.blob, loc.start, loc.end))
            if ref not in known:
                known.add(ref)
                order.append(
                    dict(
                        ref=ref,
                        origin=origins[loc.path],
                        path=loc.path,
                        name=loc.name,
                        span=[loc.start, loc.end],
                    )
                )
    page = dict(
        repo=first["repo"],
        sha=first["sha"],
        scope="",
        operation="follow",
        items=[],
        omitted=[],
        session=first["session"],
        coverage="indexed_definitions_only",
    )
    for i, item in enumerate(order):
        page["items"].append(item)
        if i >= 32 or result_size(page) + result_size(first) + 32 > 8192:
            page["items"].pop()
            page["next_offset"] = i
            break
    return page, order


def lines(items):
    return {
        (x["path"], i) for x in items for i in range(x["span"][0], x["span"][1] + 1)
    }


def classify(line, raw, tree):
    if not raw.strip():
        return "separator"
    if raw.lstrip().startswith(b"#"):
        return "comment"
    for node in tree.body:
        if node.lineno <= line <= node.end_lineno:
            return type(node).__name__
        if any(
            d.lineno <= line < node.lineno for d in getattr(node, "decorator_list", ())
        ):
            return "decorator"
    return "other"


def trace(root, packets, original=None):
    sha, cases, before = inputs(root)
    rev = Revision(load_config(), "nexa", sha)
    catalog = Catalog(rev)
    entries = {e.path: e for e in rev.entries()}
    counts = Counter()
    causes = Counter()
    rows = []
    with rev.reader() as read:
        for case in sorted(cases, key=lambda c: c["id"]):
            key = case["id"]
            groups = [
                {
                    (r["path"], i)
                    for r in g["all_required"]
                    for i in range(r["line_start"], r["line_end"] + 1)
                }
                for g in case.get("acceptable_alternative_groups", [])
                if g["all_required"]
            ]
            if not groups:
                continue
            first, more = packets[key]
            old, order = legacy(catalog, first)
            if original is not None:
                a, b = original[key]
                if a != {**first, "session": a["session"]} or b != {
                    **old,
                    "session": b["session"],
                }:
                    raise ValueError("Legacy replay differs from saved 0.3 responses")
            base = lines(first["items"])
            prior = base | lines(old["items"])
            now = base | lines(more["items"])
            required = set.union(*groups)
            protected = {
                (p, i) for p, _, a, b in before[key] for i in range(a, b + 1)
            } & required
            counts["lost_required_lines"] += len((prior - now) & required)
            counts["gained_required_lines"] += len((now - prior) & required)
            counts["lost_protected_lines"] += len((prior - now) & protected)
            counts["gained_protected_lines"] += len((now - prior) & protected)
            ok = any(g <= now for g in groups)
            if any(g <= prior for g in groups):
                counts["already_complete"] += 1
                counts["regressed"] += int(not ok)
                continue
            paths = {x["path"] for x in first["items"]}
            possible = [g for g in groups if all(p in paths for p, _ in g)]
            if not possible:
                counts["missing_files"] += 1
                continue
            missing = min((g - prior for g in possible), key=len)
            ranks = set()
            kinds = Counter()
            for path in sorted({p for p, _ in missing}):
                raw = verified_blob(read, entries[path])
                body = raw.split(b"\n")
                tree = ast.parse(raw)
                for p, n in sorted(missing):
                    if p != path:
                        continue
                    rank = next(
                        (
                            i
                            for i, x in enumerate(order, 1)
                            if x["path"] == p and x["span"][0] <= n <= x["span"][1]
                        ),
                        None,
                    )
                    if rank:
                        ranks.add(rank)
                        kinds["paged"] += 1
                    else:
                        kinds[classify(n, body[n - 1], tree)] += 1
            if "paged" in kinds:
                cause = "mixed" if len(kinds) > 1 else "page"
            elif "decorator" in kinds:
                cause = "decorator"
            elif set(kinds) == {"separator"}:
                cause = "separator"
            else:
                cause = "module"
            causes[cause] += 1
            counts["recovered"] += int(ok)
            counts["cases_with_new_code_lines"] += int(ok and cause != "separator")
            rows.append(
                dict(
                    case=sha256(key.encode()).hexdigest()[:12],
                    reason=cause,
                    missing=dict(kinds),
                    old_items=len(old["items"]),
                    old_positions=sorted(ranks),
                    stop="limit"
                    if len(old["items"]) == 32 and "next_offset" in old
                    else "bytes"
                    if "next_offset" in old
                    else "exhausted",
                    recovered=ok,
                )
            )
            time.sleep(0.04)
    return dict(sha=sha, counts=dict(counts), causes=dict(causes), cases=rows)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    captured = {}
    report = measure(root, 1, capture=captured)
    print(json.dumps(dict(measurements=report, trace=trace(root, captured)), indent=2))
