#!/usr/bin/env python3
"""Frozen, source-backed retrieval evaluation. Default split: development.
No candidate call occurs with --validate-only. Unsupported semantic judgments
remain unjudged; neither gold overlap nor an empty result manufactures a pass.
"""
from pathlib import Path
import argparse,collections,datetime,hashlib,json,sys,time,statistics,math
from judge import SourceVerifier,evaluate,summarize,canonical,digest
from normalize import normalize
from transports import MCP
HERE=Path(__file__).resolve().parent
EVALUATION=HERE.parent/'evaluation'

def load(path):return json.loads(Path(path).read_text())
def write(path,obj):Path(path).write_text(json.dumps(obj,sort_keys=True,ensure_ascii=False,indent=2)+'\n')
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()

def verify_frozen(root,split,verify_source=True):
    manifest=load(root/'frozen/manifest.json')
    assert manifest['state']=='frozen_source_reviewed_before_candidate_execution'
    assert manifest['endpoint_calls_before_freeze']==0
    assert manifest['primary_cases']==300 and manifest['development_cases']==manifest['acceptance_cases']==150
    # Always verify all three frozen file hashes before any run, regardless of selected split.
    for name,info in manifest['files'].items():
        raw=(root/name).read_bytes()
        if digest(raw)!=info['sha256']:raise ValueError('Frozen file hash mismatch: '+name)
        # Byte-level hash validation for withheld files does not expose question text.
    for name,expected in manifest['provenance'].items():
        if digest((root/name).read_bytes())!=expected:raise ValueError('Frozen provenance hash mismatch: '+name)
    path='frozen/'+split+'.jsonl';raw=(root/path).read_bytes();rows=[json.loads(l) for l in raw.splitlines()]
    assert len(rows)==manifest['files'][path]['count']
    assert len({r['id'] for r in rows})==len(rows)
    assert len({r['question'] for r in rows})==len(rows)
    inv={r['id']:r['content_sha256'] for r in manifest['files'][path]['cases']}
    source=SourceVerifier();spans=0
    for r in rows:
        for key in ['id','category','split','question','repo','sha','expected']:
            if key not in r:raise ValueError('Missing frozen field '+key)
        assert r['split']==split and r['sha']==manifest['source_commit']
        assert r['expected']['primary_result_required'] != r['expected']['abstention_required']
        assert r['expected']['status_class'] in ['source_supported','behavior_supported','insufficient_evidence']
        if digest(json.dumps(r,sort_keys=True,ensure_ascii=False).encode())!=inv[r['id']]:raise ValueError('Case hash mismatch: '+r['id'])
        if 'passage_judgment' in r:aa=r['passage_judgment']['allowed_support']
        else:aa=r.get('gold',[])+r.get('corrective_context',[])
        assert aa
        for a in aa:
            if not verify_source:continue
            b,blob=source.read(r['repo'],r['sha'],a['path']);lines=b.decode().splitlines(keepends=True)
            start=a.get('line_start',a.get('start_line'));end=a.get('line_end',a.get('end_line'))
            assert 1<=start<=end<=len(lines)
            assert blob==a.get('git_blob',a.get('blob_sha'))
            if a.get('span_sha256'):assert digest(''.join(lines[start-1:end]).encode())==a['span_sha256']
            if a.get('source_sha256'):assert digest(b)==a['source_sha256']
            spans+=1
    return rows,dict(state='frozen_schema_and_source_identity_validated',selected_split=split,cases=len(rows),
                     category_counts=dict(collections.Counter(r['category'] for r in rows)),
                     source_spans_verified=spans,source_files_verified=len(source.cache),
                     all_frozen_hashes_verified=True,manifest_sha256=digest((root/'frozen/manifest.json').read_bytes()),
                     selected_file_sha256=digest(raw),endpoint_calls=0)

def substitute(x,case):
    if isinstance(x,str):
        # Value replacement only; no eval, shell interpolation, or format-language execution.
        for k,v in {'question':case['question'],'repo':case['repo'],'sha':case['sha'],'id':case['id']}.items():x=x.replace('${'+k+'}',v)
        return x
    if isinstance(x,list):return [substitute(v,case) for v in x]
    if isinstance(x,dict):return {k:substitute(v,case) for k,v in x.items()}
    return x

