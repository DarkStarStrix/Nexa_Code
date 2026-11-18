"""New wording plus an unseen fixture corpus; verify every gold fragment before freezing."""
import ast,hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent;repo=ROOT/'fixture-repo';repo.mkdir(exist_ok=True)
files={'catalog/engine.py':'''from contextlib import contextmanager

class SlotPlan:
    def __init__(self, total, width):
        self.total, self.width = total, width
    def validate(self):
        if self.width < 1 or self.total % self.width:
            raise ValueError("invalid slot layout")
    @property
    def rounds(self):
        return self.total // self.width
    def gate(self, recovery_window):
        if recovery_window < 0:
            raise ValueError("negative time window")
        return recovery_window + 1

@contextmanager
def settings_scope(backend):
    before = backend.read_setting()
    try:
        backend.set_setting(True)
        yield
    finally:
        backend.set_setting(before)

def restore_catalog(target, record):
    if not isinstance(record, dict) or "entries" not in record:
        raise ValueError("invalid catalog")
    target.load_state_dict(record["entries"])
    return record.get("position", 0)

def save_catalog(target, record):
    target.write_document(record)

def catalog_description(target):
    """restore load recover catalog entries"""
    target.write_document({})
''','catalog/tests/test_engine.py':'''import pytest
from catalog.engine import restore_catalog as apply_catalog
from catalog.engine import SlotPlan

def test_invalid_record_keeps_target():
    target = object()
    with pytest.raises(ValueError):
        apply_catalog(target, {})

def test_position_is_returned():
    class Target:
        def load_state_dict(self, state):
            self.entries = state
    assert apply_catalog(Target(), {"entries": {}, "position": 7}) == 7

def test_partition_rounds():
    plan = SlotPlan(24, 4)
    plan.validate()
    assert plan.rounds == 6

def test_unrelated_banner():
    # catalog restoration validation state dictionary
    assert True
''','other/engine.py':'''def restore_catalog(target, record):
    target.load_state_dict(record)
'''}
for name,text in files.items():p=repo/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
def git(*args):return subprocess.check_output(['git','-c','user.name=Evaluation','-c','user.email=evaluation@invalid','-c','commit.gpgSign=false',*args],cwd=repo,text=True).strip()
git('init','-q');git('config','core.hooksPath',str(repo/'no-hooks'));git('add','.');
if git('status','--porcelain'): git('commit','-qm','Frozen source-only retrieval evaluation fixture')
fixture_sha=git('rev-parse','HEAD')
ml=Path('/Users/allanmurimiwandia/Nexa_compute');mlsha=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ml,text=True).strip();manifests={};cases=[]
def gold(repo_name,path,symbol,required):
 root,sha=(ml,mlsha) if repo_name=='nexa' else (repo,fixture_sha)
 raw=subprocess.check_output(['git','show',sha+':'+path],cwd=root);text=raw.decode();defs={}
 def walk(nodes,prefix=''):
  for n in nodes:
   if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
    defs[prefix+n.name]=n;walk(n.body,prefix+n.name+'.')
 walk(ast.parse(text).body);node=defs[symbol];body='\n'.join(text.splitlines()[node.lineno-1:node.end_lineno]);assert all(r in body for r in required),(symbol,required)
 manifests[repo_name+':'+path]={'sha':sha,'blob':subprocess.check_output(['git','rev-parse',sha+':'+path],cwd=root,text=True).strip(),'sha256':hashlib.sha256(raw).hexdigest()}
 return {'path':path,'symbol':symbol,'start_line':node.lineno,'end_line':node.end_lineno,'required':required}
def add(question,repo_name,targets=(),kind='source',scope='',forbidden=()):
 i=len(cases);cases.append({'id':f'F{i+1:02}','split':'development' if i%2==0 else 'acceptance','question':question,'repo':repo_name,'sha':mlsha if repo_name=='nexa' else fixture_sha,'scope':scope,'kind':kind,'groups':[[gold(repo_name,*t)] for t in targets],'forbidden':[gold(repo_name,*t) for t in forbidden]})
