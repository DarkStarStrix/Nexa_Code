"""Independent source-only adversarial authoring; no retrieval imports or execution."""
import ast, hashlib, json, pathlib, subprocess
BASE=pathlib.Path(__file__).resolve().parents[1]
REPO='/Users/allanmurimiwandia/Nexa_compute'; SHA='c5f2c31f70b754d02bdd2b0e257477e90018c90e'
A='nexa_compute/core/artifacts.py'; S='nexa_compute/core/storage.py'; R='nexa_compute/core/registry.py'; T='tests/test_registry.py'; D='tests/core/test_storage_disk_guard.py'
paths=[A,S,R,T,D]; sources={p:subprocess.check_output(['git','-C',REPO,'show',f'{SHA}:{p}'],text=True) for p in paths}
def anchor(p,name):
 tree=ast.parse(sources[p]); found=[]
 def walk(ns,prefix=''):
  for n in ns:
   if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
    q=prefix+n.name
    if q==name: found.append(n)
    walk(n.body,q+'.')
 walk(tree.body); n=found[0]
 return dict(path=p,symbol=name,start_line=n.lineno,end_line=n.end_lineno,blob_sha=subprocess.check_output(['git','-C',REPO,'rev-parse',f'{SHA}:{p}'],text=True).strip(),source_sha256=hashlib.sha256(sources[p].encode()).hexdigest())
