import ast,hashlib,json,subprocess
from pathlib import Path
out=Path('/Users/allanmurimiwandia/Documents/ChatGPT/Nexa_Local/artifacts/nexa-code-redesign-v2');repo=Path('/Users/allanmurimiwandia/Nexa_compute');sha=subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip()
files={};symbols={}
def gold(path,name,need):
 if path not in files:
  raw=subprocess.check_output(['git','show',sha+':'+path],cwd=repo);text=raw.decode();defs={}
  def walk(nodes,prefix=''):
   for n in nodes:
    if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
     defs[prefix+n.name]=n;walk(n.body,prefix+n.name+'.')
  walk(ast.parse(text).body);files[path]={'blob':subprocess.check_output(['git','rev-parse',sha+':'+path],cwd=repo,text=True).strip(),'sha256':hashlib.sha256(raw).hexdigest()};symbols[path]=(text.splitlines(),defs)
 lines,defs=symbols[path];n=defs[name];text='\n'.join(lines[n.lineno-1:n.end_lineno]);assert all(s in text for s in need),(name,need)
 return dict(path=path,symbol=name,start_line=n.lineno,end_line=n.end_lineno,required=need)
base='nexa_train/core/training/';session=base+'session.py';rec=base+'recovery.py';tr=base+'trainer.py';check=base+'checkpoint.py';cp='nexa_compute/workflows/control_plane.py';retry='nexa_compute/core/retry.py';cb='nexa_compute/core/circuit_breaker.py'
items=[
('Show checkpoint recovery compatibility checks and the actual model, optimizer, scheduler and RNG restoration sequence.',rec,'restore_training_checkpoint',['checkpoint model layout differs','strategy.restore(optimizer','scheduler.load_state_dict','_restore_rng(context']),
('In checkpoint recovery, how is a weights_only_fork restricted and how is its starting progress chosen?',rec,'restore_training_checkpoint',['weights-only fork requires a fresh optimizer','parent_step=state["step"]']),
('Locate checkpoint restoration checks for per-rank buffers, contributor names, and scaler presence.',rec,'restore_training_checkpoint',['checkpoint contributors differ','checkpoint scaler state differs','checkpoint per-rank buffer layout differs']),
('Show NativeOptimizerState.validate checks for unknown parameter IDs and incorrectly shaped moment tensors.',rec,'NativeOptimizerState.validate',['optimizer state references unknown parameters','optimizer tensor layout or precision differs']),
('How does read_checkpoint_state detect a modified checkpoint file before loading its contents?',rec,'read_checkpoint_state',['digest_file(path)','torch.load']),
('Show the implementation restoring Python, NumPy, PyTorch and CUDA random states.',rec,'_restore_rng',['random.setstate','np.random.set_state','torch.cuda.set_rng_state']),
('Where does TorchTrainer.resume_from_checkpoint preserve the optimizer-reset policy while restoring progress?',tr,'TorchTrainer.resume_from_checkpoint',['reset_optimizer_on_resume','self.state.global_step =','self._stashed_optimizer_state']),
('Show the trainer optimizer update logic for non-finite gradients, clipping, and successful-step accounting.',tr,'TorchTrainer._apply_optimizer_update',['if not finite:','clip_grad_norm_','self.state.global_step += 1']),
('Find checkpoint save staging, fsync, and replacement of the destination file.',check,'save_checkpoint',['os.fsync','staged.replace(path)']),
('Find checkpoint loading behavior when its path does not exist.',check,'load_checkpoint',['FileNotFoundError','torch.load']),
('How does BatchPlan reject an invalid global batch and calculate accumulation_steps?',session,'BatchPlan.__post_init__',['global batch must be divisible']),
('Show BatchPlan.indices validation and the rank-specific sample positions it yields.',session,'BatchPlan.indices',['invalid update interval or rank','yield from range']),
('Where does DistributedTrainingSpec reject CPU float16 and bound the collective timeout?',session,'DistributedTrainingSpec.__post_init__',['CPU float16 execution is not qualified','collective timeout must be bounded']),
('Show reproducibility_scope enabling strict determinism and restoring the original settings afterward.',session,'reproducibility_scope',['torch.use_deterministic_algorithms(True','finally:','torch.use_deterministic_algorithms(enabled']),
('How does resolve_training_spec reject an unsupported optimizer and conflicting precision configuration?',session,'resolve_training_spec',['supported optimizer: adam, adamw or sgd','legacy mixed_precision conflicts']),
('Show how checkpoint recovery_identity excludes the collective timeout from the policy identity.',session,'DistributedTrainingSpec.recovery_identity',['if key != "collective_timeout_seconds"']),
('Find ResourceBroker.allocate accounting for existing CPU, GPU and memory leases before allocation.',cp,'ResourceBroker.allocate',['used_gpu =','used_cpu =','used_memory =','return None']),
('Find ResourceBroker.release removing only the requested lease while holding the resource lock.',cp,'ResourceBroker.release',['with self._locked(inventory)','lease.allocation.lease_id != lease_id']),
('Show evaluate_policy refusing remote execution, GPU use and network access when policy forbids them.',cp,'evaluate_policy',['does not allow remote execution','does not allow GPU execution','does not allow network access']),
('How does estimate_cost require a wall-time and combine CPU, memory and GPU rates?',cp,'estimate_cost',['walltime_seconds for a budgeted run','rate_card.cpu_hour','rate_card.gpu_hour']),
('Locate retry _compute_delay exponential backoff, maximum delay and Retry-After handling.',retry,'_compute_delay',['2 ** (attempt - 1)','min(','max(delay, retry_after)']),
('Show retry _should_retry exclusions and the optional retryability callback.',retry,'_should_retry',['policy.give_up_exceptions','policy.non_retry_exceptions','is_retryable(exc)']),
('Find async_retry_call explicitly propagating cancellation rather than retrying it.',retry,'async_retry_call',['except asyncio.CancelledError:','raise']),
('How does CircuitBreaker.before_call limit half-open trials after recovery_timeout?',cb,'CircuitBreaker.before_call',['self.recovery_timeout','self.half_open_max_calls','self._half_open_attempts += 1']),
('Show CircuitBreaker.on_success resetting both failure and half-open attempt counters.',cb,'CircuitBreaker.on_success',['self._failure_count = 0','self._half_open_attempts = 0','self._state = "closed"']),
('Where is CommittedCheckpoint defined and how are digest, byte size and progress validated?',rec,'CommittedCheckpoint',['re.fullmatch','self.bytes < 1','self.step < 0']),
('Find the checkpoint helper that commits without overwriting an existing destination and syncs its parent directory.',rec,'_commit',['os.link(temporary, path)','os.open(path.parent','os.fsync(descriptor)']),
('Locate ResourceBroker.active removing expired leases under the same lock before returning them.',cp,'ResourceBroker.active',['with self._locked(inventory)','self._save(path, leases)']),
]
cases=[]
for i,(q,p,n,need) in enumerate(items):
 case=dict(id=f'R{i+1:02}',split='development' if i%2==0 else 'acceptance',question=q,scope='',kind='source',groups=[[gold(p,n,need)]],forbidden=[])
 if i in (0,1,2,5,6):case['forbidden']=[gold(check,'save_checkpoint',[]),gold(rec,'save_training_checkpoint',[])]
 cases.append(case)
