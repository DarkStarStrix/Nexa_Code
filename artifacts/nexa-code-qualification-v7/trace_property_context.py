"""Record candidate membership at the failing synthetic service boundary."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
source = Path(sys.argv[1]).resolve()
output = Path(sys.argv[2]).resolve()
sys.path.insert(0, str(source))
sys.path.insert(0, str(root / 'candidate-source/tests'))
from test_property_context import PropertyContextTests

receipt = {'source': str(source), 'trace': []}

def observe(frame, event, arg):
    if (event == 'return' and frame.f_code.co_name == 'source_search'
            and Path(frame.f_code.co_filename).name == 'source_search.py'):
        local = frame.f_locals
        receipt['trace'].append({
            'candidate_symbols': sorted(name for _, name in local.get('candidates', {})),
            'known_identifiers': local.get('known_identifiers'),
            'selected_symbols': local.get('selected'),
            'returned_symbols': [h['symbol'] for h in arg.get('excerpts', [])],
        })

case = PropertyContextTests('test_computed_property_retains_its_local_getter_dependency')
case.setUp()
try:
    sys.setprofile(observe)
    try:
        case.test_computed_property_retains_its_local_getter_dependency()
        receipt['regression_test'] = 'pass'
    except AssertionError as exc:
        receipt['regression_test'] = 'fail'
        receipt['assertion'] = str(exc)
finally:
    sys.setprofile(None)
    case.doCleanups()
output.write_text(json.dumps(receipt, indent=2) + '\n')
print(json.dumps(receipt))
