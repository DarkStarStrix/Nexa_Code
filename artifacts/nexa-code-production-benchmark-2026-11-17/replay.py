"""Replay the unchanged benchmark in a fresh sibling artifact directory."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--out', type=Path, required=True, help='New directory directly under workspace artifacts/')
args = parser.parse_args()
source = Path(__file__).resolve().parent
target = args.out.resolve()
if target.parent != source.parent:
    parser.error('Output must be a new sibling directory under workspace artifacts/')
if target.exists():
    parser.error('Refusing to overwrite existing benchmark evidence')
target.mkdir()
for name in ['run_benchmark.py', 'connected-example-global.json']:
    shutil.copy2(source / name, target / name)
print('Running the same400 requests x3 passes, installed0.5.4, fixed revision/budget/order.', flush=True)
print('The copied connected example is a recorded payload-equivalence reference, not a new live observation.', flush=True)
raise SystemExit(subprocess.call([sys.executable, str(target / 'run_benchmark.py')]))