# A second symbol is required for this deliberately multi-facet question.
cases[10]['groups'].append([gold(session,'BatchPlan.accumulation_steps',['self.microbatch_size * self.world_size'])])
for i,q in enumerate([
 'Which tests exercise checkpoint restoration failures? Show their assertions.',
 'Locate the test source covering BatchPlan invalid rank indices.',
 'Which test proves all checkpoint restoration paths are safe against every possible corrupt payload?',
 'Show proof that every network call is always retried successfully.',
 'How does quasarwalrus teleportation restore dragoncloud checkpoints?',
 'Find the glimmerflux optimizer treaty validation code.',
 'Where is FabricatedQuantumLeaseOwner defined?',
 'Where is CommittedCheckpoint defined?',
]):
 kind='source' if i<2 or i==7 else 'abstain'
 groups=[]
 if i==7:groups=[[gold(rec,'CommittedCheckpoint',['publication_state: str','def __post_init__'])]]
 # Test discovery should return relevant source, not require a behavioral proof.
 if i<2:
  path='tests/test_training_recovery.py' if i==0 else 'tests/test_training_session.py'
  candidates=subprocess.check_output(['git','ls-tree','-r','--name-only',sha],cwd=repo,text=True).splitlines()
  matching=[x for x in candidates if x.startswith('tests/') and ('recovery' in x if i==0 else 'distributed_interface' in x) and x.endswith('.py')]
  assert matching, i
  funcs=[]
  for path in matching:
   raw=subprocess.check_output(['git','show',sha+':'+path],cwd=repo).decode();tree=ast.parse(raw)
   funcs=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name.startswith('test_') and ('restore' in ast.get_source_segment(raw,n) if i==0 else 'indices' in ast.get_source_segment(raw,n))]
   if funcs: break
  assert funcs,(i,path)
  n=funcs[0];groups=[[gold(path,n.name,[raw.splitlines()[n.lineno-1].strip()])]]
 cases.append(dict(id=f'R{len(cases)+1:02}',split='acceptance' if i%2 else 'development',question=q,scope='',kind=kind,groups=groups,forbidden=[]))
