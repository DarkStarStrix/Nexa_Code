"""Run frozen real-repository workflows over stdio, preserving complete local receipts."""
import argparse
import hashlib
import io
import json
import math
import random
import statistics
import time
from functools import cache
from pathlib import Path
from lab_memory_mcp.config import LabMemoryConfig, RegistrySource
from nexa_code.repository import Revision
from stress_replay import client, git_arm

FROZEN = 'e73a90aa69aa19ff52f6c7a59784975fc72c56723abe329b14adac5c0188e943'
MANIFESTS = {'real_workflows_v8.json': 'f25cb647ddb46416265ef48c2f056a48150e240a9b9eeebc4666d23cd65851e1', 'real_workflows_v7.json': '2783e4d6fc1b21077747cfd5300bf9b5b1d775840d136211ff47c2c4d9b7bad3', 'real_workflows_v6.json': 'e9a2cd6f7c73ec8cf46e24b03414b8442277d2c7cf40a521b50d5548c5e0aa45', 'real_workflows_v5.json': '0c3d55ac47b40718b6b6b2ffd2e0e64cf5476f962a74b537c5eba071e9ca8166', 'real_workflows_v4.json': 'c2f5c93060e9fa386a96443f40494efb675d1c27aa21d3afe3958b5d396c9942', 'real_workflows_v3.json': '6c8ded806499c31147dc055ef01fe8d7c820930b9e4d42e2c5e4b48b411926a1', 'real_workflows_v1.json': FROZEN, 'real_workflows_v2.json': 'edab1022b4e7a0a3939bfbdf599f33d9450418eaf00bf2ba4e6c7e5fe4fbdd47'}


def replay(args):
    raw = args.manifest.read_bytes()
    digest = MANIFESTS.get(args.manifest.name)
    if digest is None or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('Frozen real-workflow manifest changed')
    spec = json.loads(raw)
    repo, db = args.repo.resolve(), args.db_path.resolve()
    revision = Revision(LabMemoryConfig(db_path=db, sources=[RegistrySource('nexa', repo, kind='repository')]), 'nexa', spec['base_sha'])
    allowed = {e.path: e.oid for e in revision.entries()}

    @cache
    def lines(blob):
        return list(io.BytesIO(revision.git('cat-file', 'blob', blob)))

    for case in spec['cases']:
        for g in case['gold']:
            assert allowed[g['path']] == g['blob']
            assert lines(g['blob'])[g['line']-1].decode().rstrip('\r\n') == g['text']
    with args.output.open('x') as log, client(repo, db, args.binary) as rpc:
        assert 'evidence_workflow' in [t['name'] for t in rpc('tools/list', {})['tools']]
        for round_id in range(args.repeats + 1):
            cases = spec['cases'].copy()
            random.Random(1803 + round_id).shuffle(cases)
            for i, case in enumerate(cases):
                for arm in ('mcp', 'git') if (i+round_id) % 2 else ('git', 'mcp'):
                    arguments = dict(repo='nexa', sha=spec['base_sha'], question=case['q'], scope=case['scope'], max_bytes=8192)
                    request = dict(name='evidence_workflow', arguments=arguments)
                    row = dict(id=case['id'], round=round_id, arm=arm, fresh=case['fresh'], group=case['group'], kind=case['kind'], manifest_sha256=digest, request=request if arm=='mcp' else dict(literal=case['literal'],sha=spec['base_sha'],scope=case['scope']))
                    started = time.perf_counter()
                    try:
                        if arm == 'mcp':
                            envelope = rpc('tools/call', request)
                            result = envelope['structuredContent']
                            row['envelope'] = envelope
                        else:
                            result = git_arm(revision, allowed, case)
                        row['ms'] = (time.perf_counter()-started)*1000
                        row['output'] = result
                        assert (result['repo'], result['sha'], result['scope']) == ('nexa', spec['base_sha'], case['scope'])
                        if arm == 'mcp':
                            assert len(json.dumps(result,separators=(',',':')).encode()) <= 8192
                        places, ranks = [], []
                        for n, hit in enumerate(result['excerpts']):
                            path, blob, lo, hi = hit['path'], hit['blob'], hit['start_line'], hit['end_line']
                            assert allowed[path] == blob and (not case['scope'] or path.startswith(case['scope']+'/'))
                            assert 1 <= lo <= hi <= len(lines(blob))
                            actual = b''.join(lines(blob)[lo-1:hi])
                            if 'encoding' in hit:
                                assert actual == hit['text'].encode(hit['encoding'])
                            else:
                                assert actual.removesuffix(b'\n').decode() == hit['text']
                            if n < 2:
                                assert hi-lo < 12 and lo <= hit['anchor_line'] <= hi
                            ranks.append([g['role'] for g in case['gold'] if path == g['path'] and lo <= g['line'] <= hi])
                            places.append([path,lo,hi])
                        row.update(status=result['status'], link=bool(result.get('first',result).get('link')), ranks=ranks,places=places)
                    except Exception as exc:
                        row.update(ms=(time.perf_counter()-started)*1000, error=repr(exc))
                    print(json.dumps(row), file=log, flush=True)
            print(f'Finished round {round_id}', flush=True)


