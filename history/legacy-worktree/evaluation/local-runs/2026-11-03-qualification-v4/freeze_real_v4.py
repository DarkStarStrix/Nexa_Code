from pathlib import Path
import subprocess,json,hashlib,datetime,shutil,tempfile
old=Path(Path('/private/tmp/nexa-real-registry-current').read_text());p=Path(tempfile.mkdtemp(prefix='nexa-real-qualification-'))
for arm in ['baseline','candidate']:shutil.copytree(old/('baseline' if arm=='baseline' else 'candidate'),p/arm,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
for name in ['workflow_replay.py','stress_replay.py']:shutil.copy2(old/name,p/name)
for arm in ['baseline','candidate']:
 f=p/(arm+'-mcp');f.write_text('#!/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/python\nimport sys\nsys.path.insert(0,'+repr(str(p/arm))+')\nfrom nexa_code.cli import serve\nserve()\n');f.chmod(0o755)
r='/private/tmp/nexa-quality.lDCGih/scale/repo';sha='0671b821283ee2303c9cfcb250e1c27a05a61495'
def pin(role,path,text):
 blob=subprocess.check_output(['git','-C',r,'rev-parse',sha+':'+path],text=True).strip();lines=subprocess.check_output(['git','-C',r,'cat-file','blob',blob],text=True).splitlines();hits=[i for i,line in enumerate(lines,1) if line.strip()==text];assert len(hits)==1,(path,text,hits)
 return dict(role=role,path=path,blob=blob,line=hits[0],text=lines[hits[0]-1])
rows=[
('override-equals','platform','When passing a dotted configuration override whose value contains another equals sign, where is only the first separator split and which regression preserves the rest of the value?','experiment.notes=a=b','tests/config/test_config_units.py','assert result["experiment"]["notes"] == "a=b"','nexa_compute/config/loader.py','key, raw_value = override.split("=", 1)'),
('nested-config-merge','platform','Where does configuration merging recurse into a nested dictionary while preserving an untouched sibling, and which regression changes b while retaining c?','_merge_dict','tests/config/test_config_units.py','assert result["a"]["c"] == 2  # untouched nested key preserved','nexa_compute/config/loader.py','base[key] = _merge_dict(deepcopy(base[key]), value)'),
('missing-dataset-version','data','During dataset version checkout, where does missing version metadata raise a not-found error, and which regression requests an unknown content hash?','not found','tests/data/test_data_units.py','dvc.checkout("ds", "a" * 64, tmp_path / "out")','nexa_compute/data/versioning.py','raise ValueError(f"Version {version_hash} for dataset {name} not found")'),
('tracked-training-mode','training','Where are the v1 v2 and v3 training modes mapped to tracked TOML configuration files, and which regression checks that every resolved path has a TOML suffix?','get_base_config_path','tests/training/test_tracked_pipeline_modes.py','assert path.suffix == ".toml"','nexa_train/backends/pipeline.py','config_map = {"v1": "v1_stability.toml", "v2": "v2_performance.toml", "v3": "v3_full_train.toml"}'),
('query-expansion-base','serving-evaluation','When expanding a query embedding into two extra variants with zero noise, where is the original embedding retained first and which regression checks that first variant?','variants','tests/inference/test_inference_features.py','assert np.array_equal(variants[0], base)','nexa_inference/spectral/query_expansion.py','variants = [query_embedding]'),
('materials-selectable','serving-evaluation','For Materials candidate reselection without ranked fill, where are too few selectable candidates rejected, and which adapter regression asks for four when only one is accepted?','selectable','tests/evals/test_materials_adapter.py','with pytest.raises(ValueError, match="selectable"):','nexa_evals/adapters/materials/tasks.py','f"Only {len(candidate_pool)} candidates are selectable; need {args.target_cif_count}. "'),
('ssh-allocation','infrastructure','Where does pinned SSH binding validation reject a different allocation identity, and which regression supplies a different pod ID?','another allocation','tests/infra/test_ssh_binding.py','ssh.validate_binding(binding, current_pod_id="different-pod", current_host=binding.host)','nexa_infra/experiments/ssh_binding.py','raise ValueError("SSH binding belongs to another allocation")'),
('dependency-check-mode','rust-scripts','Where does dependency resolution select the explicit lock check flag, and which regression verifies the command is uv lock check rather than a resolution update?','--check','tests/repo/test_resolve_deps.py','assert calls == [["uv", "lock", "--check"]]','scripts/repo/resolve_deps.py','(args.check, "--check"),')]

cases=[]
for id,group,q,literal,tp,t,ip,i in rows:cases.append(dict(id=id,group=group,q=q,literal=literal,kind='pair',scope='',fresh=True,gold=[pin('test',tp,t),pin('implementation',ip,i)]))
cases += [dict(id='foreign-version-checkout',group='training',q='Within this package, where does dataset version checkout reject missing content-hash metadata?',literal='Version',kind='unsupported',scope='nexa_train',fresh=True,gold=[cases[2]['gold'][1]]),dict(id='ssh-auto-key-fallback',group='infrastructure',q='Which pinned SSH binding validator automatically falls back to a default key after the configured identity fingerprint changes?',literal='automatically falls back to a default key',kind='unsupported',scope='',fresh=True,gold=[]),dict(id='query-unit-normalization',group='serving-evaluation',q='Which query expansion method normalizes every generated embedding variant to unit norm before returning the variants?',literal='unit norm',kind='unsupported',scope='',fresh=True,gold=[])]

# Check exact anchor reuse across earlier canonical manifests.
seen=set()
root=Path('/Users/allanmurimiwandia/lab-memory-mcp/evaluation')
for f in root.glob('*.json'):
 try:spec=json.loads(f.read_text())
 except (ValueError,OSError):continue
 if isinstance(spec,dict):
  for c in spec.get('cases',[]):
   for g in c.get('gold',[]):
    if 'path' in g and 'line' in g:seen.add((g['path'],g['line']))
for name in ['real_workflows_v1.json','real_workflows_v2.json']:
 for c in json.loads((old/name).read_text())['cases']:
  for g in c['gold']:seen.add((g['path'],g['line']))
overlap=[(c['id'],g['path'],g['line']) for c in cases[:8] for g in c['gold'] if (g['path'],g['line']) in seen]
assert not overlap,overlap
spec=dict(schema='nexa.real_workflows.v4',created_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),base_sha=sha,policy={'gate':'At least 7/8 complete pairs and all 3 controls; no source edits after freeze','selection':'Eight real behavioral obligations across six groups, pinned before retrieval; not a population accuracy estimate','exposure':'New exact anchors checked against earlier canonical manifests and real workflow v1/v2; related file families may be familiar'},cases=cases)
f=p/'real_workflows_v4.json';f.write_text(json.dumps(spec,indent=2)+'\n');digest=hashlib.sha256(f.read_bytes()).hexdigest()
runner=p/'workflow_replay.py';s=runner.read_text().replace('MANIFESTS = {',"MANIFESTS = {'real_workflows_v4.json': '"+digest+"', ");runner.write_text(s)
identity={str(f.relative_to(p/'candidate')):hashlib.sha256(f.read_bytes()).hexdigest() for f in (p/'candidate').rglob('*.py')};(p/'source-freeze.json').write_text(json.dumps(identity,indent=2)+'\n')
Path('/private/tmp/nexa-real-qualification-v4-current').write_text(str(p));print(p,digest)
