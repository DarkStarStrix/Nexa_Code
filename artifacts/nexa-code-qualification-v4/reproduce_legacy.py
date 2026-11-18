import argparse,json,sys,unittest
from pathlib import Path
root=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,default=root/'candidate-source');parser.add_argument('--out',required=True);args=parser.parse_args()
sys.path[:0]=[str(args.source.resolve()),str((args.source/'tests').resolve())]
if any((root/(args.out+'.'+ext)).exists() for ext in ('json','log')): raise SystemExit('Refusing to overwrite a prior result')
before=json.loads((root.parent/'nexa-code-redesign-v3/release/suite-summary.json').read_text());names=[]
for entry in before['failed_ids']:
 name,rest=entry.split(' (',1);module=rest.rstrip(')');names.append(module)
suite=unittest.defaultTestLoader.loadTestsFromNames(names)
with (root/(args.out+'.log')).open('w') as stream:r=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
summary={'total':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'failed_ids':[str(t) for t,_ in r.failures+r.errors]};(root/(args.out+'.json')).write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary))