def summarize(spec, path, digest=FROZEN):
    data = [json.loads(s) for s in path.read_text().splitlines()]
    cases = {c['id']: c for c in spec['cases']}
    rounds = sorted({r['round'] for r in data})
    expected = {(arm,id,n) for arm in ('mcp','git') for id in cases for n in rounds}
    assert len(data) == len(expected) and {(r['arm'],r['id'],r['round']) for r in data} == expected
    assert all(r['manifest_sha256']==digest for r in data)
    result = {}
    for arm in ('mcp','git'):
        rows = [r for r in data if r['arm']==arm and r['round']]
        details = {}
        for id,c in cases.items():
            copies = [r for r in rows if r['id']==id]; row = copies[0]
            primary = {v for vs in row.get('ranks',[])[:2] for v in vs}
            any_evidence = {v for vs in row.get('ranks',[]) for v in vs}
            positive = c['kind'] in ('pair','workflow')
            outcome = ('complete' if {'implementation','test'} <= primary else 'partial' if primary & {'implementation','test'} else 'miss') if positive else ('abstained' if not row.get('places') and row.get('status') in ('empty','insufficient_evidence') else 'unwanted_candidates')
            details[id] = dict(outcome='error' if 'error' in row else outcome, fresh=c['fresh'], group=c['group'], positive=positive, documentation='documentation' in any_evidence if c['kind']=='workflow' else None, stable=len({json.dumps([r.get(k) for k in ('status','link','ranks','places','error')]) for r in copies})==1, ranks=row.get('ranks'), places=row.get('places'),status=row.get('status'), false_pair=bool(positive and row.get('link') and not primary), error=row.get('error'))
        times = sorted(r['ms'] for r in rows)
        result[arm] = dict(cases=details, complete=sum(c['outcome']=='complete' for c in details.values()), fresh_complete=sum(c['fresh'] and c['outcome']=='complete' for c in details.values()), abstentions=sum(c['outcome']=='abstained' for c in details.values()), docs=sum(c['documentation'] is True for c in details.values()), errors=sum('error' in r for r in data if r['arm']==arm), unstable=sum(not c['stable'] for c in details.values()), p50_ms=statistics.median(times), p95_ms=times[math.ceil(.95*len(times))-1],timed_calls=len(rows), false_pairs=sum(c['false_pair'] for c in details.values()))
    return result


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,required=True);p.add_argument('--db-path',type=Path,required=True)
    p.add_argument('--manifest',type=Path,required=True);p.add_argument('--binary',required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--repeats',type=int,default=3)
    args=p.parse_args()
    if args.repeats<1: p.error('At least one measured round is required')
    replay(args)
    result=summarize(json.loads(args.manifest.read_text()),args.output,MANIFESTS[args.manifest.name])
    args.output.with_suffix('.summary.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({a:{k:v for k,v in s.items() if k!='cases'} for a,s in result.items()},indent=2))
