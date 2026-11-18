import hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SHA='0671b821283ee2303c9cfcb250e1c27a05a61495'
def git(*args): return subprocess.check_output(['git',*args],text=True)
def gold(role,path,needle,occurrence=None):
    lines=git('show',SHA+':'+path).splitlines()
    matches=[(i,t) for i,t in enumerate(lines,1) if needle in t]
    assert len(matches)==1 or occurrence is not None,(path,needle,matches)
    n,text=matches[occurrence or 0]
    return dict(role=role,path=path,line=n,text=text,blob=git('rev-parse',SHA+':'+path).strip())
def G(role,path,needle,occurrence=None): return gold(role,path,needle,occurrence)
# Source and test behavior inspected before retrieval. Two wordings share one family.
families=[
('workflow','platform',True,'Find the platform documentation, implementation, and regression test for blocking downstream tasks when an output manifest is invalid.','A preparation task wrote broken JSON. What documents the downstream gating rule, what reports the invalid manifest, and what test checks the dependent task is blocked?','invalid output manifest',[
G('implementation','nexa_compute/workflows/readiness.py','errors.append(f"invalid output manifest'),G('test','tests/workflows/test_stable_kernel_foundation.py','assert receipt.tasks["evaluate"].state is TaskState.BLOCKED'),G('documentation','docs/platform/overview/UNIFIED_NEXA_RUNTIME.md','Validated output manifests gate downstream tasks')]),
('input-size','data-runtime',False,'Where does the data runtime reject a local input artifact whose size changed, and which test changes the file before loading the input manifest?','An input file was replaced after its manifest was written. Find the byte-count check in data preparation and the regression test that triggers it.','local input artifact size changed',[
G('implementation','nexa_compute/data_runtime/planner.py','raise ValueError(f"local input artifact size changed'),G('test','tests/data/test_data_runtime.py','with pytest.raises(ValueError, match="size changed")')]),
('inspection','training',False,'Find the documentation, guard, and test showing an unknown Unsloth parameter is rejected before any workload runs.','A launcher config misspells an Unsloth option. What documents the refusal, what validates the key, and what test proves training was never called?','Unknown Unsloth parameter',[
G('implementation','nexa_train/backends/unsloth_args.py','raise ValueError(f"Unknown Unsloth parameter'),G('test','tests/training/test_unsloth_preview.py','workload.assert_not_called()'),G('documentation','docs/platform/pipelines/TRAINING.md','Unknown Unsloth dictionary keys fail inspection')]),
('cfd-mask','cfd-adapter',False,'Where does NexaCFD exclude invalid field cells from supervised loss, and which test changes only those cells and compares losses?','For the CFD adapter, huge target values outside the validity domain must not change the field objective. Find the calculation and the test comparison.','squared_error',[
G('implementation','nexa_train/adapters/cfd/objective.py','square() * mask'),G('test','tests/cfd/test_nexacfd_training_adapter.py','assert torch.equal(first["field_loss"], second["field_loss"])')]),
('unknown-model','models-inference',False,'Where does the shared model registry reject an unknown architecture, and which spectral loader test expects that error?','Loading a spectral checkpoint names an unregistered model. Find the shared construction guard and its inference regression test.','Unknown model',[
G('implementation','nexa_models/reference/base.py','raise KeyError(f"Unknown model'),G('test','tests/inference/test_shared_model_registry.py','with pytest.raises(KeyError, match="Unknown model')]),
('ledger-epoch','evaluation',False,'Where does the evaluation ledger reject a stale epoch on append, and which test acquires a second epoch before attempting the old append?','An evaluation resumer loses ownership when another resumer acquires a new epoch. Find the fence and the regression test of the stale writer.','stale ledger epoch',[
G('implementation','nexa_evals/core/ledger.py','raise LedgerError("stale ledger epoch")',0),G('test','tests/evals/test_protocol_core.py','ledger.append(first, "stale")')]),
('mirror-private','infrastructure',False,'Where does experiment artifact enumeration skip symbolic-link files, and which mirror test verifies only the regular public artifact was uploaded?','An experiment output links to private input bytes. Find the enumeration exclusion and the mirror test that checks the actual uploaded source is the public file.','path.is_symlink()',[
G('implementation','nexa_infra/experiments/outbox.py','if path.is_symlink() or not path.is_file()'),G('test','tests/infra/test_experiment_mirror_privacy.py','assert source == public')]),
('override-conflict','infra-training',False,'Where does the experiment catalog reject a training override that conflicts with an existing command override, and which test supplies both values?','A catalog binds batch size three but the stage command already says two. Find the conflict guard and the test of that exact collision.','Catalog override conflicts',[
G('implementation','nexa_infra/experiments/catalog.py','raise ValueError(f"Catalog override conflicts'),G('test','tests/infra/test_catalog_override_binding.py','_bind_training_stage(stage, {"batch_size": 3}, CONFIG)',0)]),
('native-alias','rust-data',False,'Where does the Rust data-quality writer reject output handles that alias its input, and which Python compiled-wrapper test verifies a deduplication hardlink leaves input bytes intact?','Data-quality deduplication is asked to write through a hardlink to its input. Find the native identity check and the wrapper regression assertion preserving the original bytes.','distinct files',[
G('implementation','rust/nexa_data_quality/src/outputs.rs','Ok(handle) if seen.contains(&handle) => return Err(collision()),'),G('test','tests/native/test_quality_destination_identity.py','assert src.read_bytes() == before',0)]),
('perf-content','performance',False,'Where does the performance evidence store reject undeclared artifact files, and which test adds an unexpected entry before loading?','An extra file appears inside a retained performance receipt directory. Find the contents check and the regression test that injects it.','incomplete or unexpected evidence artifact contents',[
G('implementation','nexa_perf/core/store.py','raise ArtifactError("incomplete or unexpected evidence artifact contents")'),G('test','tests/perf/test_evidence_store.py','(directory / "unexpected").touch()')]),
('script-owner','scripts',False,'Where does command-role validation require a real canonical target for a compatibility script, and which test uses a missing target?','A legacy script declares a replacement module that does not exist. Find the ownership validator diagnostic and the test checking it.','canonical module is missing',[
G('implementation','scripts/repo/validate_ownership.py','errors.append(f"canonical module is missing:'),G('test','tests/repo/test_script_roles.py','assert any("canonical module is missing" in error for error in errors)')]),
('mol-empty','mol-adapter',False,'Where does the Nexa Mol graph batch cache reject an empty key list, and which test calls it with no keys?','The molecular graph cache receives a batch with zero requested molecules. Find its refusal and the regression call that exercises it.','Cannot pack an empty graph batch',[
G('implementation','nexa_train/adapters/nexa_mol/models.py','raise ValueError("Cannot pack an empty graph batch")'),G('test','tests/nexa_mol/test_batch_cache.py','cache.pack([])')]),
('sci-routing','sci-adapter',False,'Where does sparse expert sorted dispatch group assignments with a stable sort, and which test compares dispatched outputs with the reference?','For the scientific language-model adapter, find the stable grouping in sorted expert dispatch and the test asserting numerical output parity with the original route.','dispatch_sorted',[
G('implementation','nexa_train/adapters/llm/model.py','order = assignments.argsort(stable=True)',0),G('test','tests/nexa_sci/test_sorted_dispatch.py','torch.testing.assert_close(actual, expected, rtol=1e-12, atol=1e-12)')]),
]
cases=[]
for ident,group,seen,q,p,literal,expected in families:
 for variant,question in [('direct',q),('paraphrase',p)]:
  cases.append(dict(id=ident+'-'+variant,family=ident,group=group,previously_seen=seen,kind='positive',question=question,literal=literal,scope='',gold=expected))