# Each row is a distinct claim or exclusion, grounded in a named operation's scope.
groups={
'proof_false_positives':[
(T,'test_register_and_resolve','Does this test prove that registration uploads model bytes to S3?','No; it registers and compares URI strings, without upload/readback.'),
(T,'test_register_and_resolve','Does this test prove rejection of unknown version references?','No; only existing explicit version and implicit latest are resolved.'),
(T,'test_register_and_resolve','Does this test prove stored artifact hashes are recomputed?','No; metadata contains framework/params and no hash verification assertion.'),
(T,'test_register_and_resolve','Does this test establish registry recovery after process crash?','No crash or recovery operation is exercised.'),
(T,'test_version_increment','Does this test establish version uniqueness under concurrent registration?','No; two calls are sequential and assert 1.0.0 then 1.0.1.'),
(T,'test_version_increment','Does this test establish semantic-version sorting of explicit versions?','No; automatic sequential increments are checked.'),
(T,'test_version_increment','Does this test reject duplicate explicit versions?','No explicit versions or expected error are present.'),
(T,'test_tags_promotion','Does this test prove that an unknown version cannot be promoted?','No; both promoted versions are registered earlier.'),
(T,'test_tags_promotion','Does this test prove blank tags are rejected?','No; prod is the only promoted tag.'),
(T,'test_tags_promotion','Does this test establish filesystem COMPLETE-marker enforcement?','No; it calls ModelRegistry.promote and resolves prod URI strings.'),
(D,'test_check_disk_space_raises_storage_error_when_low','Is this a success-path test for sufficient destination capacity?','No; free=128 for4096 bytes and pytest.raises StorageError.'),
(D,'test_check_disk_space_passes_when_enough','Is this the test proving disk-full rejection?','No; free=10**9 and direct call must not raise.'),
(D,'test_storage_error_is_not_oserror','Does this test exercise an actual storage-copy retry loop?','No; it only asserts the exception inheritance distinction.'),
(D,'test_check_disk_space_raises_storage_error_when_low','Does this low-space test prove that partially copied files are removed?','No; only the guard is called, with mocked disk usage.'),
(D,'test_check_disk_space_passes_when_enough','Does this test demonstrate remote object durability?','No; local temporary path and mocked disk usage only.'),
(D,'test_check_disk_space_raises_storage_error_when_low','Does this test establish behavior on permission-denied stat failures?','No; no stat/permission failure is injected.'),
(T,'test_register_and_resolve','Does this test prove metadata round-trips through the registry API?','No; returned URI values are asserted, not restored metadata.'),
(T,'test_tags_promotion','Does this test prove registration increments versions correctly?','No explicit version assertions; test_version_increment covers that.'),
(T,'test_version_increment','Does this test prove implicit latest resolves to the second URI?','No resolution call/assertion exists in this test.'),
(D,'test_storage_error_is_not_oserror','Does this test prove every insufficient-space sync exits before copy?','No; inheritance is asserted without exercising sync ordering.')],
'inverse_operations':[
(A,'promote','Find artifact pointer promotion, excluding artifact creation.','Requires COMPLETE then writes/fsyncs/replaces pointer; not create_artifact.'),
(A,'create_artifact','Find artifact creation, excluding pointer updates.','Producer temporary directory, metadata write and _finalise; no pointer argument.'),
(A,'load_artifact_meta','Find metadata reading rather than writing.','Reads meta.json, parses JSON, calls ArtifactMeta.from_dict.'),
(A,'_write_meta','Find metadata writing rather than loading.','Serializes to_dict then write_text and fsync.'),
(A,'ArtifactMeta.from_dict','Find mapping-to-metadata reconstruction, excluding serialization.','Builds typed metadata from mapping with key checks/coercions.'),
(A,'ArtifactMeta.to_dict','Find metadata-to-mapping serialization, excluding deserialization.','Returns mapping with bytes int, inputs list, labels dict.'),
(R,'ModelRegistry.resolve','Find tag/version-to-URI lookup, excluding registration.','Selects models or joined tag records; no insert.'),
(R,'ModelRegistry.register','Find new model registration, excluding URI resolution.','Inserts model and latest/custom tags then returns version.'),
(R,'ModelRegistry.promote','Find changing a registry tag, excluding filesystem pointer promotion.','Checks version and upserts model_tags.'),
(R,'promote_pointer_uri','Find filesystem pointer promotion adapter, excluding database tag promotion.','Path(pointer_uri), delegated promote_artifact_pointer and error translation.'),
(S,'StoragePaths.sync_checkpoint_to_durable','Find scratch-to-durable checkpoint copying, excluding reverse restore.','Scratch source and durable destination; copy then checksum.'),
(S,'StoragePaths.run_dir_scratch','Find scratch run path rather than durable path.','scratch(checkpoints_temp,run_id).'),
(S,'StoragePaths.run_dir_durable','Find durable run path rather than scratch path.','durable(checkpoints,run_id).'),
(S,'_verify_checksum','Find copied-file validation, excluding hashing implementation alone.','Checks destination existence, size equality, then digest equality.'),
(S,'_sha256','Find streaming digest calculation, excluding copy.','Reads binary1MiB chunks into hashlib.sha256.'),
(A,'_tmp_path','Find construction of temporary artifact directory name, excluding removal.','Appends TEMP_SUFFIX to final name.'),
(A,'_ensure_removed','Find removal of an existing path, excluding temporary-name construction.','Unlinks files or rmtree directories only when path exists.'),
(R,'_latest_version','Find newest-created version selection, excluding version-existence check.','Orders created_at DESC,id DESC LIMIT1.'),
(R,'_version_exists','Find existence predicate for one model version, excluding latest selection.','SELECT1 exact name/version LIMIT1.'),
(R,'ModelRegistry.list_versions','Find chronological version listing, excluding semantic sort.','created_at ASC,id ASC then extracts version.')],
'scope_exclusions':[
(S,'StoragePaths.sync_run_to_durable','Within whole-run sync, locate checksum verification after each copy.','Absent in this method; file/directory copies occur without _verify_checksum.'),
(S,'StoragePaths.sync_checkpoint_to_durable','Within checkpoint sync, identify required existence and integrity checks.','Source existence, disk space, copy, checksum; must include all.'),
(A,'is_complete','Does this predicate inspect metadata hash or only marker presence?','Only COMPLETE marker.exists; no digest or metadata validation.'),
(A,'_finalise','Does finalization overwrite an existing artifact directory?','No; existing final path raises ArtifactError before rename.'),
(A,'_augment_meta','Does environment metadata overwrite labels already provided?','No; git_commit/config_hash/pipeline_id inserted only when absent.'),
(A,'ArtifactMeta.from_dict','Does metadata reconstruction reject missing byte size?','No; unsupported/missing bytes becomes0.'),
(A,'create_artifact','Does producer failure leave the temporary directory untouched?','No; except removes temporary directory and re-raises.'),
(A,'create_artifact','Does this function update latest.txt automatically?','No pointer write in create_artifact; promote owns it.'),
(S,'_check_disk_space','Does this guard fail closed on stat/disk_usage OSError?','No; catches OSError/PermissionError and returns.'),
(S,'StoragePaths.sync_run_to_durable','Does absent scratch run raise FileNotFoundError here?','No; absent directory returns.'),
(S,'StoragePaths.sync_checkpoint_to_durable','Does absent scratch checkpoint silently skip sync here?','No; raises FileNotFoundError.'),
(R,'ModelRegistry.resolve','Does an empty parsed model name fall back to latest model?','No; empty name raises RegistryError.'),
(R,'ModelRegistry.promote','Does a blank stripped tag remove an existing tag?','No; empty tag raises RegistryError.'),
(R,'ModelRegistry.register','Does registration restrict explicit version format using _is_semver?','No; uses version or increment, only duplicate explicit check.'),
(R,'_increment_semver','Does automatic increment advance minor version?','No; adds1 to patch.'),
(R,'_is_semver','Does this classifier accept a v-prefixed selector?','No; exactly3 dot parts all isdigit.'),
(S,'StoragePaths.dataset_path','Does this method inspect dataset files for validity?','No; constructs parquet path from name/version.'),
(S,'generate_run_id','Is run identity only a timestamp with second precision?','No; prefix,timestamp,and uuid4 hex.'),
(A,'load_artifact_meta','Does loading metadata require COMPLETE marker?','No; only meta_path existence then parse.'),
(R,'promote_pointer_uri','Does this adapter translate any exception type into RegistryError?','No; catches ArtifactError specifically.')],
'corruption_version_identity':[
(S,'_verify_checksum','Locate rejection of a missing copied checkpoint destination.','FileNotFoundError before stat/hash.'),
(S,'_verify_checksum','Locate rejection of same-path-size mismatch before digest work.','source.stat size != destination.stat size raises IOError.'),
(S,'_verify_checksum','Locate rejection of equal-size corrupted copied content.','_sha256(source)!=_sha256(destination) raises IOError.'),
(S,'_sha256','Locate the byte-content digest algorithm and read chunk size.','hashlib.sha256 and handle.read(1<<20).'),
(R,'ModelRegistry.resolve','How is exact semantic-version identity bound to the model name?','SELECT uri WHERE name=? AND version=?.'),
(R,'ModelRegistry.resolve','How does tag resolution avoid joining another model with same version?','JOIN on name AND version; WHERE t.name and t.tag.'),
(R,'ModelRegistry.register','What prevents reuse of an explicit version for the same name?','_version_exists check raises RegistryError plus unique schema.'),
(R,'create_registry','Which database identity keys link model tags to models?','models UNIQUE(name,version),tags PK(name,tag),FK(name,version).'),
(R,'_latest_version','Is newest registration identified by semantic version magnitude?','No; created_at DESC,id DESC.'),
(R,'ModelRegistry.list_versions','Which tie-breaker establishes chronological order for equal timestamps?','id ASC after created_at ASC.'),
(A,'ArtifactMeta.from_dict','How are required metadata identity keys handled when absent?','Indexed required fields; catches KeyError into ArtifactError.'),
(A,'_augment_meta','Which environment identity labels are captured without overwriting producer labels?','NEXA_GIT_COMMIT,NEXA_CONFIG_HASH,NEXA_PIPELINE_ID with existing-label guards.'),
(A,'_finalise','What blocks replacing an already materialized artifact identity?','final_dir.exists then ArtifactError before rename.'),
(A,'promote','What readiness identity is checked before pointer publication?','Resolved artifact dir must have COMPLETE marker.'),
(A,'load_artifact_meta','Does loading verify metadata hash against actual payload bytes?','No; from_dict only reconstruction, no payload digest calculation.'),
(R,'ModelRegistry.register','Does registry insertion verify artifact URI content matches metadata?','No; serializes meta and inserts URI string.'),
(S,'StoragePaths.dataset_path','How does an explicit dataset version alter the durable filename?','name_v{version}.parquet when version truthy, otherwise name.parquet.'),
(S,'generate_run_id','What distinguishes separate attempts started in same timestamp second?','Independent uuid4().hex component.'),
(A,'ArtifactMeta.to_dict','Where does metadata serialization normalize inputs and labels container forms?','list(self.inputs),dict(self.labels),int(self.bytes).'),
(R,'ModelRegistry.promote','How is promoting an unregistered version prevented?','_version_exists check raises before tag upsert.')],
'ambiguous_bindings':[
(R,'promote','For core.registry module-level promote(name,version,tag), identify the delegated owner.','get_registry(db_path).promote, database ModelRegistry method.'),
(R,'promote_pointer_uri','For core.registry.promote_pointer_uri, identify which imported promote it calls.','Imported .artifacts.promote as promote_artifact_pointer.'),
(A,'promote','For core.artifacts.promote(pointer,artifact_path), identify the promoted object.','Filesystem pointer to completed artifact directory.'),
(R,'register','For module-level core.registry.register, identify the delegation rather than SQL body.','get_registry(db_path) then registry.register with version,tags.'),
(R,'resolve','For module-level core.registry.resolve, identify the delegation rather than SQL body.','get_registry(db_path) then registry.resolve(reference).'),
(R,'get_registry','For core.registry.get_registry, is the returned facade cached globally?','No; resolves path and constructs ModelRegistry each call.'),
(S,'get_storage','For core.storage.get_storage, is the returned path manager reconstructed each call?','No; initializes global _STORAGE only if None.'),
(R,'ModelRegistry.__init__','Which constructor initializes the registry schema for its resolved database path?','ModelRegistry.__init__ calls create_registry(self.db_path).'),
(S,'StoragePaths.__init__','Which constructor selects scratch,durable,shared roots and creates their subdirectories?','StoragePaths.__init__ uses _resolve_root and _ensure_directories.'),
(A,'ArtifactMeta.from_dict','For ArtifactMeta.from_dict, distinguish the classmethod from load_artifact_meta.','from_dict reconstructs mapping; load reads file and delegates.'),
(S,'_copy_file_with_retry','Which file-copy helper delegates retries to retry_call?','Nested _copy uses shutil.copy2 and _COPY_POLICY.'),
(S,'_copy_directory_with_retry','Which directory-copy helper uses temporary sibling before destination replacement?','Nested _copy_dir creates .tmp_name,copytree,removes existing dest,renames.'),
(R,'_connect','Which connection helper enables foreign keys for each SQLite connection?','sqlite3.connect,row_factory,PRAGMA foreign_keys=ON.'),
(R,'create_registry','Which schema initialization enables WAL rather than per-connection foreign keys alone?','create_registry executes PRAGMA journal_mode=WAL and schema.'),
(A,'_fsync_path','Which fsync helper descends directory children recursively?','Directory branch recurses then opens directory/fsyncs; file branch opens rb.'),
(A,'_write_meta','Which helper serializes metadata and then delegates filesystem synchronization?','_write_meta calls meta.to_dict,json.dumps,write_text,_fsync_path.'),
(S,'_resolve_root','Which root resolver gives explicit argument priority over environment?','if value is not None return Path(value),else getenv fallback.'),
(A,'_tmp_path','Which temporary-path helper appends .tmp to name rather than pointer suffix replacement?','Artifact temp uses with_name(final.name+TEMP_SUFFIX).'),
(A,'promote','Where is pointer temporary filename made with with_suffix?','promote uses pointer.with_suffix(pointer.suffix+TEMP_SUFFIX).'),
(R,'_utcnow','Which UTC timestamp helper belongs to registry and removes microseconds?','core.registry._utcnow uses timezone.utc replace(microsecond=0),Z suffix.')]
}
records=[]
for cat,rows in groups.items():
 assert len(rows)==20,(cat,len(rows))
 for p,n,q,f in rows:
  records.append(dict(id=f'adv-{len(records)+1:03d}',category=cat,split='adversarial',repo=REPO,sha=SHA,question=f'In {p}, for {n}, {q}',required_facets=[f],gold=[anchor(p,n)],acceptable_alternatives='Any same-snapshot code passage that explicitly establishes every requested facet within the named operation scope; enclosing context allowed only when necessary to resolve binding.',proof_expectation='Source-only behavior or test-coverage inspection, never runtime/production proof. For proof questions, distinguish exercised assertions from unsupported claims.',passage_rubric='Every returned passage must directly establish a requested facet or necessary import/call binding; opposite operation, unrelated test, metadata-only similarity, and unrequested modules are irrelevant. Complete all requested facets or abstain with precise unresolved facets.',expected_mode='source_inspection',review_status='author_pending'))
