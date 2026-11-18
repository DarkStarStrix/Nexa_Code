"""Compare the same previously measured tail queries without semantic grading."""
import cProfile
import hashlib
import json
from pathlib import Path
import pstats
import sys
import time

ROOT = Path(__file__).resolve().parent
V5 = ROOT.parent / "nexa-code-qualification-v5"
source = Path(sys.argv[1]).resolve()
output = Path(sys.argv[2]).resolve()
output.mkdir(exist_ok=False)
sys.path.insert(0, str(source))
from nexa_code.config import load_config
from nexa_code.service import retrieve
import nexa_code.source_search

manifest = {str(p.relative_to(source)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (source / "nexa_code").glob("*.py")}
cases = {c["id"]: c for c in map(json.loads, (V5.parent / "nexa-code-qualification-v4/evaluation/frozen/development.jsonl").read_text().splitlines())}
selected = [r["case_id"] for r in json.loads((V5 / "performance-profile/summary.json").read_text())["cases"]]
config = load_config(V5 / "dev-config.toml")
records = []
for case_id in selected:
    case = cases[case_id]
    kwargs = dict(repo="nexa", sha=case["sha"])
    start = time.perf_counter()
    result = retrieve(config, case["question"], **kwargs)
    elapsed = (time.perf_counter() - start) * 1000
    original = json.loads((V5 / "development-raw/raw" / (case_id + ".json")).read_text())["structuredContent"]
    profile = cProfile.Profile()
    profiled = profile.runcall(retrieve, config, case["question"], **kwargs)
    stats = pstats.Stats(profile).stats
    profile.dump_stats(str(output / (case_id + ".pstats")))
    top = [dict(file=k[0], line=k[1], function=k[2], calls=v[1], self_ms=v[2]*1000, cumulative_ms=v[3]*1000)
           for k, v in sorted(stats.items(), key=lambda item: item[1][3], reverse=True)[:25]]
    records.append(dict(case_id=case_id, elapsed_ms=elapsed, output_equal_to_frozen_v5=result == original,
                        profiled_output_equal=profiled == original, top=top))
after = {str(p.relative_to(source)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (source / "nexa_code").glob("*.py")}
assert after == manifest, "Source drift during profile"
summary = dict(source=str(source), source_hashes=manifest, scope="Three development tail queries; direct API diagnosis, not a controlled MCP SLO qualification", records=records)
(output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps([dict(case_id=r["case_id"], elapsed_ms=r["elapsed_ms"], output_equal=r["output_equal_to_frozen_v5"] and r["profiled_output_equal"]) for r in records]))
