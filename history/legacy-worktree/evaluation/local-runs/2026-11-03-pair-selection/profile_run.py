import json,cProfile,pstats
from pathlib import Path
from nexa_code.workflow import evidence_workflow
from lab_memory_mcp.config import load_config
s=json.loads(Path('/Users/allanmurimiwandia/lab-memory-mcp/evaluation/local-runs/2026-11-03-whole-repo/frozen.json').read_text())
cfg=load_config();pr=cProfile.Profile();pr.enable()
for c in s['cases'][:12]: evidence_workflow(cfg,'nexa',s['sha'],c['question'])
pr.disable();pstats.Stats(pr).sort_stats('cumtime').print_stats(28)
