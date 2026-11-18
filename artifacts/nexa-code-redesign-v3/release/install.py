"""Install the verified local B release with an exact prior-source backup."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,tempfile
root=Path(__file__).resolve().parent;stage=root/'candidate-source';target=Path('/Users/allanmurimiwandia/nexa-code');baseline=root.parents[1]/'nexa-code-redesign-v2/baseline-source'
frozen=json.loads((root/'implementation-freeze.json').read_text())
for name,digest in frozen['candidate'].items():assert hashlib.sha256((stage/name).read_bytes()).hexdigest()==digest,name
summary=json.loads((root/'summary.json').read_text());assert summary['functional_gates_passed'] and summary['aggregate_latency_gate_passed']
suite=json.loads((root/'suite-summary.json').read_text());assert not suite['new_failures'] and not suite['skipped']
for p in (baseline/'nexa_code').glob('*.py'):assert p.read_bytes()==(target/'nexa_code'/p.name).read_bytes(),'Installed source changed during work: '+p.name
for p in (baseline/'tests').glob('*.py'):assert p.read_bytes()==(target/'tests'/p.name).read_bytes(),'Installed tests changed during work: '+p.name
for name in ['relevance_gate.py','evidence.py','retrieval.py','direct_proofs.py','behavior_relationships.py','composed_proofs.py']:
 assert (target/'nexa_code'/name).read_bytes()==(stage/'nexa_code'/name).read_bytes(),name
changed=['nexa_code/query_intent.py','nexa_code/prepared_source.py','nexa_code/source_search.py','nexa_code/service.py','nexa_code/mcp_server.py','tests/test_query_contract.py','tests/test_prepared_source.py','README.md','pyproject.toml'];backup=target/'verification/B-query-0.5.4';backup.mkdir(exist_ok=False)
config=Path('/Users/allanmurimiwandia/.codex/config.toml');config_digest=hashlib.sha256(config.read_bytes()).hexdigest()
for name in changed:
 path=target/name
 if path.exists():
  saved=backup/'before'/name;saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,saved)
 fd,tmp=tempfile.mkstemp(prefix='.B-query-',dir=path.parent)
 try:
  with os.fdopen(fd,'wb') as f:f.write((stage/name).read_bytes())
  os.replace(tmp,path)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
wheel='nexa_code-0.5.4-py3-none-any.whl';shutil.copy2(root/'dist'/wheel,target/'dist'/wheel)
subprocess.run([str(target/'.venv/bin/python'),'-m','pip','install','--no-index','--no-deps',str(target/'dist'/wheel)],check=True)
assert hashlib.sha256(config.read_bytes()).hexdigest()==config_digest
receipt={'version':'0.5.4','changed':changed,'backup':str(backup/'before'),'tool':'read_evidence','mcp_config_unchanged':True,'proof_modules_unchanged':True,'original_tests_unchanged':True,'evaluation':str(root),'qualification':'Local source-retrieval release, not independent blind or production scientific qualification','wheel_sha256':hashlib.sha256((target/'dist'/wheel).read_bytes()).hexdigest()};(backup/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');(root/'install-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');print('Installed local B release 0.5.4; original source backed up and single-tool MCP configuration preserved.')
