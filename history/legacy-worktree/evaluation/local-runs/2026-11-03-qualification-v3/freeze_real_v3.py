from pathlib import Path
import subprocess,json,hashlib,datetime,shutil,tempfile
old=Path(Path('/private/tmp/nexa-real-native-current').read_text());p=Path(tempfile.mkdtemp(prefix='nexa-real-qualification-'))
for arm in ['baseline','candidate']:shutil.copytree(old/('baseline' if arm=='baseline' else 'candidate'),p/arm,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
for name in ['workflow_replay.py','stress_replay.py']:shutil.copy2(old/name,p/name)
for arm in ['baseline','candidate']:
 f=p/(arm+'-mcp');f.write_text('#!/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/python\nimport sys\nsys.path.insert(0,'+repr(str(p/arm))+')\nfrom nexa_code.cli import serve\nserve()\n');f.chmod(0o755)
r='/private/tmp/nexa-quality.lDCGih/scale/repo';sha='0671b821283ee2303c9cfcb250e1c27a05a61495'
def pin(role,path,text):
 blob=subprocess.check_output(['git','-C',r,'rev-parse',sha+':'+path],text=True).strip();lines=subprocess.check_output(['git','-C',r,'cat-file','blob',blob],text=True).splitlines();hits=[i for i,line in enumerate(lines,1) if line.strip()==text];assert len(hits)==1,(path,text,hits)
 return dict(role=role,path=path,blob=blob,line=hits[0],text=lines[hits[0]-1])
rows=[
('legacy-directory','platform','When discovering scaffold projects, where is the original legacy directory retained as the project root, and which regression checks its mixed-case name?','Nexa_Sci','tests/core/test_project_registry.py','assert project.root.name == "Nexa_Sci"','nexa_compute/core/project_registry.py','return ProjectMetadata(slug=slug, display_name=display_name, root=project_dir, manifest=data)'),
('changed-input-size','data','Before data partition planning, where does input manifest loading reject an artifact whose local byte size changed, and which regression modifies the source bytes?','size changed','tests/data/test_data_runtime.py','with pytest.raises(ValueError, match="size changed"):','nexa_compute/data_runtime/planner.py','raise ValueError(f"local input artifact size changed: {candidate}")'),
('legacy-sweep-decimal','training','For legacy Materials sweep run names, where is the pair energy scale decoded using a divisor of one hundred, and which test verifies that p100 means one?','pair_energy_scale','tests/training/test_training_grid_analysis.py','assert manual["pair_energy_scale"] == 1.0','nexa_train/metrics/grid_analyzer.py','"pair_energy_scale": _decode_decimal_token(values["pair_energy_scale"], scale=100.0),'),
('retention-filter','serving-evaluation','Where does spectral reranking filter candidates using retention-time tolerance, and which regression combines that filtering with instrument metadata?','rt_tolerance','tests/inference/test_inference_features.py','assert reranked[0]["metadata"]["instrument"] == "QTOF"','nexa_inference/spectral/reranker.py','if rt is None or abs(float(rt) - query_rt) <= self.rt_tolerance:'),
('hydration-destination','infrastructure','Where does artifact hydration reject duplicate destinations before writing inputs, and which regression supplies the same artifact twice?','duplicate hydration destinations','tests/infra/test_experiment_hydration_failures.py','def test_hydration_rejects_duplicate_destinations_before_writing(tmp_path: Path):','nexa_infra/experiments/hydration.py','raise ValueError("duplicate hydration destinations")'),
('dag-back-edge','rust-scripts','Where does the repository dependency validator record a cycle when DFS encounters a gray neighbor, and which regression verifies an a-to-b-to-a cycle?','detect_cycles','tests/repo/test_validate_dag.py','assert detect_cycles({"a": {"b"}, "b": {"a"}}) == [["a", "b", "a"]]','scripts/repo/validate_dag.py','cycles.append(path[cycle_start:] + [neighbor])'),
('environment-age','rust-scripts','Where does local environment-file age reporting mark a file expired after the maximum days, and which regression distinguishes a 65-day file from a 95-day file?','expired','tests/repo/test_validate_env_files.py','(Path("service.env"), "expired"),','scripts/repo/validate_env_files.py','findings.append(EnvAgeFinding(path=rel, age_days=age_days, level="expired"))'),
('split-sum','platform','Where does shared training configuration reject train validation and test fractions that fail to sum to one, and which test supplies fractions totaling point nine?','sum to 1','tests/config/test_config_units.py','DataSplitConfig(train=0.5, validation=0.3, test=0.1)','nexa_compute/config/schema.py','raise ValueError("Train/validation/test splits must sum to 1.0")')]
cases=[]
for id,group,q,literal,tp,t,ip,i in rows:cases.append(dict(id=id,group=group,q=q,literal=literal,kind='pair',scope='',fresh=True,gold=[pin('test',tp,t),pin('implementation',ip,i)]))
cases += [dict(id='foreign-reranker',group='data',q='Within this package, where does spectral reranking enforce retention-time tolerance and instrument metadata filters?',literal='rt_tolerance',kind='unsupported',scope='nexa_data',fresh=True,gold=[cases[3]['gold'][1]]),dict(id='age-secret-rotation',group='rust-scripts',q='Which environment-file age checker automatically replaces expired API secrets with newly issued credentials?',literal='automatically replaces expired API secrets',kind='unsupported',scope='',fresh=True,gold=[]),dict(id='dag-auto-removal',group='rust-scripts',q='Which dependency validator fixes a detected cycle by deleting source imports automatically?',literal='deleting source imports automatically',kind='unsupported',scope='',fresh=True,gold=[])]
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
spec=dict(schema='nexa.real_workflows.v3',created_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),base_sha=sha,policy={'gate':'At least 7/8 complete pairs and all 3 controls; no source edits after freeze','selection':'Eight real behavioral obligations across six groups, pinned before retrieval; not a population accuracy estimate','exposure':'New exact anchors checked against earlier canonical manifests and real workflow v1/v2; related file families may be familiar'},cases=cases)
f=p/'real_workflows_v3.json';f.write_text(json.dumps(spec,indent=2)+'\n');digest=hashlib.sha256(f.read_bytes()).hexdigest()
runner=p/'workflow_replay.py';s=runner.read_text().replace('MANIFESTS = {',"MANIFESTS = {'real_workflows_v3.json': '"+digest+"', ");runner.write_text(s)
identity={str(f.relative_to(p/'candidate')):hashlib.sha256(f.read_bytes()).hexdigest() for f in (p/'candidate').rglob('*.py')};(p/'source-freeze.json').write_text(json.dumps(identity,indent=2)+'\n')
Path('/private/tmp/nexa-real-qualification-current').write_text(str(p));print(p,digest)