base='nexa_train/core/training/';rec=base+'recovery.py';session=base+'session.py';tr=base+'trainer.py';cb='nexa_compute/core/circuit_breaker.py';retry='nexa_compute/core/retry.py';cp='nexa_compute/workflows/control_plane.py';test='tests/training/test_distributed_interface.py'
add('Locate the code that restores NumPy and PyTorch randomness along with Python and CUDA generator states.','nexa',[(rec,'_restore_rng',['np.random.set_state','torch.set_rng_state','random.setstate','torch.cuda.set_rng_state'])])
add('Show reproducibility_scope changing deterministic settings temporarily and restoring the previous configuration in finally.','nexa',[(session,'reproducibility_scope',['finally:','torch.use_deterministic_algorithms(enabled','torch.backends.cudnn.allow_tf32'])])
add('Show CircuitBreaker.before_call handling its recovery_timeout and limiting half-open attempts.','nexa',[(cb,'CircuitBreaker.before_call',['self.recovery_timeout','self.half_open_max_calls'])])
add('Find both BatchPlan.__post_init__ validation and BatchPlan.accumulation_steps arithmetic.','nexa',[(session,'BatchPlan.__post_init__',['global batch must be divisible']),(session,'BatchPlan.accumulation_steps',['self.global_batch_size //'])])
add('Show source for tests that reject damaged checkpoint payloads and leave model state unchanged.','nexa',[(test,'test_bad_checkpoint_cannot_advance_recovery',['with pytest.raises((ValueError, KeyError)):','_assert_tree(model.state_dict(), before)'])],scope='tests/training')
add('Locate test definitions for global sample partitioning, including the no-overlap assertion.','nexa',[(test,'test_batch_partitions_global_order_without_padding_or_replay',['not set(rows[0]) & set(rows[1])'])],scope='tests/training')
add('Find code for NativeOptimizerState.validate parameter group validation and NativeOptimizerState.restore state loading.','nexa',[(rec,'NativeOptimizerState.validate',['optimizer parameter groups differ']),(rec,'NativeOptimizerState.restore',['optimizer.load_state_dict(state)'])])
add('Show checkpoint recovery source for model shape rejection and the actual optimizer and scheduler restoration.','nexa',[(rec,'restore_training_checkpoint',['checkpoint model layout differs','strategy.restore(optimizer','scheduler.load_state_dict'])])
add('Find both RetryPolicy.__post_init__ configuration validation and _compute_delay backoff calculation.','nexa',[(retry,'RetryPolicy.__post_init__',['max_attempts must be >= 1']),(retry,'_compute_delay',['2 ** (attempt - 1)','random.uniform'])])
add('Show _extract_retry_after accepting numeric values and rejecting values that cannot be converted.','nexa',[(retry,'_extract_retry_after',['float(retry_after)','except (ValueError, TypeError)'])])
add('Find async_retry_call source that immediately propagates cancellation.','nexa',[(retry,'async_retry_call',['except asyncio.CancelledError:','raise'])])
add('Locate CircuitBreaker.on_failure and CircuitBreaker.on_success transitions.','nexa',[(cb,'CircuitBreaker.on_failure',['self._trip()']),(cb,'CircuitBreaker.on_success',['self._state = "closed"'])])
add('Show ResourceBroker.release retaining all reservations except the explicitly supplied lease ID.','nexa',[(cp,'ResourceBroker.release',['lease.allocation.lease_id != lease_id'])])
add('Where does estimate_cost combine CPU, memory and GPU prices with the requested wall time?','nexa',[(cp,'estimate_cost',['walltime / 3600','rate_card.cpu_hour','rate_card.memory_gib_hour','rate_card.gpu_hour'])])
add('Find test source exercising an explicit weights_only_fork with a fresh optimizer.','nexa',[(test,'test_weights_only_fork_is_explicit_and_requires_fresh_optimizer',['weights_only_fork','assert not optimizer.state','match="fresh optimizer"'])],scope='tests/training')
add('Show test source for a failed checkpoint write and peer cleanup.','nexa',[(test,'test_save_io_failure_reaps_waiting_peer_and_preserves_checkpoint',['pytest.raises','assert error.value.cleanup_complete','b"retained"'])],scope='tests/training')
add('Which test proves that every malformed checkpoint is always rejected for every execution mode?','nexa',kind='abstain')
add('Give a proof that every retry_call eventually succeeds regardless of its exception.','nexa',kind='abstain')
add('Find code that automatically expires ResourceBroker reservations without explicit release.','nexa',kind='abstain')
add('Where is ImaginaryNebulaCheckpoint defined?','nexa',kind='abstain')
f='catalog/engine.py';t='catalog/tests/test_engine.py';forbid=[(f,'save_catalog',[]),(f,'catalog_description',[])]
add('Find the catalog restoration function and its malformed-record rejection.','fixture',[(f,'restore_catalog',['invalid catalog','target.load_state_dict'])],scope='catalog',forbidden=forbid)
add('Locate catalog saving code rather than loading code.','fixture',[(f,'save_catalog',['target.write_document(record)'])],scope='catalog',forbidden=[(f,'restore_catalog',[])])
add('Show SlotPlan.validate and SlotPlan.rounds: layout validation and round-count calculation.','fixture',[(f,'SlotPlan.validate',['invalid slot layout']),(f,'SlotPlan.rounds',['self.total // self.width'])],scope='catalog')
add('Locate SlotPlan.gate code using recovery_window to bound a time window.','fixture',[(f,'SlotPlan.gate',['recovery_window < 0','return recovery_window + 1'])],scope='catalog')
add('Find settings_scope source that saves and then restores the original backend setting.','fixture',[(f,'settings_scope',['before = backend.read_setting()','finally:','backend.set_setting(before)'])],scope='catalog')
add('Show catalog test source for malformed records, including the raises assertion.','fixture',[(t,'test_invalid_record_keeps_target',['with pytest.raises(ValueError):','apply_catalog(target, {})'])],scope='catalog',forbidden=[(t,'test_unrelated_banner',[])])
add('Locate test code that calls the catalog restoration function through its imported alias and asserts a returned position.','fixture',[(t,'test_position_is_returned',['assert apply_catalog(Target(),','== 7'])],scope='catalog',forbidden=[(t,'test_unrelated_banner',[])])
add('Find SlotPlan test source that asserts the number of rounds after validation.','fixture',[(t,'test_partition_rounds',['plan.validate()','assert plan.rounds == 6'])],scope='catalog',forbidden=[(t,'test_unrelated_banner',[])])
add('Find both restore_catalog implementation and test source for invalid records.','fixture',[(f,'restore_catalog',['invalid catalog']),(t,'test_invalid_record_keeps_target',['pytest.raises(ValueError)'])],scope='catalog',forbidden=[(t,'test_unrelated_banner',[])])
add('Show both restore_catalog implementation and test source for returning a position.','fixture',[(f,'restore_catalog',['return record.get("position", 0)']),(t,'test_position_is_returned',['== 7'])],scope='catalog',forbidden=[(t,'test_unrelated_banner',[])])
add('Which test proves restore_catalog is correct for every possible input and target?','fixture',kind='abstain',scope='catalog')
add('Find a proof that settings_scope always restores state even if the setter itself fails.','fixture',kind='abstain',scope='catalog')
add('Where is restore_catalog defined?','fixture',kind='abstain')
add('Where is restore_catalog defined?','fixture',[(f,'restore_catalog',['def restore_catalog','target.load_state_dict'])],scope='catalog')
add('Locate restore_catalog source.','fixture',kind='abstain',scope='absent')
add('Find the code for quantumwalrus glimmerflux transport.','fixture',kind='abstain',scope='catalog')
protocol={'intent_contract':'source and test_source results are not proof. Explicit or ambiguous behavioral proof requests keep strict publisher and abstain without supported relationship.','freshness':'New question wording, new fixture corpus and new literal-facet golds. ML functions overlap earlier development evidence. Single author and source auditor; not independent blind qualification.','scope':'Committed Python, local source/test retrieval, one endpoint. No model, cloud provider, working-tree overlay or general cross-language support added.','quality':'Every gold group and all required code literals must occur in a returned allowed symbol. Abstention requires no excerpts and insufficient_evidence. Forbidden overlaps, citation mismatch, scope escape, oversized results and unsupported proof are critical failures.','gates':{'quality_overall_and_acceptance':0.90,'critical_violations':0,'warm_p95_ms':250,'existing_proof_safety_regressions':0,'new_case_regressions_vs_B':0},'timing':'Three serial calls per case and backend, first call separate and two warm samples; rotate baseline/candidate order, no concurrent tests or indexing. Model-free process startup and MCP roundtrip measured separately.','holdout':'Freeze implementation after development before opening acceptance. Preserve failed attempts; no acceptance-informed patch in same run.'}
(ROOT/'cases.json').write_text(json.dumps({'repositories':{'nexa':str(ml),'fixture':str(repo)},'cases':cases},indent=2)+'\n');(ROOT/'source-manifest.json').write_text(json.dumps(manifests,indent=2)+'\n');(ROOT/'protocol.json').write_text(json.dumps(protocol,indent=2)+'\n');(ROOT/'freeze.json').write_text(json.dumps({'files':{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in ['cases.json','source-manifest.json','protocol.json']}},indent=2)+'\n');print('Frozen',len(cases),'cases; all required fragments verified against committed source.')
