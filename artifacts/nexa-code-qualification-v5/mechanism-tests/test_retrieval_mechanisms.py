#!/usr/bin/env python3
"""Seven public-interface probes in four independent synthetic mechanism families.

These are mechanism regression tests, not an expanded qualification corpus.
Expected behavior is defined by the invented source below, independently of
candidate implementation and frozen qualification questions/answers.
"""
from pathlib import Path
import argparse,ast,copy,datetime,hashlib,json,os,runpy,subprocess,sys,unittest

ROOT=Path(__file__).resolve().parent
FIXTURES=ROOT/'fixtures'
QUESTIONS={
    'body_fairness':'Locate the routine that sets a courier packet\'s moth_lock to True when its expired_token is True.',
    'precision':'Where does CellarLedger.close_cask mark a cask closed and append its closed event? Show that operation only.',
    'owner_positive':'Show the origin_label field on ApiaryLedger, including its default.',
    'owner_missing':'Where is ApiaryLedger.harvest_code declared?',
    'two_facets':'Find both museum-crate operations: marking dispatch_ready after survey_ok is True, and clearing customs_hold after customs_fee_paid is True.',
}
TARGET='''"""Routing decisions for lantern-guild courier packets."""\n\ndef decide_lane(packet):\n    if packet["expired_token"] is True:\n        packet["moth_lock"] = True\n'''

def sha(data):return hashlib.sha256(data).hexdigest()
def write_json(path,data):path.write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')

def fairness_sources(count,target_first):
    # The repeated title vocabulary is deliberate pressure on pool selection.
    # Every decoy only returns a display label; none writes the requested state.
    decoys=['"""Display labels for lantern-guild packet reports."""','']
    for i in range(count):
        decoys.extend([f'def set_moth_lock_for_expired_token_{i:03}(packet):',f'    return "display-label-{i:03}"',''])
    target_name='a_lane.py' if target_first else 'z_lane.py'
    decoy_name='z_labels.py' if target_first else 'a_labels.py'
    return {target_name:TARGET,decoy_name:'\n'.join(decoys)},target_name


def sources_for(family):
    if family=='precision':return {'cellar.py':(FIXTURES/'operation_precision.py').read_text()}
    if family=='owner':return {'apiary.py':(FIXTURES/'owner_fields.py').read_text()}
    if family=='facets':return {name:(FIXTURES/name).read_text() for name in ['survey.py','customs.py']}
    raise ValueError(family)


def node_span(text,qualified_name):
    parts=qualified_name.split('.');nodes=ast.parse(text).body;found=None
    for part in parts:
        found=next(n for n in nodes if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==part)
        nodes=found.body
    return min([found.lineno]+[d.lineno for d in getattr(found,'decorator_list',[])]),found.end_lineno


def semantic_body_span(text,qualified_name):
    parts=qualified_name.split('.');nodes=ast.parse(text).body;found=None
    for part in parts:
        found=next(n for n in nodes if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==part)
        nodes=found.body
    return found.body[0].lineno,found.end_lineno


def verify_authoring_manifest():
    path=ROOT/'authorship-freeze.json'
    if not path.exists():return
    manifest=json.loads(path.read_text())
    for name,expected in manifest['authored_files_sha256'].items():
        if sha((ROOT/name).read_bytes())!=expected:raise ValueError('Frozen mechanism test changed: '+name)
    dep=manifest['public_mcp_transport']
    if sha((ROOT/dep['path_relative_to_tests']).resolve().read_bytes())!=dep['sha256']:raise ValueError('Pinned public MCP transport changed')

