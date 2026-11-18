from pathlib import Path
import json,subprocess,hashlib,datetime
root=Path('/private/tmp/nexa-quality.lDCGih/scale/repo');sha='0671b821283ee2303c9cfcb250e1c27a05a61495'
def gold(role,path,needle):
 raw=subprocess.check_output(['git','-C',str(root),'show',sha+':'+path]).decode();lines=raw.splitlines()
 matches=[(i,l) for i,l in enumerate(lines,1) if l.strip()==needle]
 assert len(matches)==1,(path,needle,matches)
 n,text=matches[0]
 oid=subprocess.check_output(['git','-C',str(root),'rev-parse',sha+':'+path]).decode().strip()
 return dict(role=role,path=path,line=n,blob=oid,text=text)
def case(id,q,literal,test,impl):
 return dict(id=id,kind='pair',scope='',q=q,literal=literal,gold=[gold('test',*test),gold('implementation',*impl)])
cases=[
 case('checkpoint-replacement','If serializing a replacement training checkpoint raises, which save path leaves the existing checkpoint readable, and which regression checks both its bytes and restored weight?', 'staged.replace', ('tests/training/test_checkpoint_failure_paths.py','assert path.read_bytes() == previous'), ('nexa_train/core/training/checkpoint.py','staged.replace(path)')),
 case('image-removal','When a project image asks to remove protected distributions or a malformed name, which validation rejects the recipe, and which parameterized regression exercises those inputs?', 'distribution removal', ('tests/repo/test_project_image_spec.py','with pytest.raises(ValueError, match="distribution removal"):'),('nexa_infra/docker/project_spec.py','raise ValueError("invalid or protected distribution removal")')),
 case('cache-expiry','Where does the embedding cache discard an entry after its TTL has elapsed, and which test verifies that an expired cached vector cannot be retrieved?', 'self.ttl', ('tests/inference/test_inference_features.py','assert cache.get("b") is None  # expired by TTL'),('nexa_inference/spectral/caching.py','if time.time() - timestamp > self.ttl:')),
 case('stream-readiness','Before freezing scientific stream exclusions, where is an incomplete shard inventory refused, and which test supplies fewer shards than expected?', 'complete pinned inventory', ('tests/nexa_sci/test_stream_selection.py','with pytest.raises(ValueError, match="complete"):'),('nexa_data/adapters/nexa_sci/stream_selection.py','raise ValueError("complete pinned inventory required before freezing exclusions")')),
 case('cancel-ownership','If stopping a running workflow cannot confirm that computation ended, where does cancellation retain ownership, and which regression verifies the resources remain allocated for a retry?', 'stop did not confirm', ('tests/workflows/test_artifact_and_cancellation_integrity.py','assert len(scheduler.broker.active(inventory)) == 1'),('nexa_compute/workflows/scheduler.py','raise RuntimeError("stop did not confirm workload cessation")')),
]
cases.extend([
 dict(id='foreign-cache',kind='outside',scope='nexa_models',q='Within this package, where does the embedding cache discard entries whose TTL has elapsed?',literal='self.ttl',gold=[cases[2]['gold'][1]]),
 dict(id='cache-sliding-expiry',kind='absent',scope='nexa_inference/spectral',q='Which embedding cache get branch resets the insertion timestamp on every successful hit so its TTL starts again?',literal='sliding expiration',gold=[])
])
spec=dict(base_sha=sha,created_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),cases=cases,
 design='Five previously unqueried behaviors across training, infrastructure, inference, data and workflow ownership. Gold pinned by direct Git inspection before retrieval. Two excerpts of up to 12 lines, 8192 bytes. Pass: at least 4/5 complete pairs, both controls empty, every prior gold retained. No tuning on this set before qualification.',
 negative_evidence={'cache-sliding-expiry':'EmbeddingCache.get reads the insertion timestamp, deletes expired values, then updates LRU order only. Only set writes (time.time(), embedding). This control tests a plausible but absent sliding-expiry contract, not a nonsensical request.'})
p=Path('real_repo_acceptance_v2.json');p.write_text(json.dumps(spec,indent=2)+'\n');print(hashlib.sha256(p.read_bytes()).hexdigest())
print([(c['id'],[(g['path'],g['line']) for g in c['gold']]) for c in cases])