def check_tool_schema(arguments,schema):
    if not isinstance(arguments,dict):raise ValueError('Tool arguments must be object')
    missing=set(schema.get('required',[]))-set(arguments)
    if missing:raise ValueError('Tool arguments omit required fields: '+str(sorted(missing)))
    props=schema.get('properties',{})
    if schema.get('additionalProperties') is False and set(arguments)-set(props):raise ValueError('Tool arguments contain undeclared fields')
    # Only a conservative surface check; do not pretend this is full JSON Schema validation.
    types={'string':str,'object':dict,'array':list,'boolean':bool,'integer':int,'number':(int,float)}
    for key,value in arguments.items():
        typ=props.get(key,{}).get('type')
        if typ in types and (not isinstance(value,types[typ]) or typ in {'integer','number'} and isinstance(value,bool)):
            raise ValueError('Tool argument type mismatch: '+key)


def authorize_split(args,config,adapter):
    fingerprint=digest(canonical({'endpoint':config,'adapter':adapter}))
    if args.split!='development' and not args.candidate_freeze:
        raise ValueError('Acceptance/adversarial execution requires root candidate freeze receipt; schema validation remains permitted')
    receipt=load(args.candidate_freeze) if args.candidate_freeze else None
    if receipt:
        if receipt.get('state')!='candidate_frozen' or receipt.get('candidate_id')!=args.candidate_id:
            raise ValueError('Candidate freeze identity/state mismatch')
        if receipt.get('endpoint_and_adapter_sha256')!=fingerprint:raise ValueError('Candidate freeze endpoint/adapter fingerprint mismatch')
        if args.split not in receipt.get('execution_authorized_splits',[]):raise ValueError('Candidate freeze does not authorize selected split')
        if not receipt.get('frozen_at_utc') or not receipt.get('candidate_artifacts'):raise ValueError('Candidate freeze must pin timestamp and candidate artifact file hashes')
        verify_candidate_artifacts(receipt)
    return fingerprint,receipt

def verify_candidate_artifacts(receipt):
    for artifact in receipt['candidate_artifacts']:
        if not Path(artifact['path']).is_absolute():raise ValueError('Candidate artifact paths must be absolute')
        if digest(Path(artifact['path']).read_bytes())!=artifact['sha256']:
            raise ValueError('Frozen candidate artifact changed: '+artifact['path'])

