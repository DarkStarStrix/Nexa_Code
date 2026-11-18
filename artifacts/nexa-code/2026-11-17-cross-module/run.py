from pathlib import Path
import json
ROOT=Path(__file__).parent
prior=ROOT.parent/'2026-11-17-hf-route/run_batch.py'
ns={'__file__':str(prior),'__name__':'cross_module'}
s=prior.read_text().split("run('before',",1)[0].replace("(ROOT/'questions.json').write_text(json.dumps(CASES,indent=2))",'')
s=s.replace("            assert result.get('sha')==SHA,response", "            if response.get('result',{}).get('isError'):\n                records.append(dict(batch=batch,question=question,expected=expected,complete=False,ms=ms,response=response,error=True))\n                continue\n            assert result.get('sha')==SHA,response")
exec(compile(s,str(prior),'exec'),ns);ns['ROOT']=ROOT
cases=[
('config','Where is an override without an equals sign rejected, and which test checks the error?', [('nexa_compute/config/loader.py',66),('tests/config/test_config_units.py',170)]),
('config','How are extra equals signs retained in an override value, and which assertion verifies the value?', [('nexa_compute/config/loader.py',67),('tests/config/test_config_units.py',161)]),
('storage','Where does insufficient destination disk space raise StorageError, and which test simulates low free space?', [('nexa_compute/core/storage.py',52),('tests/core/test_storage_disk_guard.py',18)]),
('inference','Where does the embedding adapter reject output with the wrong batch shape, and which test sends two inputs to a vector-output model?', [('nexa_inference/serving/runtime.py',150),('tests/inference/test_scalar_batch_cardinality.py',30)]),
('evals','How does rate bootstrap reuse observation weights, and which assertion verifies the weighted point estimate?', [('nexa_evals/core/aggregate.py',78),('tests/evals/test_bootstrap_estimators.py',29)]),
('models','Where is an unknown model architecture rejected by the shared registry, and which test checks the spectral loader propagates the error?', [('nexa_models/reference/base.py',23),('tests/inference/test_shared_model_registry.py',32)]),
('data','Where is a changed local input artifact size rejected, and which test mutates the input before loading its manifest?', [('nexa_compute/data_runtime/planner.py',34),('tests/data/test_data_runtime.py',134)]),
('workflows','How does releasing an old lease avoid revoking its replacement, and which assertion checks both remaining lease IDs?', [('nexa_compute/workflows/control_plane.py',266),('tests/workflows/test_resource_lease_ownership.py',127)]),
('infra','How does a bounded sync outbox batch reserve room for ordinary history alongside priority artifacts, and which test checks that order?', [('nexa_infra/experiments/outbox.py',460),('tests/infra/test_bounded_mirror.py',26)]),
('contradiction','Which test proves an override without an equals sign is silently accepted?',None),
('contradiction','Which test proves insufficient destination disk space is ignored when free bytes are known?',None),
('contradiction','Which test proves the shared registry silently substitutes a default for an unknown architecture?',None),
('unsupported','Which test proves the sync outbox teleports a GPU to the moon?',None),
]
(ROOT/'questions.json').write_text(json.dumps(cases,indent=2))
command=['/Users/allanmurimiwandia/lab-memory-mcp/.venv/bin/nexa-code-mcp']
for i in range(3):
 ns['CASES']=cases[i:]+cases[:i]
 ns['run']('fresh-'+str(i+1),command)
ns['CASES']=[(r['batch'],r['question'],r['expected']) for r in json.loads((ROOT.parent/'2026-11-17-request-claims/regression-complete.json').read_text())['records']]
ns['run']('retained',command)
