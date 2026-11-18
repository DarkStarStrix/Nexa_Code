"""Persist and deterministically check actual app-connected tool observations.

Calls are made through the app connector, not through the isolated candidate.
No automated overlap heuristic grants semantic relevance or completeness.
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
EVALUATOR = ROOT.parent / "nexa-code-qualification-v4/evaluator"
sys.path.insert(0, str(EVALUATOR))
from run import verify_frozen, write, utc, timing_summary
from judge import SourceVerifier, canonical, digest, evaluate, summarize
from normalize import normalize

OUT = ROOT / "connected-tool-development"
CORPUS = ROOT.parent / "nexa-code-qualification-v4/evaluation"


def initialize():
    rows, validation = verify_frozen(CORPUS, "development")
    OUT.mkdir(exist_ok=False)
    for folder in ("raw", "normalized", "judgments", "timings"):
        (OUT / folder).mkdir()
    write(OUT / "validation.json", validation)
    write(OUT / "cases.json", [dict(id=r["id"], question=r["question"], sha=r["sha"]) for r in rows])
    write(OUT / "manifest.json", dict(state="running", split="development", started_utc=utc(),
          endpoint="actual app-connected mcp__nexa_code__read_evidence", reported_version_at_probe="0.4.1",
          runtime_code_identity_verified=False, endpoint_calls=0, expected_cases=150,
          scope="Frozen development only; no acceptance/adversarial execution or installed changes.",
          semantic_judgments="Unresolved unless independently source-reviewed; no new agents authorized.",
          latency_context="App connector observations after an initial probe; no cold or controlled SLO claim."))


def ingest(batch):
    cases = {r["id"]: r for r in map(json.loads, (CORPUS / "frozen/development.jsonl").read_text().splitlines())}
    adapter = json.loads((ROOT / "dev-adapter.json").read_text())
    verifier = SourceVerifier()
    for item in batch:
        case = cases[item["case_id"]]
        name = case["id"] + ".json"
        raw_path = OUT / "raw" / name
        if raw_path.exists():
            raise ValueError("Refusing to overwrite a connected endpoint result")
        write(raw_path, item["raw"])
        normalized = normalize(item["raw"], adapter)
        judgment = evaluate(case, normalized, verifier)
        judgment.update(raw_result_sha256=digest(canonical(item["raw"])), normalized_result_sha256=digest(canonical(normalized)))
        write(OUT / "normalized" / name, normalized)
        write(OUT / "judgments" / name, judgment)
        write(OUT / "timings" / name, {k: item[k] for k in ("case_id", "start_utc", "elapsed_ms", "transport_error")})
    manifest = json.loads((OUT / "manifest.json").read_text())
    manifest["endpoint_calls"] = len(list((OUT / "raw").glob("*.json")))
    manifest["last_persisted_utc"] = utc()
    write(OUT / "manifest.json", manifest)


def finish():
    judgments = [json.loads(p.read_text()) for p in sorted((OUT / "judgments").glob("*.json"))]
    order = json.loads((OUT / "cases.json").read_text())
    timings = [json.loads((OUT / "timings" / (case["id"] + ".json")).read_text()) for case in order
               if (OUT / "timings" / (case["id"] + ".json")).exists()]
    summary = summarize(judgments)
    summary["timing_ms"] = timing_summary(timings)
    summary["qualification"] = "Not qualified: runtime code identity unverified; semantic gates remain explicitly unresolved."
    summary["timing_order"] = "Actual frozen request order, not alphabetical artifact filename order."
    write(OUT / "summary.json", summary)
    manifest = json.loads((OUT / "manifest.json").read_text())
    manifest.update(state="complete" if len(judgments) == 150 else "incomplete", finished_utc=utc(),
                    artifact_hashes={str(p.relative_to(OUT)): digest(p.read_bytes()) for p in OUT.rglob("*.json") if p.name != "manifest.json"})
    write(OUT / "manifest.json", manifest)
    print(json.dumps(summary))


if __name__ == "__main__":
    if sys.argv[1] == "init": initialize()
    elif sys.argv[1] == "ingest": ingest(json.loads(sys.argv[2]))
    elif sys.argv[1] == "finish": finish()
    elif sys.argv[1] == "finish-checked":
        import shutil
        original = OUT
        OUT = OUT.with_name(OUT.name + "-checked")
        shutil.copytree(original, OUT)
        finish()
    else: raise SystemExit("Expected init, ingest or finish")
