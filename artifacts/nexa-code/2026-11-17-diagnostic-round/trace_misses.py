"""Read-only tracing of the frozen failures without changing retrieval."""
import json
from pathlib import Path
import sys

from lab_memory_mcp.config import load_config
from nexa_code.evidence import read_evidence

root = Path(__file__).parent
records = json.loads((root/'fresh.json').read_text())['records']
traces = []
for record in records:
    if record['expected'] is None or record['complete']:
        continue
    observation = {}
    def trace(frame, event, arg):
        if frame.f_code.co_name == 'behavior_relationship' and event == 'return':
            observation.update(
                return_line=frame.f_lineno,
                kind=frame.f_locals.get('kind'),
                uncovered_terms=sorted(frame.f_locals.get('uncovered', set())),
                route_selected='finder' in frame.f_locals,
            )
        return trace
    sys.settrace(trace)
    try:
        read_evidence(load_config(),'nexa','ba09210c4385a6259c9b23dd65800cacad8029d0',record['question'])
    finally:
        sys.settrace(None)
    traces.append(dict(question=record['question'],**observation))
(root/'miss-traces.json').write_text(json.dumps(traces,indent=2))
print(json.dumps(traces,indent=2))
