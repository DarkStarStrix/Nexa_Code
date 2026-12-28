"""HALO's local trace engine only. No provider, agent runtime, telemetry or shell tools."""

import argparse
import asyncio
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import tempfile

from experimental.local_storage import active_root, check_path, local_only
from ..decisions import receipt, compare
from ..inputs import read, digest
from ..metrics import require
from ..store import locked, output
from .traces import spans, analyze


async def run(root, dev):
    require(version("halo-engine") == "0.3.5", "Expected halo-engine 0.3.5")
    from engine.traces.trace_index_builder import TraceIndexBuilder
    from engine.traces.trace_store import TraceStore
    from engine.traces.models.trace_index_config import TraceIndexConfig
    from engine.traces.models.trace_query_models import TraceFilters
    from engine.traces.models.canonical_span import SpanRecord

    manifest = digest(root / "SHA256SUMS")
    rows = receipt(root, dev)
    keys = read(root / "qual/keys.json")
    repos = read(root / "repos.json")
    summary = compare(rows, dev)
    folder = output(active_root() / "suite" / "halo" / "v2" / manifest)
    report = []
    with locked(folder):
        for s in summary:
            arm, cap = s["v"], s["cap"]
            batch = []
            for (k, v, c), r in rows.items():
                if (v, c) != (arm, cap):
                    continue
                attempt = read(root / "qual/attempts" / f"{k}-{v}-{c}.json")
                for event in spans(dev, attempt, r, repos[r["repo"]]["sha"], keys[k]):
                    batch.append(SpanRecord.model_validate(event).model_dump_json())
            require(
                len(batch) < TraceIndexBuilder.SMALL_FILE_THRESHOLD,
                "Refusing parallel index build",
            )
            data = ("\n".join(batch) + "\n").encode()
            path = output(folder / (hashlib.sha256(data).hexdigest() + ".jsonl"))
            if not path.exists():
                with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
                    f.write(data)
                Path(f.name).replace(path)
            require(check_path(path).read_bytes() == data, "Corrupt trace batch")
            # Only the small derived index is transient. Never trust reused offsets.
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                index = await TraceIndexBuilder.ensure_index_exists(
                    path, TraceIndexConfig(index_dir=Path(tmp))
                )
                store = TraceStore.load(path, index)
                result = analyze(store, TraceFilters(agent_names=[f"dev{arm}"]))
            counts = result["counts"]
            require(
                counts.get("supported", 0) == s["full"]
                and counts.get("false_claim", 0) == len(s["wrong"])
                and counts["follow_gain"] == s["follow_gained"]
                and counts["initial_pins"] == s["initial_hits"]
                and sum(x["new_pins"] for x in result["reads"].values())
                == s["exact"] - s["initial_hits"]
                and sum(x["closes"] for x in result["reads"].values())
                == s["follow_closed"],
                "HALO disagrees with suite",
            )
            report.append(dict(arm=arm, cap=cap, file=path.name, **result))
        require(digest(root / "SHA256SUMS") == manifest, "Receipt changed")
        data = (
            json.dumps(
                dict(study=dev, engine=version("halo-engine"), records=report),
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )
        target = output(folder / "summary.json")
        if target.exists():
            require(target.read_text() == data, "Summary differs from previous result")
        else:
            with target.open("x") as f:
                f.write(data)
    return target


if __name__ == "__main__":
    local_only()
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--dev", required=True, type=int)
    args = parser.parse_args()
    print(asyncio.run(run(check_path(args.receipt), args.dev)))
