"""Read-only source verification of handwritten case anchors; no endpoint use.
Run before independent review and again before final freeze. This validates
identity/shape, not semantic correctness, which requires the separate review.
"""
from pathlib import Path
import collections, hashlib, json, subprocess, ast
ROOT=Path(__file__).resolve().parent

def digest(data): return hashlib.sha256(data).hexdigest()
def main():
    inventory=json.loads((ROOT/'draft/inventory.json').read_text())
    rows=[]
    for split in ['development','acceptance']:
        data=(ROOT/'draft'/f'{split}.jsonl').read_bytes()
        assert digest(data)==inventory['files'][f'draft/{split}.jsonl']
        part=[json.loads(l) for l in data.splitlines()]
        assert len(part)==150 and all(r['split']==split for r in part)
        rows+=part
    assert len({r['id'] for r in rows})==300
    assert len({r['question'] for r in rows})==300
    cats=collections.Counter(r['category'] for r in rows)
    assert len(cats)==6 and set(cats.values())=={50}
    splits=collections.Counter((r['category'],r['split']) for r in rows)
    assert set(splits.values())=={25}
    blobs={}; references=0
    for r in rows:
        anchors=r['passage_judgment']['allowed_support']
        assert anchors and r['rationale']
        assert bool(r['acceptable_alternative_groups'])==r['expected']['primary_result_required']
        assert r['expected']['abstention_required'] != r['expected']['primary_result_required']
        for a in anchors:
            key=(a['repo'],a['sha'],a['path'])
            if key not in blobs:
                text=subprocess.check_output(['git','-C',a['repo'],'show',a['sha']+':'+a['path']])
                blob=subprocess.check_output(['git','-C',a['repo'],'rev-parse',a['sha']+':'+a['path']],text=True).strip()
                ast.parse(text)
                blobs[key]=(text,blob)
            raw,blob=blobs[key]; assert blob==a['git_blob']; lines=raw.decode().splitlines(keepends=True)
            span=''.join(lines[a['line_start']-1:a['line_end']]).encode()
            assert digest(span)==a['span_sha256'],(r['id'],a['path'])
            references+=1
    case_inv={r['id']:r['content_sha256'] for r in inventory['cases']}
    assert all(digest(json.dumps(r,sort_keys=True,ensure_ascii=False).encode())==case_inv[r['id']] for r in rows)
    receipt=dict(state='draft_identity_verified_semantics_pending_independent_review',cases=len(rows),categories=dict(cats),
                 split_counts=dict(collections.Counter(r['split'] for r in rows)),files_verified=len(blobs),references_verified=references,
                 expected_status_counts=dict(collections.Counter(r['expected']['status_class'] for r in rows)),
                 files=inventory['files'],endpoint_calls=0)
    (ROOT/'draft/identity-validation.json').write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
    print(json.dumps(receipt,sort_keys=True,indent=2))
if __name__=='__main__': main()