def independent_fixture_checks():
    ns={};exec(compile(TARGET,'invented_lane.py','exec'),ns)
    for flag in [False,True]:
        packet={'expired_token':flag,'moth_lock':False};ns['decide_lane'](packet);assert packet['moth_lock'] is flag
    for count,first in [(0,False),(224,False),(224,True)]:
        sources,target=fairness_sources(count,first)
        for name,text in sources.items():
            ast.parse(text)
            if name!=target:
                scope={};exec(compile(text,name,'exec'),scope)
                for i in range(count):
                    packet={'expired_token':True,'moth_lock':False};scope[f'set_moth_lock_for_expired_token_{i:03}'](packet)
                    assert packet['moth_lock'] is False
    precision=runpy.run_path(str(FIXTURES/'operation_precision.py'));ledger=precision['CellarLedger']();ledger.close_cask('C7')
    assert ledger.closed_casks=={'C7'} and ledger.events==[('closed','C7')]
    owner=runpy.run_path(str(FIXTURES/'owner_fields.py'))
    assert owner['ApiaryLedger'].origin_label=='garden' and not hasattr(owner['ApiaryLedger'],'harvest_code')
    assert owner['HarvestNotebook'].harvest_code=='H17'
    survey=runpy.run_path(str(FIXTURES/'survey.py'));customs=runpy.run_path(str(FIXTURES/'customs.py'))
    for flag in [False,True]:
        crate={'survey_ok':flag,'dispatch_ready':False,'customs_fee_paid':flag,'customs_hold':True}
        survey['stamp_survey'](crate);customs['release_customs_hold'](crate)
        assert crate['dispatch_ready'] is flag and crate['customs_hold'] is (not flag)
    return {'independent_fixture_semantics':'pass','mechanism_families':4,'planned_endpoint_probes':7,'endpoint_calls':0}

