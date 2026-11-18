"""Profile measured slow development requests; not an SLO or quality run."""
import cProfile
import hashlib
import json
from pathlib import Path
import pstats
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "dev-source"))
from nexa_code.config import load_config
from nexa_code.service import retrieve

out = ROOT / "performance-profile"
out.mkdir(exist_ok=False)
cases = {c["id"]: c for c in map(json.loads, (ROOT.parent / "nexa-code-qualification-v4/evaluation/frozen/development.jsonl").read_text().splitlines())}
timings = [json.loads(p.read_text()) for p in (ROOT / "development-raw/timings").glob("*.json")]
slow = sorted(timings, key=lambda r: r["elapsed_ms"], reverse=True)[1:4]  # cold preparation excluded
config = load_config(ROOT / "dev-config.toml")
records = []
for timing in slow:
    case = cases[timing["case_id"]]
    profile = cProfile.Profile()
    start = time.perf_counter()
    result = profile.runcall(retrieve, config, case["question"], repo="nexa", sha=case["sha"])
    elapsed = (time.perf_counter() - start) * 1000
    profile.dump_stats(str(out / (case["id"] + ".pstats")))
    original = json.loads((ROOT / "development-raw/raw" / (case["id"] + ".json")).read_text())["structuredContent"]
    stats = pstats.Stats(profile).stats
    top = [dict(file=file, line=line, function=name, calls=value[1], self_ms=value[2] * 1000, cumulative_ms=value[3] * 1000)
           for (file, line, name), value in sorted(stats.items(), key=lambda item: item[1][3], reverse=True)[:25]]
    records.append(dict(case_id=case["id"], observed_mcp_ms=timing["elapsed_ms"], profiled_api_ms=elapsed,
                        output_equal_to_frozen_mcp=result == original, top=top))
(out / "summary.json").write_text(json.dumps(dict(purpose="causal hot-path diagnosis only; profiling overhead and direct API transport do not establish an MCP latency SLO", cases=records), indent=2) + "\n")
print(json.dumps([dict(case_id=r["case_id"], output_equal=r["output_equal_to_frozen_mcp"], top_functions=[(x["function"], round(x["self_ms"], 1), round(x["cumulative_ms"], 1)) for x in r["top"][:10]]) for r in records]))