# Explicit scoping, inverse operation, and absent-subject cases.
extras=[('Show only checkpoint save_checkpoint atomic persistence code, not restoration.', 'nexa_train/core/training',check,'save_checkpoint',['staged.replace(path)']),('Show only checkpoint load_checkpoint file-reading code, not saving.', 'nexa_train/core/training',check,'load_checkpoint',['torch.load']),('Find ResourceBroker.release implementation.', 'nexa_train',None,None,[]),('Where is CircuitBreaker defined?', 'nexa_compute/core',cb,'CircuitBreaker',['failure_threshold: int','def before_call'])]
for q,scope,p,n,need in extras:
 cases.append(dict(id=f'R{len(cases)+1:02}',split='acceptance',question=q,scope=scope,kind='source' if p else 'abstain',groups=[[gold(p,n,need)]] if p else [],forbidden=[]))
protocol={'approaches':{'A':'Unmodified installed 0.4.1 baseline','B':'Lexical/structural with batch Git verification and reusable structural analysis; identical relevance/proof admission','C':'B plus local MiniLM semantic candidate ranking; same admission and proof checks'},'scope':'Committed Python source retrieval; live working-tree and general cross-language capabilities explicitly not added in this bounded slice. Test-discovery cases measure a known product gap.','freshness':'All questions newly authored for v2; same underlying repository as v1. Author and judge are the same agent; not independent blind qualification. Acceptance results stay unopened until candidate freeze.','quality_rule':'Every requested group must have a returned excerpt from an allowed symbol containing ALL required literal code fragments. Abstention requires no excerpts and insufficient_evidence. Any forbidden symbol overlap, citation mismatch, scope escape, or oversized result fails.','selection_gates':{'critical':'zero forbidden hits, citation errors, proof false positives, scope escapes; unchanged existing safety checks','quality':'at least 90 percent complete-context cases overall and acceptance; no new case failure versus A','performance':'warm p95 <= 250 ms and >= 30 percent lower than A on identical paired questions; cold/indexing and actual MCP costs reported separately','choice':'Choose simplest passing design; C needs >= 2 additional complete-context cases versus B with no losses to justify model dependency. If no candidate passes all gates, do not replace the installed default.'},'timing':'Sequential processes, no overlapping suite/model indexing; cold first request and two subsequent warm repetitions per case, rotating approach order by case; p95 nearest rank. Warm model resident for C; model load and corpus preparation reported separately.','budgets':{'default_max_bytes':8192,'cpu_only':True,'external_inference':False,'new_mcp_tools':0},'tuning':'Use development only; hash-freeze implementation before acceptance. Any acceptance-informed revision is a separate run, never overwrite.'}
(out/'cases.json').write_text(json.dumps({'repo':'nexa','sha':sha,'cases':cases},indent=2)+'\n');(out/'source-manifest.json').write_text(json.dumps(files,indent=2)+'\n');(out/'protocol.json').write_text(json.dumps(protocol,indent=2)+'\n');(out/'freeze.json').write_text(json.dumps({'files':{n:hashlib.sha256((out/n).read_bytes()).hexdigest() for n in ['cases.json','source-manifest.json','protocol.json']}},indent=2)+'\n')
print('Frozen',len(cases),'cases,',len(files),'Git-verified source files; no evaluation run yet.')
