import json,unittest
from pathlib import Path
root=Path(__file__).parent;suite=unittest.defaultTestLoader.discover(str(root/'candidate-source/tests'))
with (root/'full-suite.log').open('w') as stream:r=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
failed=sorted(str(t) for t,_ in r.failures+r.errors);before=json.loads((root.parent.parent/'nexa-code-redesign-v2/suite-summary.json').read_text())['failed_ids'];summary={'total':r.testsRun,'passed':r.testsRun-len(failed)-len(r.skipped),'failures':len(r.failures),'errors':len(r.errors),'skipped':len(r.skipped),'failed_ids':failed,'new_failures':sorted(set(failed)-set(before)),'resolved_failures':sorted(set(before)-set(failed))};(root/'suite-summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary))
