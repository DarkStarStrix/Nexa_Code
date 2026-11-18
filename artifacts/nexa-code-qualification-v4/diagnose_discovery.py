"""Development-only discovery instrumentation; gold never enters retrieval."""
import importlib
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "candidate-source"))
from nexa_code.config import load_config
from nexa_code.service import retrieve

search = importlib.import_module("nexa_code.source_search")
config = load_config(ROOT / "candidate-dev2-config.toml")
cases = [json.loads(line) for line in (ROOT / "evaluation/frozen/development.jsonl").read_text().splitlines()]
results = []
original_rank = search.ranked_candidates
original_prepare = search.Query.prepare
for case in cases:
    discovery = []
    prepared = set()
    def rank(*args, **kwargs):
        rows = original_rank(*args, **kwargs)
        discovery.extend(dict(path=os.fsdecode(r[0]), name=r[3], start=r[4], end=r[5]) for r in rows)
        return rows
    def prepare(query, paths):
        paths = list(paths)
        prepared.update(paths)
        return original_prepare(query, paths)
    with patch.object(search, "ranked_candidates", rank), patch.object(search.Query, "prepare", prepare):
        # Match the frozen development endpoint adapter: scope restrictions
        # expressed in prose are not silently converted into tool arguments.
        response = retrieve(config, case["question"], repo="nexa", sha=case["sha"])
    gold = [span for group in case["acceptable_alternative_groups"] for span in group.get("all_required", [])]
    # Intersection is a discovery diagnostic, never a relevance judgment.
    gold_paths = {span["path"] for span in gold}
    results.append(dict(id=case["id"], category=case["category"],
                        fts_rows=discovery, prepared_paths=sorted(prepared),
                        exemplar_paths=sorted(gold_paths),
                        exemplar_in_fts=bool(gold_paths & {r["path"] for r in discovery}),
                        exemplar_prepared=bool(gold_paths & prepared),
                        output_paths=[p["path"] for p in response.get("excerpts", [])],
                        status=response["status"]))
path = ROOT / "development-discovery-diagnostic.json"
if path.exists():
    raise SystemExit("Refusing to overwrite discovery evidence")
path.write_text(json.dumps(results, indent=2) + "\n")
print(json.dumps(dict(cases=len(results), exemplar_in_fts=sum(r["exemplar_in_fts"] for r in results),
                      exemplar_prepared=sum(r["exemplar_prepared"] for r in results))))
