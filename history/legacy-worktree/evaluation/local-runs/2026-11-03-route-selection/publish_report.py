from pathlib import Path
import ast,datetime,hashlib,json,shutil,subprocess
stage=Path('/private/tmp/nexa-route-selection-x8i99sj6')
root=Path('/Users/allanmurimiwandia/lab-memory-mcp')
dest=root/'evaluation/local-runs/2026-11-03-route-selection'
pub=stage/'publication'
assert not dest.exists(), 'Report destination already exists'
for name in ['REAL_REPO_EVAL.md','workflow_replay.py']:
 assert (root/'evaluation'/name).read_bytes()==(pub/(name+'.before')).read_bytes(), 'Existing file changed; refuse overwrite: '+name
assert not (root/'evaluation/real_workflows_v2.json').exists(), 'Manifest destination already exists'
for arm,filename in [('candidate','candidate-final-source.json'),('baseline','baseline-final-source.json'),('qualification-source','candidate-source-freeze.json')]:
 for rel,digest in json.loads((stage/filename).read_text()).items():
  data=(stage/arm/rel).read_bytes()
  assert hashlib.sha256(data).hexdigest()==digest,(arm,rel)
  ast.parse(data,filename=rel)

def fingerprint():
 files={}
 for folder in ['nexa_code','lab_memory_mcp','tests']:
  for f in (root/folder).rglob('*.py'):
   files[str(f.relative_to(root))]=hashlib.sha256(f.read_bytes()).hexdigest()
 for name in ['pyproject.toml','README.md']:
  files[name]=hashlib.sha256((root/name).read_bytes()).hexdigest()
 return files
before=fingerprint()
mainrepo=Path('/Users/allanmurimiwandia/Nexa_compute')
status=lambda:subprocess.check_output(['git','status','--porcelain=v1','-uall'],cwd=mainrepo,text=True)
main_before=status()
main_diff_before=subprocess.check_output(['git','diff','--binary'],cwd=mainrepo)
previous=json.loads((root/'evaluation/local-runs/2026-11-03-real-workflows/preservation.json').read_text())['after']
dest.mkdir(parents=True)
for f in pub.iterdir():
 if f.is_file():shutil.copy2(f,dest/f.name)
for f in stage.iterdir():
 if f.is_file() and f.suffix in {'.json','.jsonl','.log','.py','.tsv','.patch'}:
  shutil.copy2(f,dest/f.name)
for arm in ['baseline','candidate','qualification-source']:
 for pkg in ['nexa_code','lab_memory_mcp']:
  shutil.copytree(stage/arm/pkg,dest/arm/pkg,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
 launcher=dest/(arm+'-mcp')
 launcher.write_text('#!'+str(root/'.venv/bin/python')+'\nimport sys\nsys.path.insert(0,'+repr(str(dest/arm))+')\nfrom nexa_code.cli import serve\nserve()\n')
 launcher.chmod(0o755)
# Preserve the rejected tokenizer experiment separately from every usable candidate.
shutil.copytree(stage/'stem_trial/nexa_code',dest/'rejected-tokenizer/nexa_code',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
for name in ['workflow_replay.py','real_workflows_v2.json']:
 shutil.copy2(stage/name,root/'evaluation'/name)
(root/'evaluation/REAL_REPO_EVAL.md').write_bytes((pub/'REAL_REPO_EVAL.md').read_bytes())
after=fingerprint()
assert before==after,'Installed source unexpectedly changed'
assert main_before==status(),'Nexa_Compute status changed during publication'
assert main_diff_before==subprocess.check_output(['git','diff','--binary'],cwd=mainrepo),'Nexa_Compute diff changed during publication'
receipt=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),destination=str(dest),candidate_installed=False,qualification='failed; later v2 run is exposed development',source_files_checked=len(before),installed_source_unchanged=True,installed_source_matches_previous_report=before==previous,main_status_and_diff_unchanged=True,index_rebuilt=False,live_server_restarted=False,modified_canonical_files=['evaluation/REAL_REPO_EVAL.md','evaluation/workflow_replay.py'],new_manifest='evaluation/real_workflows_v2.json',files={str(f.relative_to(dest)):hashlib.sha256(f.read_bytes()).hexdigest() for f in dest.rglob('*') if f.is_file()})
(dest/'publication-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
(dest/'preservation.json').write_text(json.dumps(dict(before=before,after=after,main_status=main_before,main_diff_sha256=hashlib.sha256(main_diff_before).hexdigest()),indent=2)+'\n')
print(json.dumps({k:v for k,v in receipt.items() if k!='files'},indent=2))