# Unsupported capabilities are narrowly scoped; no global absence claim is needed.
for ident,q,scope,literal in [
('moon','Where does the evaluation ledger teleport a GPU to the moon?','nexa_evals/core','teleport'),
('sms','Where does the Unsloth argument declaration send an SMS for a typo?','nexa_train/backends','send_sms'),
('blockchain','Which blockchain notarizes the molecular graph batch cache?','nexa_train/adapters/nexa_mol','blockchain'),
('wrong-project','Where does the Nexa Mol graph cache reject an empty batch?','nexa_train/adapters/cfd','Cannot pack an empty graph batch'),
('wrong-owner','Where does the evaluation ledger reject a stale epoch?','nexa_inference','stale ledger epoch'),
('wrong-language','Where does the Rust data quality implementation send Slack alerts for duplicate output handles?','rust/nexa_data_quality','slack')]:
 cases.append(dict(id=ident,family=ident,group='negative-control',previously_seen=False,kind='unsupported',question=q,literal=literal,scope=scope,gold=[]))
spec=dict(schema_version=1,sha=SHA,notes='Pinned before new retrieval. Workflow family previously seen. Other families overlap prior topics; this is a broadened regression baseline, not a blind external benchmark. Native source inspection is not a compiled-wrapper execution.',cases=cases)
data=(json.dumps(spec,indent=2)+'\n').encode(); (ROOT/'frozen.json').write_bytes(data)
(ROOT/'frozen.sha256').write_text(hashlib.sha256(data).hexdigest()+'  frozen.json\n')
print(len(cases), 'cases frozen',hashlib.sha256(data).hexdigest())
