"""Require full raw and normalized equality before retaining an old judgment."""
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parent
baseline = root.parent / 'nexa-code-qualification-v7/development-reviewed-final'
candidate = root / 'development-raw'

def read(path):
    return json.loads(path.read_text())

def without_version(value, container):
    value = json.loads(json.dumps(value))
    value[container].pop('server_version')
    return value

records = []
for path in sorted((baseline / 'raw').glob('*.json')):
    old = read(path)
    new = read(candidate / 'raw' / path.name)
    old_norm = read(baseline / 'normalized' / path.name)
    new_norm = read(candidate / 'normalized' / path.name)
    raw_equal = without_version(old, 'structuredContent') == without_version(new, 'structuredContent')
    normalized_equal = without_version(old_norm, 'identity_metadata') == without_version(new_norm, 'identity_metadata')
    records.append({
        'case_id': path.stem, 'raw_equal_except_version': raw_equal,
        'normalized_equal_except_version': normalized_equal,
        'prior_semantic_judgment_reusable': raw_equal and normalized_equal,
        'baseline_raw_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'candidate_raw_sha256': hashlib.sha256((candidate / 'raw' / path.name).read_bytes()).hexdigest(),
        'old_symbols': [h['symbol'] for h in old['structuredContent']['excerpts']],
        'new_symbols': [h['symbol'] for h in new['structuredContent']['excerpts']],
    })
assert len(records) == 150
changed = [r for r in records if not r['prior_semantic_judgment_reusable']]
summary = {
    'cases': len(records), 'unchanged_except_version': len(records) - len(changed),
    'changed_cases': changed,
    'equivalence_rule': 'Delete only server_version inside structuredContent and identity_metadata. Compare every remaining raw and normalized value, including readable text and list order.',
    'semantic_judgments_for_changed_cases': 'Require fresh source review; never inherit via gold overlap.'}
(root / 'development-output-comparison.json').write_text(json.dumps(summary, indent=2) + '\n')
(root / 'development-equivalence-ledger.json').write_text(json.dumps(records, indent=2) + '\n')
print(json.dumps(summary, indent=2))