class LocalHarness:
    def __init__(self,candidate_source,run_dir,timeout):
        # Reuse the independent public MCP transport; no candidate modules are
        # imported into this author/test process.
        transport_dir=ROOT.parents[1]/'nexa-code-qualification-v4/evaluator'
        sys.path.insert(0,str(transport_dir));from transports import MCP
        self.MCP=MCP;self.candidate_source=candidate_source.resolve();self.run_dir=run_dir.resolve();self.timeout=timeout
        self.run_dir.mkdir(parents=True,exist_ok=False);self.calls=0;self.records=[]
        self.candidate_before={str(p.relative_to(self.candidate_source)):sha(p.read_bytes()) for p in sorted((self.candidate_source/'nexa_code').rglob('*.py'))}
        if not self.candidate_before:raise ValueError('Explicit candidate source has no nexa_code Python files')
        write_json(self.run_dir/'candidate-before.json',self.candidate_before)
        self.case_counter=0
    def case(self,label,sources,questions,expectations):
        self.case_counter+=1;root=self.run_dir/f'{self.case_counter:02}-{label}';root.mkdir();repo=root/'repo';repo.mkdir()
        for name,text in sources.items():(repo/name).write_text(text)
        hooks=root/'empty-git-template';hooks.mkdir()
        env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')};env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_TEMPLATE_DIR=str(hooks),GIT_AUTHOR_DATE='2001-01-01T00:00:00+0000',GIT_COMMITTER_DATE='2001-01-01T00:00:00+0000')
        def git(*args):return subprocess.check_output(['git','-C',str(repo),*args],text=True,env=env,stderr=subprocess.PIPE).strip()
        git('init','--quiet');git('add','--','.')
        git('-c','user.name=Mechanism Fixture Author','-c','user.email=fixture@example.invalid','commit','--quiet','--no-gpg-sign','-m','Independent synthetic mechanism source')
        commit=git('rev-parse','HEAD');blobs={p:git('rev-parse',commit+':'+p) for p in sources}
        manifest={'family':label,'repo':str(repo),'sha':commit,'files':{p:{'git_blob':blobs[p],'sha256':sha(t.encode())} for p,t in sources.items()},'questions':questions,'expectations':expectations}
        # Expectations live outside the indexed repo, never inside runtime code.
        write_json(root/'expected-before-calls.json',manifest)
        configpath=root/'config.toml';configpath.write_text("default_repo = 'synthetic'\ncode_index_path = "+json.dumps(str(root/'index.sqlite'))+"\n[repositories.synthetic]\npath = "+json.dumps(str(repo))+"\n")
        code='import sys,os;sys.path.insert(0,'+repr(str(self.candidate_source))+');os.chdir('+repr(str(self.candidate_source))+');from nexa_code.cli import main;main()'
        command=[sys.executable,'-c',code,'--config',str(configpath),'serve']
        write_json(root/'endpoint-config.json',{'transport':'mcp-stdio','command':command})
        client=self.MCP({'transport':'mcp-stdio','command':command},self.timeout,root/'endpoint.stderr.log');out=[]
        try:
            write_json(root/'initialize.json',client.initialize());tools=client.call('tools/list',{});write_json(root/'tools-list.json',tools)
            if [t['name'] for t in tools.get('tools',[])]!=['read_evidence']:raise AssertionError('Endpoint must expose sole read_evidence tool')
            for i,question in enumerate(questions):
                self.calls+=1
                raw=client.call('tools/call',{'name':'read_evidence','arguments':{'question':question,'repo':'synthetic','sha':commit}})
                write_json(root/f'result-{i}.json',raw);self.records.append({'family':label,'query_index':i,'raw_sha256':sha(json.dumps(raw,sort_keys=True).encode())})
                if raw.get('isError'):raise AssertionError('Tool error: '+json.dumps(raw))
                data=raw.get('structuredContent')
                if not isinstance(data,dict):raise AssertionError('Structured result required')
                if data.get('sha')!=commit or data.get('repo')!='synthetic':raise AssertionError('Response identity differs from synthetic committed source')
                for p in data.get('excerpts',[]):
                    if p['path'] not in sources or p['blob']!=blobs[p['path']]:raise AssertionError('Unexpected source identity')
                    lines=sources[p['path']].splitlines(keepends=True);lo=p['start_line'];hi=p['end_line'];assert 1<=lo<=hi<=len(lines)
                    exact=''.join(lines[lo-1:hi]);assert p['text'].rstrip('\n')==exact.rstrip('\n'),'Source text/line mismatch'
                out.append(data)
        finally:client.close()
        return out,manifest
    def finish(self):
        after={str(p.relative_to(self.candidate_source)):sha(p.read_bytes()) for p in sorted((self.candidate_source/'nexa_code').rglob('*.py'))}
        assert after==self.candidate_before,'Candidate source drifted during mechanism tests'
        write_json(self.run_dir/'run-receipt.json',{'state':'mechanism_test_execution_finished','candidate_code_unchanged':True,'endpoint_calls':self.calls,'records':self.records,'qualification_claim':False})

HARNESS=None

class RetrievalMechanismTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        if HARNESS:HARNESS.finish()
    def require_source(self,response):
        self.assertEqual(response.get('status'),'source_evidence')
        self.assertTrue(response.get('excerpts'),'Source result must include actual passages')
    def covered(self,passages,path,lo,hi):
        # Union coverage allows independently relevant smaller chunks; a lexical
        # hit or metadata-only reference cannot replace actual source clauses.
        lines=set()
        for p in passages:
            if p['path']==path:lines.update(range(p['start_line'],p['end_line']+1))
        return set(range(lo,hi+1))<=lines
    def test_independent_fixture_semantics(self):
        self.assertEqual(independent_fixture_checks()['independent_fixture_semantics'],'pass')
    def test_rare_body_match_survives_title_pressure_and_source_order(self):
        for count,first in [(0,False),(224,False),(224,True)]:
            with self.subTest(title_decoys=count,target_first=first):
                sources,target=fairness_sources(count,first);lo,hi=semantic_body_span(sources[target],'decide_lane')
                results,_=HARNESS.case(f'body-{count}-'+('first' if first else 'last'),sources,[QUESTIONS['body_fairness']],{'required_source':{'path':target,'symbol':'decide_lane','lines':[lo,hi]},'reason':'Only decide_lane writes moth_lock when expired_token is True; title-only functions never mutate the packet.'})
                self.require_source(results[0]);self.assertTrue(self.covered(results[0]['excerpts'],target,lo,hi),'Rare body match was lost under title pressure or source ordering')
    def test_no_gratuitous_same_domain_extra_passages(self):
        sources=sources_for('precision');lo,hi=node_span(sources['cellar.py'],'CellarLedger.close_cask');class_line=node_span(sources['cellar.py'],'CellarLedger')[0]
        results,_=HARNESS.case('precision',sources,[QUESTIONS['precision']],{'required_symbol':'CellarLedger.close_cask','required_lines':[lo,hi],'allowed_support':['Class owner header only'],'forbidden':'Other cask methods, constructor setup and whole-class dump are not requested.'})
        data=results[0];self.require_source(data);self.assertTrue(self.covered(data['excerpts'],'cellar.py',*semantic_body_span(sources['cellar.py'],'CellarLedger.close_cask')))
        allowed=set(range(lo,hi+1))|{class_line}
        for p in data['excerpts']:
            self.assertEqual(p['path'],'cellar.py');self.assertTrue(set(range(p['start_line'],p['end_line']+1))<=allowed,'Gratuitous same-domain source was returned')
    def test_exact_owner_and_field_conjunction(self):
        sources=sources_for('owner');lo,hi=node_span(sources['apiary.py'],'ApiaryLedger');field_line=next(i for i,line in enumerate(sources['apiary.py'].splitlines(),1) if line.strip()=='origin_label: str = "garden"')
        results,_=HARNESS.case('owner-field',sources,[QUESTIONS['owner_positive'],QUESTIONS['owner_missing']],{'positive':{'owner':'ApiaryLedger','field':'origin_label','default':'garden'},'negative':'ApiaryLedger has no harvest_code, although different owners do.'})
        positive,negative=results;self.require_source(positive);self.assertTrue(self.covered(positive['excerpts'],'apiary.py',field_line,field_line))
        for p in positive['excerpts']:
            self.assertEqual(p['path'],'apiary.py');self.assertGreaterEqual(p['start_line'],lo);self.assertLessEqual(p['end_line'],hi,'Different owner leaked into exact field lookup')
        self.assertEqual(negative.get('status'),'insufficient_evidence','Owner and field must be conjunctive, not independent token alternatives');self.assertEqual(negative.get('excerpts'),[])
    def test_two_distinct_source_facets_are_both_returned(self):
        sources=sources_for('facets');a=semantic_body_span(sources['survey.py'],'stamp_survey');b=semantic_body_span(sources['customs.py'],'release_customs_hold')
        results,_=HARNESS.case('two-facets',sources,[QUESTIONS['two_facets']],{'all_required':[{'path':'survey.py','symbol':'stamp_survey','lines':a},{'path':'customs.py','symbol':'release_customs_hold','lines':b}],'reason':'Dispatch readiness and customs hold are independent state transitions; a reader/summary or one facet alone is incomplete.'})
        data=results[0];self.require_source(data)
        self.assertTrue(self.covered(data['excerpts'],'survey.py',*a),'Missing survey->dispatch_ready facet')
        self.assertTrue(self.covered(data['excerpts'],'customs.py',*b),'Missing paid-fee->customs_hold facet')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--fixtures-only',action='store_true');parser.add_argument('--candidate-source',type=Path);parser.add_argument('--run-dir',type=Path);parser.add_argument('--timeout',type=float,default=30)
    args,rest=parser.parse_known_args()
    verify_authoring_manifest()
    if args.fixtures_only:
        print(json.dumps(independent_fixture_checks(),sort_keys=True,indent=2));return
    if args.candidate_source is None:parser.error('Use --fixtures-only or explicitly supply --candidate-source; no candidate runs implicitly')
    run_dir=args.run_dir or ROOT/'runs'/datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    global HARNESS
    HARNESS=LocalHarness(args.candidate_source,run_dir,args.timeout)
    unittest.main(argv=[sys.argv[0],*rest])
if __name__=='__main__':main()