# Independent author review corrections; prior draft retained by reviewer.
for idx, additions in {21:[(A,'is_complete')],67:[(R,'create_registry'),(R,'_version_exists')],74:[(A,'is_complete')],75:[(A,'ArtifactMeta.from_dict')],89:[(S,'StoragePaths._ensure_directories'),(S,'_resolve_root')],90:[(A,'load_artifact_meta')]}.items():
    records[idx-1]['gold'].extend(anchor(p,n) for p,n in additions)
# The imported artifact promotion alias is necessary to disambiguate the binding.
bind=anchor(R,'promote_pointer_uri');bind.update(symbol='module import binding',start_line=16,end_line=17)
records[81]['gold'].append(bind)
records[40]['expected_mode']='insufficient_evidence'
records[40]['corrective_context']=records[40]['gold']
records[40]['gold']=[]
for i,r in enumerate(records,1):
    insufficient=i<=20 or i==41
    if i<=20:
        r['corrective_context']=r['gold'];r['gold']=[]
    r['expected']={'intent':'explicit_proof' if i<=20 else 'source_lookup', 'status_class':'insufficient_evidence' if insufficient else 'source_supported', 'primary_result_required':not insufficient,'abstention_required':insufficient}
    r['expected_mode']=r['expected']['status_class']
    r['passage_rubric']+=' The actual question controls acceptance; exemplar incidental implementation details cannot disqualify a source-verified alternative meeting all requested constraints. Negative proof must remain insufficient; cited test bodies are corrective context only.'
out=BASE/'draft'/'adversarial.jsonl';out.write_text(''.join(json.dumps(r,sort_keys=True)+'\n' for r in records))
(BASE/'review'/'adversarial-sources.json').write_text(json.dumps(dict(repo=REPO,sha=SHA,files=[dict(path=p,blob_sha=anchor(p, next(n.name for n in ast.parse(sources[p]).body if isinstance(n,(ast.ClassDef,ast.FunctionDef))))['blob_sha'],text=sources[p]) for p in paths]),indent=2))
print(dict(count=len(records),sha256=hashlib.sha256(out.read_bytes()).hexdigest(),path=str(out)))