def timing_summary(timings):
    def describe(values):
        if not values:return {'count':0,'median':None,'p95':None,'p99':None,'max':None}
        order=sorted(values)
        return dict(count=len(order),median=statistics.median(order),p95=order[math.ceil(.95*len(order))-1],p99=order[math.ceil(.99*len(order))-1],max=max(order))
    values=[t['elapsed_ms'] for t in timings]
    return dict(all_requests=describe(values),first_request_ms=values[0] if values else None,
                subsequent_requests=describe(values[1:]),percentile_method='nearest_rank',
                interpretation='First request kept separate; subsequent requests follow first request but are not guaranteed warm for every per-query cache.')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--split',choices=['development','acceptance','adversarial'],default='development')
    p.add_argument('--evaluation-root',type=Path,default=EVALUATION)
    p.add_argument('--validate-only',action='store_true')
    p.add_argument('--endpoint-config',type=Path,help='JSON with transport, command array or loopback url, tool, arguments_template')
    p.add_argument('--adapter',type=Path,help='Optional JSON pointer extraction and reviewed intent/status maps')
    p.add_argument('--candidate-id')
    p.add_argument('--candidate-freeze',type=Path)
    p.add_argument('--out',type=Path,help='New run directory; existing path is always refused')
    p.add_argument('--timeout',type=float,default=30)
    p.add_argument('--manual-judgments',type=Path,help='JSONL source-backed receipts bound to normalized-result digests')
    p.add_argument('--rejudge-run',type=Path,help='Read prior raw results and timings without candidate execution; write a new output directory')
    p.add_argument('--fingerprint-only',action='store_true',help='Print endpoint/adapter freeze fingerprint; no candidate calls')
    args=p.parse_args()
    rows,validation=verify_frozen(args.evaluation_root,args.split)
    if args.validate_only:print(json.dumps(validation,sort_keys=True,indent=2));return
    if args.timeout<=0:raise ValueError('Timeout must be positive')
    if not args.endpoint_config:raise ValueError('--endpoint-config required outside --validate-only')
    config=load(args.endpoint_config);adapter=load(args.adapter) if args.adapter else None
    fingerprint=digest(canonical({'endpoint':config,'adapter':adapter}))
    if args.fingerprint_only:print(json.dumps({'endpoint_and_adapter_sha256':fingerprint}));return
    if not args.out or not args.candidate_id:raise ValueError('--out and --candidate-id required for a run')
    if args.rejudge_run and args.split=='development':
        fingerprint=digest(canonical({'endpoint':config,'adapter':adapter}));freeze=load(args.candidate_freeze) if args.candidate_freeze else None
        if freeze:verify_candidate_artifacts(freeze)
    else:fingerprint,freeze=authorize_split(args,config,adapter)
    # Never create endpoint process or send requests until all local gates pass.
    args.out.mkdir(parents=True,exist_ok=False)
    (args.out/'raw').mkdir();(args.out/'normalized').mkdir()
    receipts={}
    if args.manual_judgments:
        for line in args.manual_judgments.read_text().splitlines():
            r=json.loads(line)
            if r['case_id'] in receipts:raise ValueError('Duplicate manual case receipt')
            receipts[r['case_id']]=r
    write(args.out/'validation.json',validation)
    start=utc();manifest=dict(state='running',candidate_id=args.candidate_id,split=args.split,start_utc=start,
                             endpoint_and_adapter_sha256=fingerprint,frozen_manifest_sha256=validation['manifest_sha256'],
                             freeze_receipt_sha256=digest(args.candidate_freeze.read_bytes()) if args.candidate_freeze else None,
                             evaluator_files_sha256={x.name:digest(x.read_bytes()) for x in HERE.glob('*.py')},
                             endpoint_calls=0,transport=config['transport'],semantic_policy='conservative_source_backed_manual_for_unresolved',files={})
    write(args.out/'manifest.json',manifest)
    client=None;judgments=[];timings=[];verifier=SourceVerifier()
    try:
        if args.rejudge_run:
            previous=load(args.rejudge_run/'manifest.json')
            if previous['split']!=args.split or previous['candidate_id']!=args.candidate_id or previous['frozen_manifest_sha256']!=validation['manifest_sha256']:
                raise ValueError('Prior run identity mismatch')
            for path,sha in previous['files'].items():
                if digest((args.rejudge_run/path).read_bytes())!=sha:raise ValueError('Prior run artifact hash mismatch: '+path)
            manifest['rejudged_run_manifest_sha256']=digest((args.rejudge_run/'manifest.json').read_bytes())
        else:
            setup_started=time.perf_counter()
            client=MCP(config,args.timeout,args.out/'endpoint.stderr.log')
            initialize=client.initialize();write(args.out/'initialize.json',initialize)
            listing=client.call('tools/list',{});pages=[listing];all_tools=list(listing.get('tools',[]));seen_cursors=set()
            while listing.get('nextCursor'):
                cursor=listing['nextCursor']
                if cursor in seen_cursors:raise ValueError('Repeated tools/list pagination cursor')
                seen_cursors.add(cursor);listing=client.call('tools/list',{'cursor':cursor});pages.append(listing);all_tools.extend(listing.get('tools',[]))
            write(args.out/'tools-list.json',pages)
            if [t.get('name') for t in all_tools]!=[config.get('tool','read_evidence')]:raise ValueError('Endpoint must expose only the configured read_evidence tool')
            tools=[t for t in all_tools if t.get('name')==config.get('tool','read_evidence')]
            if len(tools)!=1:raise ValueError('Configured tool not uniquely exposed by this endpoint')
            schema=tools[0].get('inputSchema',{})
            # Validate every request before the first case, avoiding partial runs from malformed templates.
            for row in rows:check_tool_schema(substitute(config.get('arguments_template',{'query':'${question}'}),row),schema)
            write(args.out/'setup-timing.json',dict(endpoint_setup_and_schema_ms=(time.perf_counter()-setup_started)*1000,includes='process start, initialize, tools/list and all local request surface checks; excludes dataset validation and first retrieval'))
        for row in rows:
            case_start=utc();error=None
            if freeze:verify_candidate_artifacts(freeze)
            if args.rejudge_run:
                raw=load(args.rejudge_run/'raw'/f"{row['id']}.json")
                timing=load(args.rejudge_run/'timings'/f"{row['id']}.json")
            else:
                before=time.perf_counter()
                try:
                    manifest['endpoint_calls']+=1
                    raw=client.call('tools/call',dict(name=config.get('tool','read_evidence'),arguments=substitute(config.get('arguments_template',{'query':'${question}'}),row)))
                except Exception as exc:
                    error=dict(type=type(exc).__name__,message=str(exc))
                    raw={'isError':True,'evaluator_transport_error':error,'raw_jsonrpc_error':getattr(exc,'raw_response',None)}
                timing=dict(case_id=row['id'],start_utc=case_start,elapsed_ms=(time.perf_counter()-before)*1000,transport_error=error)
            write(args.out/'raw'/f"{row['id']}.json",raw)
            normalized=normalize(raw,adapter)
            for passage in normalized['passages']:
                path=passage.get('path')
                if isinstance(path,str) and Path(path).is_absolute():
                    try:
                        passage['reported_path']=path;passage['path']=str(Path(path).relative_to(Path(row['repo'])))
                    except ValueError:
                        normalized['normalization_issues'].append('Absolute source path is outside pinned repository and will fail integrity')
            write(args.out/'normalized'/f"{row['id']}.json",normalized)
            judgment=evaluate(row,normalized,verifier,receipts.get(row['id']))
            judgment['raw_result_sha256']=digest(canonical(raw));judgment['normalized_result_sha256']=digest(canonical(normalized))
            judgments.append(judgment);timings.append(timing)
            (args.out/'timings').mkdir(exist_ok=True);write(args.out/'timings'/f"{row['id']}.json",timing)
            (args.out/'judgments').mkdir(exist_ok=True);write(args.out/'judgments'/f"{row['id']}.json",judgment)
            # Per-case persist before next endpoint call. A broken stdio stream invalidates later calls.
            if error:raise RuntimeError('Case transport failed; evidence preserved and run stopped: '+row['id'])
        summary=summarize(judgments)
        summary['timing_ms']=timing_summary(timings)
        summary['timing_ms']['measurement_context']=config.get('measurement_context','Not specified; no controlled performance qualification implied')
        setup=args.out/'setup-timing.json'
        prior_setup=args.rejudge_run/'setup-timing.json' if args.rejudge_run else None
        if setup.exists():summary['setup_timing']=load(setup)
        elif prior_setup and prior_setup.exists():summary['setup_timing']=load(prior_setup)
        else:summary['setup_timing']={'state':'not_measured_in_original_run','note':'Original raw timings retained; setup latency is not reconstructed as a measured duration'}
        write(args.out/'summary.json',summary)
        manifest['state']='complete_with_manual_review_needed' if summary['manual_review_needed'] else 'complete_judged'
    except BaseException as exc:
        manifest['state']='failed';manifest['error']=dict(type=type(exc).__name__,message=str(exc));raise
    finally:
        if client:
            write(args.out/'protocol-events.json',client.events);client.close()
        if freeze:
            try:verify_candidate_artifacts(freeze)
            except Exception as exc:
                manifest['state']='failed_candidate_drift';manifest['error']=dict(type=type(exc).__name__,message=str(exc))
        manifest['completed_cases']=len(judgments);manifest['finish_utc']=utc()
        manifest['files']={str(x.relative_to(args.out)):digest(x.read_bytes()) for x in args.out.rglob('*') if x.is_file() and x.name!='manifest.json'}
        write(args.out/'manifest.json',manifest)
    print(json.dumps({'out':str(args.out.resolve()),'state':manifest['state'],'cases':len(judgments),'endpoint_calls':manifest['endpoint_calls']},indent=2))
if __name__=='__main__':main()
