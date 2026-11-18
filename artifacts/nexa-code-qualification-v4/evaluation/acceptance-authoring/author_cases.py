"""Independent handwritten qualification cases. No retrieval client or endpoint use.
Questions/semantics below are authored after reading committed target source.
The serializer supplies identities and deterministic stratification only.
"""
from pathlib import Path
import json, hashlib, collections
ROOT=Path(__file__).resolve().parent.parent
SNAP=json.loads((ROOT/'provenance/sources.json').read_text())
ALIASES={
'evalinit':'nexa_evals/__init__.py','retry':'nexa_compute/core/retry.py','breaker':'nexa_compute/core/circuit_breaker.py','classify':'nexa_compute/core/classification_metrics.py','paths':'nexa_compute/core/paths.py','dedup':'nexa_compute/data/qa/dedup.py','drift':'nexa_compute/data/qa/drift.py','schema':'nexa_compute/data/qa/schema.py','version':'nexa_compute/data/versioning.py','aggregate':'nexa_evals/core/aggregate.py','compare':'nexa_evals/core/compare.py','metrics':'nexa_evals/core/metrics.py','protocol':'nexa_evals/core/protocol.py','evidence':'nexa_evals/core/evidence.py','caps':'nexa_inference/serving/capabilities.py','sampling':'nexa_data/core/datasets/sampling.py','label':'nexa_data/filters/basic.py','trust':'nexa_compute/security/hf_remote_code.py','alerts':'nexa_compute/monitoring/alerts.py','cost':'nexa_compute/monitoring/cost_alerts.py','lineage':'nexa_compute/data/lineage.py','manifest':'nexa_compute/core/manifests.py','time':'nexa_compute/core/time.py','timeout':'nexa_compute/core/timeout.py','text':'nexa_data/distill/utils/texttools.py','filters':'nexa_data/distill/utils/filters.py','gate':'nexa_data/distill/sample_gate.py','tcore':'tests/core/test_core_units.py','tdata':'tests/data/test_data_units.py','tproto':'tests/evals/test_protocol_core.py','tboot':'tests/evals/test_bootstrap_estimators.py','tevals':'tests/evals/test_evals_core.py','tinfer':'tests/inference/test_inference_features.py','tsecurity':'tests/security/test_priority_security_controls.py'}
FILES={f['path']:f for f in SNAP['files']}
CASES=[]
def add(category,question,refs,semantics,*,status='source_supported',intent=None,forbid='',proof=None):
    CASES.append(dict(category=category,question=question,refs=refs,semantics=semantics,status=status,intent=intent,forbid=forbid,proof=proof))
# Category 1: precise symbol, library, field, and operation lookup.
C='symbol_lookup'
add(C,'Where is RetryPolicy declared, including its attempt limit and the validation performed when it is created?','retry:33-54','Dataclass fields max_attempts/base_delay/max_delay/jitter and __post_init__ validation must be visible.')
add(C,'Find the helper that extracts a numeric retry_after attribute from an exception.','retry:91-100','Attribute lookup, accepted int/float/string types, float conversion, and None for unusable values identify this helper.')
add(C,'I need the direct async retry entry point, not its decorator factory. Where is it?','retry:135-166','async_retry_call awaits the callable and implements the retry loop.')
add(C,'Which retry module function calculates exponential delay and jitter?','retry:66-74','_compute_delay caps exponential base delay, applies optional retry_after and random jitter.')
add(C,'Locate the error type that retains both the exhausted retry count and original exception.','retry:57-63','RetryError stores last_exception and attempts; a generic RuntimeError is insufficient.')
add(C,'Show the public state property of the circuit breaker.','breaker:64-66','CircuitBreaker.state returns the internal state string.')
add(C,'Where are the circuit breaker failure threshold, recovery timeout, and half-open trial count configured?','breaker:13-27','CircuitBreaker dataclass fields and initialization establish these options.')
add(C,'Which classification-metric helper uses sklearn precision_score with macro averaging?','classify:18-21','precision uses argmax predictions and average="macro", zero_division=0.')
add(C,'Locate the classification AUROC helper and its binary versus multiclass branch.','classify:36-41','auroc softmaxes outputs, selects column 1 for two classes, and uses multi_class="ovo" otherwise.')
add(C,'Where is root discovery based on finding pyproject.toml implemented?','paths:6-11','project_root resolves the input path and searches it and its ancestors.')
add(C,'Find the DeduplicationReport fields, especially the representation of duplicate row identities.','dedup:14-20','Fields total_records, duplicates_removed, duplicates: Sequence[int] are required.')
add(C,'Which QA result type carries drift metric, threshold, score, flagged, and details?','drift:14-22','DriftReport contains all five named fields.')
add(C,'Where does SchemaCheckResult turn validation messages into a printable report?','schema:17-25','report joins messages with a newline; result fields contextualize the method.')
add(C,'Find the JSONL schema-validation entry point that accepts required_fields and minimum_rows.','schema:52-73','validate_jsonl_file parses object records and delegates collection checks.')
add(C,'Which dataset-version field records the predecessor version?','version:18-28','DatasetVersion.parent_version is Optional[str], default None; parent in commit is related context.')
add(C,'Locate the CAS helper that splits a digest into a two-character shard directory and remaining filename.','version:124-126','DataVersionControl._get_blob_path returns blob_store / digest[:2] / digest[2:].')
add(C,'Where is the Estimate result schema for protocol aggregation defined?','aggregate:15-24','Estimate records value, denominator, excluded, unresolved, statistical_unit, uncertainty, and status.')
add(C,'Find the comparison request type containing required_population, required_protocol, required_metrics, and paired.','compare:11-18','ComparisonSpec declares these requirements and metadata.')
add(C,'Which protocol metric declaration supplies the default denominator and invalid-value policy?','metrics:12-23','MetricDefinition has denominator="eligible", invalid_policy="exclude_and_report".')
add(C,'Show the ScientificScorer protocol method and its input and output types.','metrics:26-29','assess accepts LockedProtocol and EvidenceBundle and returns Sequence[MeasurementRecord].')
add(C,'Locate ProtocolMetricRegistry.get, the lookup that returns a declared metric rather than executing a callable.','metrics:59-76','ProtocolMetricRegistry.get indexes MetricDefinition entries by name; callable compute is not the requested operation.')
add(C,'Which evaluation protocol object contains references and acceptance criteria?','protocol:15-26','Protocol dataclass includes references and acceptance mappings.')
add(C,'Find the constructor that converts a mapping into a Protocol object.','protocol:74-86','protocol_from_mapping normalizes mappings, tuples, inputs and version/code identity.')
add(C,'Where is the external-payload reference type that stores URI, digest, byte count and schema?','evidence:18-24','PayloadRef declares uri/digest/bytes/schema plus metadata.')
add(C,'Find the observation record fields used to identify a provider revision and evaluation protocol.','evidence:27-36','ObservationRecord.provider_revision and protocol_id appear alongside observation/trial/attempt/status.')
add(C,'Which evidence helper appends validated observation or measurement records as JSON lines?','evidence:100-110','append_jsonl validates each record, appends canonical JSON, flushes and returns digest of this batch.')
add(C,'Where are the permitted inference task and backend names declared?','caps:13-14','TaskKind and BackendKind Literal aliases list task and backend values.')
add(C,'Find the serving manifest field for generation-specific keyword arguments.','caps:17-33','ModelCapabilities.generation_kwargs is a per-instance dict; architecture_kwargs is a distinct field.')
add(C,'Locate the function that emits a sorted, indented JSON capability manifest.','caps:119-120','dump_capabilities serializes model_dump(mode="json") with indent=2 and sort_keys=True.')
add(C,'Where is checkpoint task inference implemented for a missing explicit task?','caps:106-116','_infer_task checks task/problem_type then output_dim and defaults to embedding.')
add(C,'Which sampler API records that the trainer has actually consumed batches?','sampling:56-59','ResumableBatchSampler.commit advances next_batch under monotone bounded validation; iterator alone does not commit.')
add(C,'Find the saved map-sampler schema marker and all the state fields persisted with it.','sampling:61-73','state_dict emits schema nexa.map_sampler.v1, identity/layout, seed/shuffle, epoch/next_batch.')
add(C,'Show the evaluation sampler that assigns rows by rank stride without padding.','sampling:96-106','EvaluationSampler builds range(rank,len(dataset),world_size).')
add(C,'Where is the data filter that yields only records whose label belongs to an allowed set?','label:8-11','filter_by_label preserves feature/label tuples for allowed labels.')
add(C,'Find the helper controlling trust of Hugging Face remote model code.','trust:8-17','should_trust_remote_code checks exact membership in a comma-separated environment allowlist.')
add(C,'Where are the supported alert severity strings defined?','alerts:19-23','AlertSeverity defines INFO, WARNING, ERROR, CRITICAL.')
add(C,'Which alert backend sends a requests.post webhook, with a retry policy?','alerts:54-99','SlackBackend constructs Slack attachments and calls retry_call(requests.post,...).')
add(C,'Locate the global alert-manager convenience accessor.','alerts:145-150','get_alert_manager returns _ALERT_MANAGER; send_alert forwards separately.')
add(C,'Which budget configuration field defaults the warning threshold to eighty percent?','cost:14-18','BudgetConfig.alert_threshold_percent defaults to 80.0.')
add(C,'Where does CostMonitor accumulate a project charge before checking its budget?','cost:33-39','track_cost initializes missing spend, adds amount, calls _check_budget.')
add(C,'Find the lineage edge record and its direction fields.','lineage:21-25','LineageEdge has source, target, type; node metadata is a different record.')
add(C,'Which LineageGraph method recursively finds consumers of a node?','lineage:61-78','get_downstream follows edges whose source equals current, returning target IDs.')
add(C,'Locate the run-manifest fields for dataset identity, code revision, and shard list.','manifest:13-30','RunManifest.dataset_version, monorepo_commit and shard_list are required anchors.')
add(C,'Where is the UTC timestamp helper implemented?','time:1-9','utc_timestamp returns dt.datetime.utcnow().isoformat(timespec="seconds") + "Z".')
add(C,'Find the blocking-section timeout context manager and its custom exception.','timeout:11-39','ExecutionTimeoutError and execution_timeout with signal and fallback branches.')
add(C,'Which text helper collapses arbitrary whitespace into single spaces and trims the ends?','text:19-22','normalize_whitespace uses re.sub(r"\\s+", " ", text).strip().')
add(C,'Locate the constant used to estimate token count when tiktoken is unavailable.','text:15-16 text:25-38','TOKEN_FALLBACK_DIVISOR=4 is used by estimate_token_count fallback.')
add(C,'Where are the configurable minimum character and token lengths for teacher-output filtering?','filters:32-40','FilterConfig defaults min_char_length=120, min_token_length=80.')
add(C,'Show SampleGate.filter_sample, including the returned acceptance boolean and rejection reason.','gate:56-110','filter_sample returns (bool,str) and validates judge responses/safety before acceptance.')
add(C,'Which FilterStats property computes accepted samples as a fraction of total samples?','gate:20-38','acceptance_rate handles zero total and returns accepted/total; rejection_rate is complementary.')
# Category 2: natural behavior and operator distinctions.
C='behavior'
add(C,'An exception matches both retry_exceptions and give_up_exceptions. Which rule wins?','retry:77-88','give_up_exceptions is checked first and prevents retry; non_retry_exceptions also vetoes retry.')
add(C,'A server asks us to wait longer than max_delay. Does retry_after stay capped at max_delay?','retry:66-74','Exponential delay is capped before max(delay,retry_after); retry_after can exceed max_delay and jitter follows.')
add(C,'When async work is cancelled inside the retry loop, is cancellation wrapped as RetryError?','retry:135-166','asyncio.CancelledError is re-raised before generic exception handling; cancellation is not wrapped or retried.')
add(C,'Does a retry circuit breaker recheck before_call on every attempt or once per direct call?','retry:103-132','before_call occurs outside while, once; success/failure hooks occur inside attempts.')
add(C,'If I set max_delay below base_delay, does policy creation reject my configuration?','retry:46-54','max_delay is raised to base_delay; invalid attempts/base delay/jitter raise ValueError.')
add(C,'What happens when all retries fail: do I receive the last exception directly?','retry:57-63 retry:124-132','retry_call raises RetryError chained from original exception; object retains exception and attempt count.')
add(C,'After a half-open circuit trial fails, does it wait for the normal failure threshold?','breaker:48-62','half_open failure trips immediately; _trip resets timestamp/counts and opens.')
add(C,'Once recovery_timeout elapses, what limits the number of half-open trial calls?','breaker:29-40','before_call transitions open to half_open, resets trials, rejects at half_open_max_calls then increments.')
add(C,'What state and counters does a successful dependency call restore in CircuitBreaker?','breaker:42-46','on_success zeroes failure_count and half_open_attempts and sets closed.')
add(C,'How does binary AUROC select its scores, compared with multiclass AUROC?','classify:36-41','Binary uses softmax column 1; multiclass passes full probabilities with ovo.')
add(C,'Is classification RMSE computed from argmax class predictions?','classify:44-47','rmse squeezes detached raw outputs and targets into numpy and square-roots sklearn MSE; it does not argmax.')
add(C,'If I register an existing name in the legacy classification registry, is it rejected or replaced?','classify:50-70','register directly assigns _metrics[name], replacing existing names; do not confuse protocol registry duplicate guards.')
add(C,'When a repository marker cannot be found, does project_root quietly use the current directory?','paths:6-11','It raises FileNotFoundError after resolving and exhausting ancestors.')
add(C,'Does minhash_deduplicate actually compare signatures or use its threshold today?','dedup:23-37','Current implementation counts the iterable and reports zero duplicates; key_fn and threshold unused.')
add(C,'Can compute_drift currently flag a shifted distribution?','drift:25-46','It ignores both distributions, returns score=0.0 and flagged=False, preserves requested metric and threshold.')
add(C,'How are blank JSONL lines handled, and are syntax errors reported with physical line numbers?','schema:52-73','Blank lines are skipped; enumerate counts physical lines and invalid JSON returns an immediate failing result.')
add(C,'Does a record with a required key whose value is None count as missing?','schema:28-49','_require_fields checks membership only, not value type or nullness.')
add(C,'If several rows miss required fields, does collection validation stop at the first bad row?','schema:33-49','It accumulates one message per deficient row, checks minimum_rows afterward, then passed=not messages.')
add(C,'Do dataset version hashes incorporate metadata and parent identity, or just file bytes?','version:53-68','Version payload includes name, file digest map, metadata or {}, and parent; sorted JSON is hashed.')
add(C,'Does dataset checkout clear unrelated existing files from its target directory?','version:86-100','It creates directories and copy2s declared files; it performs no target cleanup.')
add(C,'How does the CAS writer avoid copying a blob that is already present?','version:102-122','It hashes content first, tests blob_path.exists, and only stages/copies/renames absent blobs.')
add(C,'What does aggregation return when every selected measurement is invalid or nonfinite?','aggregate:35-44','Estimate value=None, denominator=0, excluded=len(selected), unresolved count and status insufficient_evidence.')
add(C,'Does the aggregate denominator count bootstrap groups or individual valid records?','aggregate:46-60 aggregate:95-103','Sampling units may be groups/pairs, but returned denominator is len(valid), individual records.')
add(C,'How are absent weights treated for weighted_mean and rate, and what happens if the total weight is zero?','aggregate:62-79','Missing weight becomes 1.0; total zero raises ValueError; weighted values divided by total.')
add(C,'Can two sealed evaluation results be compared without declaring population and protocol requirements?','compare:29-53','Missing required_protocol and required_population add reasons and make comparison incompatible, regardless of sealing.')
add(C,'If there is only one comparison result, which status is returned?','compare:29-34','Immediate insufficient_evidence with at least-two-results reason, before other compatibility checks.')
add(C,'Does a paired comparison infer its pairing key from observation IDs?','compare:35-40','paired requires truthy metadata pairing_key; absence appends incompatibility reason.')
add(C,'What is the difference between replacing a callable metric and registering one in nexa_evals?','classify:61-62 metrics:41-44','Legacy classification register overwrites; nexa_evals MetricRegistry raises ValueError for duplicate name.')
add(C,'What material is hidden from acquisition adapters by LockedProtocol.acquisition_view?','protocol:59-71','It builds visible Protocol omitting references and acceptance while preserving original protocol_id and other listed fields.')
add(C,'Does obtaining a Protocol identity validate unique trial IDs and metric names?','protocol:28-48','identity invokes validate before canonical asdict hash; validate rejects empty/nonunique trial IDs and metric names.')
add(C,'Can a valid MeasurementRecord contain NaN, or a negative observation weight?','evidence:58-64','Valid value must be finite and not None; supplied weight must be finite and non-negative.')
add(C,'Does EvidenceBundle validation permit measurements naming an observation that is not in the bundle?','evidence:74-88','No: records validated, known IDs collected, unknown measurement observation raises ValueError.')
add(C,'Does append_jsonl return the digest of the entire existing file or only the newly appended records?','evidence:100-110','Rows contains only records from this invocation; return _digest(rows), not a read/hash of file contents.')
add(C,'When config and checkpoint files both exist, which capability source wins?','caps:43-68','Existing config handled first, validated and returned before checkpoint metadata branch.')
add(C,'If checkpoint metadata loading fails, what does the metadata helper return?','caps:92-103','It catches Exception and returns {}; non-dict payload also becomes {}. Do not claim error propagation.')
add(C,'With only a model reference and no files, what task/backend does capability loading choose?','caps:86-89','Reference creates generation task and vllm backend; no arguments raises ValueError.')
add(C,'For task inference, how does output_dim=1 differ from output_dim=2?','caps:106-116','Without recognized explicit task, integer 1 -> regression; other ints -> classification; no integer -> embedding.')
add(C,'Does merely iterating the resumable sampler advance its committed cursor?','sampling:40-59','Iterator yields from next_batch without assignment; commit explicitly updates next_batch.')
add(C,'What does setting the same epoch do compared with switching epochs?','sampling:50-54','Invalid epochs rejected; changed epoch sets epoch and next_batch=0; unchanged leaves cursor.')
add(C,'Are incomplete global batches padded or omitted by ResumableBatchSampler?','sampling:33-48','total_batches is floor size/(batch_size*world_size); iteration yields only those full global batches.')
add(C,'May exact native recovery use a DataLoader with two worker processes?','sampling:109-121','num_workers !=0 raises ValueError; constructed loader forces zero workers.')
add(C,'Does the trusted-remote-code allowlist support wildcard model families?','trust:8-17','Comma-separated stripped exact model IDs; wildcard unsupported and membership literal.')
add(C,'If one alert backend raises, does AlertManager stop dispatching to subsequent backends?','alerts:126-142','Each backend.send is inside its own try/except; error logged and loop continues.')
add(C,'Do Slack alerts fail their caller when the retry helper exhausts attempts?','alerts:90-99','SlackBackend.send catches Exception and logs failed_to_send_slack_alert; no rethrow.')
add(C,'When spending reaches exactly one hundred percent, is a warning or critical alert used?','cost:41-60','percent >=100 selects CRITICAL; threshold warning is elif.')
add(C,'Does registering an already present lineage node update its name or metadata?','lineage:35-37','add_node only creates absent IDs; existing node stays as-is.')
add(C,'Which statuses set a RunManifest end timestamp, and do supplied metrics replace the whole dictionary?','manifest:47-53','completed/failed/cancelled set end; truthy metrics update existing dict rather than replace.')
add(C,'On a platform without SIGALRM, can execution_timeout interrupt a blocked call immediately?','timeout:34-39','Fallback measures elapsed only after yield returns; raises afterward, cannot preempt block.')
add(C,'When text chunk overlap is as large as the chunk, is there a guard against a zero stride?','text:59-74','Both character and token branch clamp stride with max(1,...), progressing even if overlap>=chunk.')
add(C,'If no samples were filtered, what acceptance and rejection fractions does FilterStats report?','gate:20-38','acceptance_rate=0.0 when total=0; rejection_rate=1.0-acceptance_rate yields 1.0.')
# Category 3: test-source discovery. These ask for test code, never infer runtime proof.
C='test_discovery'
add(C,'Which test rejects a retry policy with max_attempts set to zero?','tcore:76-78','TestRetryPolicy.test_invalid_max_attempts invokes RetryPolicy(max_attempts=0) under raises(ValueError).')
add(C,'Find the regression test showing a max_delay smaller than base_delay is normalized upward.','tcore:88-90','TestRetryPolicy.test_max_delay_clamped_to_base asserts equality after constructing reversed delay limits.')
add(C,'Where is a flaky synchronous function tested to succeed on its third retry attempt?','tcore:101-113','TestRetryCall.test_retries_on_exception increments a counter and asserts ok and counter=3.')
add(C,'Locate the retry test that inspects attempts and last_exception after exhaustion.','tcore:115-123','TestRetryCall.test_retry_exhausted_raises_retry_error asserts two attempts and ValueError retained.')
add(C,'Which test ensures an exception outside retry_exceptions is attempted only once?','tcore:125-136','A KeyError callable is used with retry_exceptions=(ValueError,), and count asserted 1.')
add(C,'Find the test checking that retry callbacks run for attempts one and two but not after final failure.','tcore:138-151','on_retry appends attempts and expected events is [1,2] for max_attempts=3.')
add(C,'Show the test asserting circuit-breaker hooks for a successful first retry_call attempt.','tcore:153-159','MagicMock before_call/on_success once; on_failure not called. This only covers success hooks.')
add(C,'Where is give_up_exceptions exercised with a RuntimeError and a five-attempt budget?','tcore:161-176','Configured RuntimeError give-up, always raises, count exactly one despite max_attempts=5.')
add(C,'Which test checks that the synchronous retry decorator returns its wrapped function result?','tcore:180-186','Decorated fn returns 99 and assertion checks fn()==99.')
add(C,'Find the async retry test that eventually returns async_ok after an initial ValueError.','tcore:214-231','Async flaky callable fails once, patched asyncio.sleep, async_retry_call returns async_ok.')
add(C,'Where are retry delays asserted to grow as one, two, and four seconds with jitter disabled?','tcore:243-248','TestMakeLinearizedDelays.test_delays_grow_exponentially_without_jitter uses max_delay=100 and jitter=0.')
add(C,'Find the test for rejecting a zero circuit-breaker failure threshold.','tcore:316-318','CircuitBreaker(failure_threshold=0) must raise ValueError with failure_threshold message.')
add(C,'Which test opens the circuit after three consecutive failures?','tcore:324-328','CircuitBreaker threshold=3 receives three on_failure calls, state asserted open.')
add(C,'Show the test that rejects an immediate call while the circuit remains open.','tcore:330-334','Recovery timeout 9999, threshold one failure, before_call raises CircuitBreakerOpenError.')
add(C,'Locate the test for reopening a circuit after a failed half-open trial.','tcore:352-358','Zero recovery timeout allows trial, on_failure then state open.')
add(C,'Which test checks that success clears accumulated circuit-breaker failure count?','tcore:360-366','Two failures, success, another failure with threshold three leaves closed.')
add(C,'Find the half-open trial-budget test that rejects a second before_call.','tcore:368-374','half_open_max_calls=1, first trial uses slot, second raises matching trial limit.')
add(C,'Which test checks the SHA256 helper against hashlib using bytes for hello?','tcore:411-417','TestSha256.test_known_hash compares _sha256 on b"hello" with independent hashlib digest.')
add(C,'Where is an empty file used to test SHA256?','tcore:419-424','TestSha256.test_empty_file writes b"" and compares hashlib.sha256(b"").hexdigest().')
add(C,'Find the checksum test for same-size files with different bytes.','tcore:449-455','aaa and bbb yield IOError checksum mismatch, distinct from size mismatch.')
add(C,'Show the test that verifies a file copy preserves all 256 byte values.','tcore:466-472','bytes(range(256)) copied and exact dst bytes asserted.')
add(C,'Where is nested directory copying tested with a subdirectory and nested.txt?','tcore:486-494','TestCopyDirectoryWithRetry.test_copies_nested_structure checks sub/nested.txt content.')
add(C,'Which test demonstrates replacement of an existing directory destination rather than merging stale files?','tcore:496-505','New.txt source replaces old.txt target and old file absence asserted.')
add(C,'Find the local dataset-version commit/checkout roundtrip test using hello nexa.','tdata:172-184','DataVersionControl commit then checkout restores exact data.txt content.')
add(C,'Which test checks that a new dataset version exposes a 64-character hash and a file map?','tdata:187-198','Returned DatasetVersion name ds, version string length64, file.txt in files.')
add(C,'Locate the test for identical file content receiving the same CAS blob hash across dataset names.','tdata:201-220','ds and ds2 refer to identical-content f.txt; equal file hashes and sharded blob exists.')
add(C,'Find the test asserting different file contents yield different dataset blob digests.','tdata:223-236','content A/B committed separately; v1.files[f.txt] != v2.files[f.txt].')
add(C,'Where is absence of a temporary CAS file checked after a successful commit?','tdata:239-254','Checks sharded blob exists and blob_path.with_suffix(.tmp) absent; this is a postcondition test.')
add(C,'Which test covers checkout of a nonexistent dataset version?','tdata:257-261','ValueError matching not found for hash of sixty-four a characters.')
add(C,'Show the dataset-version metadata persistence test.','tdata:264-280','Commit metadata author pytest, reload meta JSON, assert stored author.')
add(C,'Find the parametrized test that rejects fractional, nonfinite, negative, and out-of-range class labels.','tdata:283-287','Parametrization includes 1.75, nan, inf, -1, float(2**63), uint64(2**63); ValueError class labels.')
add(C,'Which test preserves exact integer class identities represented by float or uint64 arrays?','tdata:290-293','Two parameter arrays, labels.tolist() equality with loaded labels.')
add(C,'Locate the protocol identity test that changes the claim while keeping the other content.','tproto:16-19','Repeated identity stable; otherwise same Protocol with claim other has different identity.')
add(C,'Which test rejects duplicate observation records and a measurement referencing a missing observation?','tproto:22-29','EvidenceBundle duplicate validation and unknown observation branch both exercised; also NaN measurement.')
add(C,'Find the test retaining unresolved measurement counts during aggregation.','tproto:41-50','One valid score plus unknown None gives value1, unresolved1; comparison incompatible.')
add(C,'Which bootstrap test balances a hundred common-group measurements against one rare-group measurement?','tboot:10-17','macro_mean with statistical_unit group and seed7 produces point5, lower0, upper10.')
add(C,'Locate the bootstrap test that independently reconstructs the weighted-rate sampling distribution.','tboot:20-30','Manual random.Random(17) hit simulation checks point50/59 and upper quantile.')
add(C,'Show the paired-difference bootstrap regression test with baseline offsets of zero and one hundred.','tboot:33-40','Group arm offsets a3/b0 imply constant difference3, lower and upper3.')
add(C,'Where are zero-weight bootstrap units tested for rate and weighted_mean across both sampling units?','tboot:43-48','Two parametrizations and result(value,lower,upper)==(2,2,2).')
add(C,'Find the test that combines callable metric computation and duplicate registration rejection.','tevals:45-50','double computes4 from2; duplicate raises ValueError already registered.')
add(C,'Which test checks available metric names appear in an unknown-metric error?','tevals:52-55','Registry a, compute missing raises KeyError matching Available: a.')
add(C,'Show the rubric test covering both higher-is-better accuracy and lower-is-better RMSE.','tevals:28-34','accuracy .95 vs .9 passes; rmse .3 vs .2 direction min fails.')
add(C,'Where is missing metric judgment tested as an explicit false verdict?','tevals:36-37','judge_metrics empty data with accuracy rubric yields accuracy False.')
add(C,'Find the test that rejects an invalid rubric direction called sideways.','tevals:39-41','Rubric direction sideways raises ValueError matching direction.')
add(C,'Which test checks evaluation run ID uniqueness within the same second?','tevals:68-72','Generates25 IDs in set and asserts25 plus unit_project_eval_ prefix.')
add(C,'Locate the spectral inference test checking both LRU capacity eviction and TTL expiry.','tinfer:58-65','EmbeddingCache capacity1, ttl .01; a evicted by b, b expires after .02 sleep.')
add(C,'Which test limits reranking to QTOF metadata and a retention-time tolerance?','tinfer:43-55','Two results, rt_tolerance .05, query1.01 and QTOF filter; single QTOF result asserted.')
add(C,'Find the snapshot test that verifies nested vectors/data.bin bytes.','tinfer:92-100','Creates source/vectors/data.bin b"nexa", snapshots then asserts bytes and path existence.')
add(C,'Where is missing Hugging Face trust configuration tested to deny remote code?','tsecurity:106-109','Deletes NEXA_TRUSTED_REMOTE_CODE_MODELS; owner/model returns False.')
add(C,'Show the trust allowlist regression test rejecting a model ID that merely extends an allowed ID.','tsecurity:112-116','trusted/model accepted, trusted/model-extra rejected after exact allowlist environment setup.')
# Category 4: multiple required clauses, distinguished from extra loosely related passages.
C='multi_context'
add(C,'Show both the retry policy validation and the calculation that consumes its delay and jitter settings.','retry:33-54 retry:66-74','Need policy defaults/validation AND _compute_delay exponential cap, retry_after, jitter; either alone is incomplete.')
add(C,'I need the retry exception-selection rule and the synchronous loop branch that uses it to stop.','retry:77-88 retry:124-132','Need give-up/nonretry/type/custom predicate checks AND exhaustion/_should_retry RetryError stop branch.')
add(C,'Connect extraction of retry_after from exceptions to its use by retry_call when respect_retry_after is enabled.','retry:91-100 retry:124-132','Need numeric attribute conversion AND conditional extraction passed into delay computation.')
add(C,'Show where a successful retried call notifies the circuit breaker and what that success hook does to breaker state.','retry:119-123 breaker:42-46','Need retry_call on_success invocation AND reset of breaker failures/trials/state.')
add(C,'Find the breaker admission check and the internal operation that records a fresh open-circuit timestamp.','breaker:29-40 breaker:58-62','Need recovery_timeout logic in before_call AND _trip state/time/counter mutations.')
add(C,'Show the comparison between ordinary failure accumulation and half-open failure handling, plus the configured threshold.','breaker:14-27 breaker:48-62','Need dataclass threshold/default state AND on_failure half-open immediate trip vs normal counted threshold.')
add(C,'Give me classification precision and recall implementations so I can compare their averaging and zero-division handling.','classify:18-27','Need both precision_score and recall_score, each macro/zero_division0 and argmax conversion.')
add(C,'Find the classification registry default name table and the public compute_metrics forwarding entry point.','classify:50-70 classify:76-80','Need defaults name->callable table plus compute name check/invocation AND compute_metrics DEFAULT_REGISTRY delegation.')
add(C,'Show both QA placeholder reports so I can tell deduplication counts from drift flags.','dedup:14-37 drift:14-46','Need DeduplicationReport and zero-duplicate stub AND DriftReport zero-score/unflagged stub; no real MinHash or KL claim.')
add(C,'Trace JSONL schema validation from parsing object lines through checking required fields and minimum row count.','schema:28-49 schema:52-73','Need parser skip/error/object handling AND required-field/minimum-row collection validation.')
add(C,'Where is a schema failure represented, and how is its human-readable message string assembled?','schema:17-25 schema:41-49','Need result passed/messages and report newline join AND accumulation of deficient-row/minimum_rows messages.')
add(C,'Show the dataset commit version-hash payload and the saved metadata fields, especially how parent lineage is represented in each.','version:61-84 version:128-143','Need hash payload parent key and DatasetVersion.parent_version assignment AND JSON parent_version field on save.')
add(C,'Trace a dataset file from content hashing through its sharded blob path to the final rename.','version:102-126','Need binary8192 SHA256 loop, digest path helper, exists check, temp copy and rename.')
add(C,'Show metadata loading and checkout together, so I can see how named version files are restored.','version:86-100 version:145-161','Need JSON path/reconstruction/missing version error AND checkout rel_path->blob copy into target.')
add(C,'Find the DatasetVersion schema and the code that populates author and UTC creation time during commit.','version:18-28 version:70-84','Need version fields AND created_at timezone timestamp, created_by USER/unknown, parent assignment.')
add(C,'Show aggregation filtering and result accounting for valid, excluded, and unresolved measurements.','aggregate:35-44 aggregate:95-103','Need selected/finite-valid/unavailable-unknown filtering, empty outcome AND final denominator/excluded/unresolved mapping.')
add(C,'I need group-level macro averaging and the bootstrap population construction, together.','aggregate:46-60 aggregate:62-94','Need grouping units by group/observation, macro_mean of group means AND seeded unit-resampling uncertainty logic.')
add(C,'Trace paired_difference ordering, point estimation, and bootstrap resampling units.','aggregate:52-64 aggregate:81-94','Need even count requirement, sorted adjacent pair construction, left-right mean AND resampling paired units.')
add(C,'Show MetricDefinition statistical_unit and reduction fields along with the aggregation branches that interpret them.','metrics:12-23 aggregate:46-79','Need declaration defaults and grouped/paired/observation units plus reductions; definition alone insufficient.')
add(C,'Find the comparison requirements schema and all checks that can make sealed results incompatible.','compare:11-18 compare:29-53','Need required protocol/population/metrics/paired metadata AND reasons for missing requirements/mismatches/missing metrics/sealing.')
add(C,'Show the callable metric registry duplicate guard and the separate protocol-definition registry duplicate guard.','metrics:35-56 metrics:59-76','Need both registry classes, name collision errors, and difference between callable compute vs declaration get.')
add(C,'How does nexa_evals load the old Torch classification callables, and where are those legacy names initially declared?','metrics:79-85 classify:50-59','Need importer loops legacy.available/registers _metrics AND legacy defaults table; no inference that both duplicate policies match.')
add(C,'Show protocol canonical serialization, identity validation, and the lock wrapper it creates.','protocol:11-12 protocol:28-48 protocol:51-57','Need sorted compact bytes, validate/asdict SHA256 prefixed identity, and LockedProtocol data/to_dict.')
add(C,'Trace mapping-based protocol construction to validation of duplicate metric names.','protocol:74-86 protocol:28-40','Need mapping tuple coercion AND validate names nonempty/unique; construction alone does not validate.')
add(C,'Show the full Protocol fields and the subject-visible acquisition copy so I can verify what references are withheld.','protocol:15-26 protocol:59-71','Need references/acceptance original fields AND omitted copy with preserved protocol_id.')
add(C,'Connect observation identity validation with the bundle checks for duplicate IDs and protocol binding.','evidence:27-42 evidence:74-88','Need record ID/trial/attempt/status checks AND bundle duplicate/protocol matching enforcement.')
add(C,'Show measurement validation and bundle referential integrity checks together.','evidence:46-64 evidence:74-88','Need finite valid value/nonnegative finite weight plus known observation and matching protocol checks.')
add(C,'Find content_identity and its canonical digest helper, including whether the bundle identity field participates.','evidence:13-15 evidence:90-97','Need digest sorted JSON SHA256 and payload only protocol_id/observations/measurements; identity excluded.')
add(C,'Show the payload reference schema and its placement on observation records.','evidence:18-36','Need PayloadRef URI/digest/bytes/schema/metadata AND optional ObservationRecord.payload_ref.')
add(C,'Find serving capability config precedence and the validators enforcing positive batch size and timeout.','caps:17-40 caps:43-60','Need model defaults/field validator AND config YAML inference mapping branch ModelCapabilities.model_validate.')
add(C,'Trace capability inference from checkpoint metadata loading through task inference and backend selection.','caps:62-84 caps:92-116','Need weights_only CPU load/failure {} AND task fallback rules AND generation->vllm otherwise hf_runtime.')
add(C,'Show the reference-only serving fallback and the set of legal backend/task literals it must satisfy.','caps:13-14 caps:86-89','Need literals and reference->generation/vllm; no reference error.')
add(C,'Find dataset identity validation and the sampler constructor that captures that identity and layout.','sampling:11-31','Need map-style/callable/nonempty JSON-safe identity checks plus int/rank/batch layout validation and saved size/seed.')
add(C,'Show how sampler epoch changes affect iteration order and the committed position.','sampling:40-59','Need seed+epoch permutation, next_batch slice positions, set_epoch reset on change, explicit commit monotonic bounds.')
add(C,'I need both the saved sampler state and the exact validation applied before restoring it.','sampling:61-93','Need full state schema, exact keys/static identity-layout match, dynamic cursor type/range validation, validation before assignment.')
add(C,'Show training batch partitioning and evaluation partitioning side by side so I can compare tail handling.','sampling:33-48 sampling:96-106','Need full-global-batch floor/rank block training slices AND evaluation rank-strided range without padding.')
add(C,'Trace the resumable_dataloader worker restriction and the sampler identity requirements it relies on.','sampling:11-31 sampling:109-121','Need exact map-style identity/constructor checks AND num_workers=0 rejection/loader settings.')
add(C,'Find the remote-code trust implementation and its test for a misleading model-name prefix.','trust:8-17 tsecurity:112-116','Need exact allowlist membership AND environment setup trusted/model vs trusted/model-extra assertions; test discovery is context for source behavior.')
add(C,'Show alert severity values and how LogBackend converts them to logging levels.','alerts:19-23 alerts:43-51','Need enum values and LOGGER.log(logging.getLevelName(alert.severity.value), message, asdict metadata).')
add(C,'Connect AlertManager construction of an alert with the Slack attachment fields sent to the webhook.','alerts:61-99 alerts:116-142','Need title/message/source/severity/UTC timestamp/metadata in Alert AND Slack fields/retry POST. No delivery guarantee.')
add(C,'Show the environment-based Slack registration and the independent per-backend error handling during dispatch.','alerts:102-114 alerts:135-142','Need default LogBackend/optional SLACK_WEBHOOK_URL plus try per send so later backends continue.')
add(C,'Find budget registration, spending accumulation, and severity selection as one path.','cost:28-60','Need preserve spend on set_budget, track_cost addition, _check_budget missing budget return/percent>=100 and warning elif.')
add(C,'Show cost warning metadata and the send_alert convenience route to the manager.','cost:62-70 alerts:149-161','Need source cost_monitor/project+spend metadata and global manager forwarding.')
add(C,'Compare recursive upstream and downstream traversal, including the cycle-avoidance mechanism.','lineage:42-78','Need reverse target->source and forward source->target queue traversal, visited checks in both. Do not claim source node excluded on cycles.')
add(C,'Trace track_lineage through creation of nodes and recording a directed relation.','lineage:35-40 lineage:109-122','Need add_node absent-only and add_edge append AND global track_lineage default names/relation.')
add(C,'Find the lineage JSON serializer and deserializer, including node metadata reconstruction.','lineage:80-102','Need to_json node/edge __dict__ lists, save, load LineageNode/LineageEdge reconstruction.')
add(C,'Show RunManifest persistence and terminal status updates with metric merging.','manifest:32-53','Need save model_dump_json path/run ID, load cls(**data), status terminal timestamp and metrics.update.')
add(C,'Find timeout entry validation and cleanup of the signal handler and timer.','timeout:16-33','Need seconds None/nonpositive no-op and try/finally disarming timer and restoring previous handler.')
add(C,'Trace text normalization into chunk creation and explain how character fallback differs from token slicing.','text:19-22 text:41-74','Need normalize whitespace then absent tiktoken char chunk/divisor stride vs cl100k token encode/decode/stride.')
add(C,'Show heuristic teacher-output filters and the lower-level action-verb and citation checks they call.','filters:11-29 filters:43-82','Need default verbs/pattern context and whole-word case-insensitive match, citation regex, flags and passes_all all().')
# Category 5: explicit scope bounds make negative claims independently checkable.
C='abstention'
def abst(question,refs,reason,kind='false_premise'):
    add(C,question,refs,reason,status='insufficient_evidence',intent=kind,forbid='Do not invent a satisfying implementation or silently substitute the nearest similarly named operation.')
abst('In nexa_compute/core/retry.py, find the HTTP Retry-After date parser that converts RFC dates to delays.','retry:91-100','_extract_retry_after only attempts float on an exception attribute; no HTTP-date parser is present in this scoped helper.')
abst('Show the RetryPolicy option in core/retry.py that bounds total wall-clock time across all attempts.','retry:33-54 retry:103-166','timeout field exists but direct loops never read it; no implemented total-deadline bound can be returned.')
abst('Where in CircuitBreaker does it persist open state to a database so another process sees the trip?','breaker:14-66','State resides in instance attributes; methods have no database persistence or cross-process mechanism.')
abst('Find the circuit-breaker mutex that serializes simultaneous half-open trial claims in core/circuit_breaker.py.','breaker:29-40','before_call uses ordinary attribute checks/increments; no mutex/atomic claim implemented in this file.')
abst('In core/classification_metrics.py, return the helper computing micro-averaged precision.','classify:18-21','precision is fixed macro; no micro-precision helper in this scoped file.')
abst('Find classification_metrics.py support for per-sample weights passed into precision_score.','classify:18-21','precision takes outputs/targets only and passes average/zero_division; no sample_weight argument.')
abst('Where does project_root consult NEXA_REPO_ROOT before searching ancestors? Limit inspection to core/paths.py.','paths:1-11','No environment import or lookup; function resolves argument and walks pyproject.toml ancestors.')
abst('Locate the actual MinHash signature comparison inside minhash_deduplicate, excluding API stubs.','dedup:23-37','Only counts records and returns zero duplicates; explicitly documented placeholder, no actual signature comparison.')
abst('Show the implemented Jensen-Shannon divergence formula inside data/qa/compute_drift.','drift:25-46','compute_drift ignores input distributions and returns zero; no JS formula implemented.')
abst('Where does validate_records enforce field types against a JSON Schema document?','schema:28-49','Only required key membership and row count enforced; no JSON Schema or type validation.')
abst('Find the streaming JSONL validator here that never retains decoded records in memory: data/qa/schema.py.','schema:52-73','validate_jsonl_file appends all parsed mappings to a list; no bounded-memory streaming validator in this file.')
abst('Show the rollback transaction that removes already stored CAS blobs if DataVersionControl.commit metadata saving fails.','version:41-84 version:102-143','commit stores blobs then saves metadata, no cleanup transaction or rollback path.')
abst('In DataVersionControl.checkout, locate the digest verification performed after each restored file copy.','version:86-100','checkout resolves path and shutil.copy2 only, without hashing or checking restored content.')
abst('Find DataVersionControl garbage collection for blobs no version references anymore, in data/versioning.py.','version:31-161','Class provides commit/checkout/store/path/save/load; no garbage collection method.')
abst('Where does aggregate validate every MeasurementRecord by invoking its validate method before reducing it?','aggregate:27-103','aggregate filters statuses/finite values and units but does not invoke record.validate; bundle validation is separate, not this requested call.')
abst('In aggregate paired_difference, show the check that both records in each pair have the same group and opposite arm labels.','aggregate:52-64','Sorts and pairs adjacent records with even-count check; no pair-group equality or arm label validation.')
abst('Find aggregate confidence intervals corrected for multiple comparisons using Bonferroni.','aggregate:81-94','Only percentile bootstrap quantiles .025/.975; no multiplicity correction.')
abst('Locate the effect-size significance test in compare(spec, results) that rejects p-values above .05.','compare:29-53','compare assesses compatibility requirements, sealing, population/protocol/metrics; no statistical significance calculation.')
abst('Show compare verifying identical sets of trial IDs when paired=True.','compare:29-53','Paired only requires metadata pairing_key; it does not inspect trial IDs or actual pairing alignment.')
abst('Which method in ProtocolMetricRegistry executes a scorer to produce MeasurementRecords?','metrics:59-76','Registry stores/retrieves MetricDefinition; no scorer execution method. ScientificScorer is separate protocol declaration.')
abst('Find the cryptographic signature verification that authenticates Protocol.identity to a trusted signer.','protocol:42-48','identity is a local SHA256 digest of content, no signature/key/trusted-signer verification.')
abst('Where does Protocol.validate reject an empty population mapping?','protocol:28-40','Validation checks claim, trials, metrics and IDs/names only; no nonempty population guard.')
abst('Show LockedProtocol.acquisition_view producing a new hash identity for its redacted protocol.','protocol:59-71','It deliberately returns LockedProtocol(visible,self.protocol_id); does not rehash the reduced content.')
abst('Find EvidenceBundle.validate checking that each PayloadRef URI exists remotely and matches its digest.','evidence:18-24 evidence:74-88','Only record identities/references/protocol bindings are validated; no remote payload read or digest verification.')
abst('Locate append_jsonl atomic all-or-nothing rollback if the third record is invalid.','evidence:100-110','Writes each row after validation in an append loop; earlier rows persist if a later record raises; no transaction rollback.')
abst('Where does append_jsonl fsync the file and parent directory before reporting durable completion?','evidence:100-110','It flushes the Python handle, with no fsync/file-directory durability sequence.')
abst('In _load_checkpoint_metadata, find the diagnostic exception raised when torch.load fails.','caps:92-103','The helper catches Exception and returns {}; no diagnostic exception is raised.')
abst('Locate load_capabilities remote probing of a model reference to discover its actual architecture.','caps:43-89','Reference-only case creates generation/vllm directly; no remote probing or architecture discovery.')
abst('Show the timeout validator in ModelCapabilities rejecting a positive batch size larger than GPU memory allows.','caps:17-40','Validator checks >=1 for max_batch_size/timeout_s only, no GPU memory capacity.')
abst('Find ResumableBatchSampler support for changing world_size while restoring its saved state.','sampling:61-93','validate_state_dict rejects static layout differences including world_size; no elastic remapping.')
abst('Where does ResumableBatchSampler infer the committed cursor from DataLoader prefetch progress?','sampling:40-59 sampling:109-121','Cursor is explicitly advanced by commit; dataloader requires zero workers; no prefetch-derived cursor.')
abst('Show the EvaluationSampler shuffle seed parameter that randomizes evaluation order.','sampling:96-106','Constructor only dataset/rank/world_size; indices are deterministic strided range without shuffle seed.')
abst('In filter_by_label, locate the oversampling operation that balances allowed classes to equal frequency.','label:8-11','Function only yields allowed-label tuples; no resampling or balancing.')
abst('Where does should_trust_remote_code support prefix matching for all models from an owner?','trust:8-17','Helper strips list entries and exact-membership tests model_id; no prefix matching.')
abst('Show SlackBackend.send treating HTTP 500 as a retryable exception by calling raise_for_status.','alerts:90-99','retry_call invokes requests.post without examining returned status or raise_for_status; cannot claim HTTP500 exception retry.')
abst('Locate AlertManager delivery receipts persisted before alert returns.','alerts:116-142','Builds Alert and sends to backends with logging on failures; no durable receipt persistence.')
abst('Find CostMonitor daily deduplication state preventing repeated budget warnings.','cost:21-70','Comment suggests production dedup but no dedup state or date check implemented.')
abst('Show CostMonitor resetting current_spend automatically at a calendar-month boundary.','cost:21-70','Only in-memory dictionaries/set_budget/track_cost/check/alert methods; no clock or month transition logic.')
abst('Where does LineageGraph.add_edge reject graph cycles before appending an edge?','lineage:39-40','add_edge unconditionally appends LineageEdge; traversal visited guards do not validate acyclicity.')
abst('Find LineageGraph.add_node replacing metadata when the same node is registered again.','lineage:35-37','Only acts when node_id absent; repeated registration leaves existing node unchanged.')
abst('Show RunManifest.save publishing the manifest to S3 and verifying remote content identity.','manifest:32-38','save writes a local JSON path only; no remote publication or readback.')
abst('Where does RunManifest.update_status reject an arbitrary unrecognized status string?','manifest:47-53','status assigned without enumeration validation; only terminal-list membership controls end timestamp.')
abst('Locate execution_timeout forcibly terminating a nonreturning block on platforms without SIGALRM.','timeout:34-39','Fallback computes elapsed after block returns; no worker/thread/process termination mechanism.')
abst('Find estimate_token_count selecting a model-specific tokenizer based on its model argument.','text:25-38','model parameter is unused; attempts get_encoding(cl100k_base), otherwise character divisor fallback.')
abst('Show SampleGate.filter_sample rejecting any safety-prefixed flag regardless of its safety_awareness score.','gate:99-105','Safety-prefix rejection is conditioned on safety_awareness<60; unconditional premise false.')
abst('Find the method named get in this repository. I cannot tell whether I mean a metric registry or embedding cache.','metrics:59-76 tinfer:58-65','Question explicitly lacks ownership with multiple plausible get operations; must request clarification or abstain from selecting one.',kind='ambiguous')
abst('Where is the validation function? I mean one of the schema, protocol, or evidence checks but do not know which.','schema:33-73 protocol:28-40 evidence:38-88','Several unrelated validation contracts are explicitly in play; no unique target or behavior selected.',kind='ambiguous')
abst('Locate the registry compute method, without assuming whether I mean the legacy Torch metrics or protocol evaluation callables.','classify:64-70 metrics:46-53','Both are plausible callable registries with distinct error/sorting behavior; prompt withholds owner.',kind='ambiguous')
abst('Find the status field used for completion; I could mean observations, estimates, or run manifests.','evidence:27-36 aggregate:15-24 manifest:13-30','Explicit alternatives identify materially different status contracts; selecting arbitrary one is not justified.',kind='ambiguous')
abst('Show the function reload_quantum_flux_checkpoint from nexa_compute/core/time.py.','time:1-9','Committed time module contains only timestamp helper; exact named function absent in bounded file.',kind='missing_symbol')
# Category 6: explicit and ambiguous behavioral-proof requests.
C='behavioral_proof'
def proved(question,refs,semantics):
    add(C,question,refs,semantics,status='behavior_supported',intent='explicit_proof',proof='The complete argument identity consists of the named implementation operation, its concrete test invocation, fixture/arguments and assertion. This establishes only the stated local fixture behavior; no claim of test execution or deployment success.')
def unproved(question,refs,semantics,intent='explicit_proof'):
    add(C,question,refs,semantics,status='insufficient_evidence',intent=intent,proof='Requested proof is not established by the scoped source/test argument. Return insufficient evidence for the stronger claim, while clearly separated corrective context is allowed.',forbid='Do not mark proof supported from name proximity, a nearby assertion, an unrelated test, or unexecuted source alone.')
proved('Give source and test evidence that RetryPolicy(max_attempts=0) raises ValueError for the invalid attempt limit.','retry:46-48 tcore:76-78','Implementation guard max_attempts<1 raises; exact test invocation zero and raises ValueError match max_attempts. Scope is invalid-zero policy construction.')
proved('Show the implementation and regression assertion for normalizing max_delay=1 to base_delay=5.','retry:46-54 tcore:88-90','Guard adjusts max_delay below base; test p(base5,max1) asserts max_delay==base_delay.')
proved('Find source plus a test proving the three-attempt synchronous retry fixture returns ok after two ValueErrors.','retry:103-132 tcore:101-113','Loop increments/calls/retries under max3; fixture counter fails while<3 and returns ok; result and count3 asserted.')
proved('Give the complete local evidence for RetryError preserving two exhausted attempts and the original ValueError.','retry:57-63 retry:124-128 tcore:115-123','Error stores last_exception/attempts; loop wraps final exception; always_fail ValueError max2 and assertions attempts2/ValueError.')
proved('Show source and test that a KeyError is not retried when retry_exceptions is only ValueError.','retry:77-88 retry:124-128 tcore:125-136','Type-selection veto feeds stop branch; exact fixture KeyError max5 ValueError-only count1 under RetryError.')
proved('Which source and test establish that on_retry sees attempts [1,2] for an always-failing three-attempt call?','retry:124-132 tcore:138-151','Final stop before callback; earlier callbacks receive attempt; OSError fixture with max3 appends events asserted [1,2].')
proved('Show implementation and unit evidence for give_up_exceptions stopping the RuntimeError fixture after one call despite max_attempts=5.','retry:77-88 retry:124-128 tcore:161-176','Give-up check false; branch wraps; counter RuntimeError giveup max5 count1 explicitly asserted.')
proved('Provide the source/test argument that a synchronous retry decorator preserves a successful return value of 99.','retry:169-194 retry:119-123 tcore:180-186','Decorator forwards to retry_call; successful result returned; decorated fixture returns99 assertion fn()==99.')
proved('Find implementation and regression evidence for delays [1,2,4] with base=1, max=100 and no jitter.','retry:66-74 retry:225-228 tcore:243-248','Generator calls _compute_delay attempts1..3; exponential calculation no jitter; all3 approximate delay assertions.')
proved('Show code and the test demonstrating the breaker starts closed.','breaker:19-27 breaker:64-66 tcore:312-314','Initialization sets _state closed; property returns it; constructed threshold3 test asserts state closed.')
proved('Provide source and test evidence that three failures open a breaker configured with threshold three.','breaker:48-62 breaker:64-66 tcore:324-328','on_failure counts, threshold trip opens; test loop3 and state open assertion.')
proved('Find source/test evidence that a failed half-open trial immediately reopens the breaker.','breaker:29-40 breaker:48-62 tcore:352-358','Recovery admission creates half_open; failure calls _trip without threshold; test threshold1 timeout0 sequence asserts open.')
proved('Give code and the regression test for refusing a second half-open trial when half_open_max_calls=1.','breaker:29-40 tcore:368-374','Admission checks/increments trials; fixture trip/recovery first before_call then second raises CircuitBreakerOpenError match limit.')
proved('Show implementation and the reset test where two failures, success, then one failure leave a threshold-three breaker closed.','breaker:42-62 breaker:64-66 tcore:360-366','on_success resets failure count, next failure count1 under threshold3; exact sequence assertion closed.')
proved('Give the implementation and local roundtrip test that commit then checkout restores data.txt containing hello nexa.','version:41-100 version:102-126 version:128-161 tdata:172-184','Complete local path: commit hashes/stores blob and metadata, checkout loads map/copies; tmp fixture exact output content asserted. No remote durability or corruption claim.')
proved('Show source and the test that identical bytes in separately named datasets receive the same CAS file digest.','version:53-59 version:102-126 tdata:201-220','_store_blob hashes bytes independent of dataset name; two f.txt identical content, ds vs ds2 file-hash equality asserted; version hashes may differ.')
proved('Find source and test evidence that committing content A versus content B produces unequal file hashes.','version:53-59 version:102-122 tdata:223-236','SHA256 file contents and test A/B fixture file map inequality, no cryptographic universal collision claim.')
proved('Give code and the local test checking that successful CAS writing leaves a final blob and no .tmp file.','version:102-126 tdata:239-254','Store copy2 temp then rename; fixture commit x.bin and checks final exists/temp absent. Does not prove crash consistency or concurrent safety.')
proved('Show source plus unit evidence that checkout of an unknown dataset version raises ValueError.','version:86-88 version:145-148 tdata:257-261','checkout loads metadata; missing path raises; empty temporary store and a*64 test raises ValueError not found.')
proved('Find source and a test argument that an unconfigured Hugging Face remote-code allowlist denies owner/model.','trust:8-17 tsecurity:106-109','Unset env produces empty set; exact membership false; monkeypatch deletes env and asserts False.')
proved('Show source and test evidence for accepting trusted/model but rejecting trusted/model-extra under an exact allowlist.','trust:8-17 tsecurity:112-116','Comma-split stripped set membership; concrete env two IDs, positive and negative assertions of prefix extension.')
proved('Give implementation and unit evidence that registering the same nexa_evals callable metric twice raises ValueError.','metrics:35-44 tevals:45-50','First register double then second register same name; guard raises already registered; test match exact. Legacy classification registry excluded.')
proved('Find code and test showing an unknown callable metric error lists available metric a.','metrics:46-53 tevals:52-55','Unknown name sorted registry keys joined; fixture registry a and missing request matches Available: a.')
proved('Show source and tests for rejecting duplicate observation IDs and measurements referencing unknown observations.','evidence:38-42 evidence:58-64 evidence:74-88 tproto:22-29','Bundle validates records, duplicate seen check and known-ID reference check; fixture duplicates and missing observation tested. Both clauses needed.')
proved('Find source and regression evidence that Protocol identity is stable for identical content and changes when the claim changes in the given fixture.','protocol:11-12 protocol:28-45 tproto:16-19','Canonical dataclass hash after validation; same instance identity equality and other claim inequality for identical rest. No authenticity/collision-proof claim.')
unproved('Show a test-backed proof that RetryPolicy.timeout limits the total duration of retry_call to its configured value.','retry:33-54 retry:103-132','timeout is declared but unused in loop; no source argument supports a total deadline, so proof must abstain.')
unproved('Does test_circuit_breaker_hooks_called prove on_failure runs for every failing attempt? Return behavioral proof if so.','retry:119-132 tcore:153-159','Named test only uses successful lambda and asserts on_failure not called; cannot prove failure-path hook behavior.')
unproved('Provide behavioral proof from test_async_retries_on_error that cancellation is propagated without retrying.','retry:135-166 tcore:214-231','Source has CancelledError rethrow but named test raises ValueError and asserts async_ok, no cancellation fixture or assertion.')
unproved('Prove from TestRetryCall tests that jitter is uniformly distributed over the advertised interval.','retry:66-74 tcore:93-176','Direct source uses random.uniform, but scoped tests do not establish distribution; calls patch sleep and test retries, not random sampling statistics.')
unproved('Show proof that CircuitBreaker safely allows only one trial under simultaneous threads.','breaker:29-40 tcore:368-374','Test sequential calls; ordinary state check/increment not a tested atomic claim. No concurrent safety proof.')
unproved('Does test_success_in_half_open_closes_breaker prove persistence of the closed state across process restarts?','breaker:19-46 tcore:344-350','Test operates one in-memory instance and state property; no serialization or restart behavior.')
unproved('Return test-backed proof that minhash_deduplicate removes near-duplicate text with similarity at least .9.','dedup:23-37','Stub reports zero duplicates; no implemented MinHash signature/similarity operation to prove.')
unproved('Show the statistical test proving compute_drift flags a changed distribution when KL exceeds threshold.','drift:25-46','Stub ignores distributions and returns flagged=False, score0; requested behavioral proof unavailable.')
unproved('Prove validate_records rejects a required field whose value has the wrong Python type.','schema:28-49','Required-field presence only; no type contract/check/test evidence for stronger request.')
unproved('Does test_dvc_atomic_rename_blob_exists prove recovery remains consistent after a crash between blob and metadata publication?','version:41-84 version:102-143 tdata:239-254','Test successful commit only checks final blob and temp absence; no crash injection or transaction recovery assertions.')
unproved('Show test-backed proof that DataVersionControl.checkout detects a blob corrupted after commit.','version:86-100 tdata:172-184','Source copies bytes without digest verification; roundtrip healthy fixture does not test corruption detection.')
unproved('Does test_dvc_dedup_same_content_same_hash prove dataset version hashes ignore dataset names and metadata?','version:61-68 tdata:201-220','Test asserts file hash equality only; version payload explicitly includes name and metadata, so proposed proof claim false.')
unproved('Give proof that paired_difference verifies semantic arm pairing, rather than merely pairing adjacent sorted rows.','aggregate:52-64 tboot:33-40','Implementation sorts adjacent pairs and even-count check only; fixture aligned arm names cannot prove rejection of semantically mispaired arms.')
unproved('Does test_rate_bootstrap_uses_same_weights_as_point prove weighted confidence intervals cover the population parameter at ninety-five percent?','aggregate:81-94 tboot:20-30','Test checks deterministic formula and upper quantile for one fixture; no repeated sampling coverage experiment or general guarantee.')
unproved('Show behavioral proof that compare rejects sealed results with nonmatching trial sets when paired=True.','compare:29-53','compare requires metadata pairing_key but never inspects trial identities; no complete implementation/test argument supports requested mismatch rejection.')
unproved('Does test_protocol_identity_is_stable_and_changes_with_content prove protocols are authenticated against malicious tampering?','protocol:42-45 tproto:16-19','Content SHA256 and claim-change fixture establish identity sensitivity, not trusted signature/authentication.')
unproved('Give proof that EvidenceBundle.validate reads every payload_ref URI and verifies bytes against PayloadRef.digest.','evidence:18-24 evidence:74-88','No payload reads or digest comparisons in validate; record/bundle structural checks cannot establish payload integrity.')
unproved('Show a test-backed guarantee that append_jsonl either appends every record or appends none if any record is invalid.','evidence:100-110','Per-record validation then write permits prefix persistence before later invalid record; no rollback transaction.')
unproved('Prove _load_checkpoint_metadata propagates a checkpoint decoding failure to its caller.','caps:92-103','Helper catches Exception and returns {}; claimed propagation directly contradicted.')
unproved('Find behavioral proof that load_capabilities identifies a reference-only model by querying its remote config.','caps:86-89','Reference case returns generation/vllm default without any remote call; no probing proof.')
unproved('Prove exact sampler recovery supports changing world_size between saving and loading.','sampling:61-93','State validation requires static layout match including world_size; no elastic mapping operation.')
unproved('Show test-backed proof that iterating ResumableBatchSampler advances next_batch after every yielded batch.','sampling:40-59','Iterator never assigns cursor; explicit commit owns next_batch. Cannot support claimed automatic advance.')
unproved('Prove SlackBackend retries HTTP 500 responses and refuses to report success until Slack accepts them.','alerts:90-99','POST response not raise_for_status checked; exceptions logged/swallowed. No acceptance/delivery proof.')
unproved('Is there enough evidence here that SampleGate is safe? Show proof.','gate:56-110','Safe has no stated threat model, corpus, rubric or acceptance criterion. Function checks specific judge/schema/flags only; ambiguous broad proof request requires clarification/abstention.',intent='ambiguous_proof')
unproved('Show that the runtime is production ready, using the unit tests for core retry and circuit-breaker behavior.','tcore:70-248 tcore:311-379','Unit fixtures establish selected helper behavior; unspecified whole-runtime production readiness lacks hardware, integration, operational and scientific acceptance contract.',intent='ambiguous_proof')

# Independent review required explicit test-import binding and helper closure.
# These are fixed source dependencies, chosen without candidate execution.
for c in CASES:
    if c['status'] != 'behavior_supported':
        continue
    aliases={r.split(':')[0] for r in c['refs'].split()}
    closure=[]
    if 'tcore' in aliases:
        closure.append('tcore:59-67' if 'retry' in aliases else 'tcore:308-308')
    if 'tdata' in aliases:
        closure.append('tdata:16-16')
        if 'successful CAS writing' in c['question']: closure.append('version:53-59')
    if 'tsecurity' in aliases: closure.append('tsecurity:12-12')
    if 'tevals' in aliases: closure.extend(['tevals:10-10','evalinit:16-17'])
    if 'tproto' in aliases: closure.append('tproto:7-12')
    if 'retry' in aliases and any(term in c['question'] for term in ['three-attempt synchronous','on_retry sees']):
        closure.extend(['retry:33-54','retry:77-88'])
    c['refs'] += ' ' + ' '.join(closure)

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def anchor(ref):
    alias, span=ref.split(':'); lo,hi=map(int,span.split('-')); f=FILES[ALIASES[alias]]
    lines=f['text'].splitlines(keepends=True)
    if not 1 <= lo <= hi <= len(lines):
        raise ValueError(ref)
    symbols=[dict(symbol=n,line_start=a,line_end=b) for n,a,b in f['symbols'] if a <= hi and lo <= b]
    literal=''.join(lines[lo-1:hi])
    return dict(repo=SNAP['repo'],sha=SNAP['sha'],path=f['path'],git_blob=f['blob'],line_start=lo,line_end=hi,
                span_sha256=sha256(literal.encode()),symbols=symbols,
                literal_anchors=[line.strip() for line in literal.splitlines() if line.strip() and not line.strip().startswith('#')][:3])

def build():
    counts=collections.Counter(c['category'] for c in CASES)
    assert len(CASES)==300 and set(counts.values())=={50}, counts
    # Rank independent question content hashes within each category; first25 development.
    # This supplies exactly25 development/25 acceptance per category without adapting to endpoint behavior.
    selected={}
    for cat in sorted(counts):
        ranked=sorted((sha256(c['question'].encode()),i) for i,c in enumerate(CASES) if c['category']==cat)
        selected.update({i:('development' if rank<25 else 'acceptance') for rank,(_,i) in enumerate(ranked)})
    rows=[]; serial=collections.Counter()
    for i,c in enumerate(CASES):
        serial[c['category']]+=1
        split=selected[i]; refs=[anchor(r) for r in c['refs'].split()]
        status=c['status']; intent=c['intent'] or {'symbol_lookup':'source_lookup','behavior':'behavior_lookup','test_discovery':'test_lookup','multi_context':'multi_context_lookup'}[c['category']]
        case_id='v4-'+c['category']+'-'+str(serial[c['category']]).zfill(3)
        satisfying=status!='insufficient_evidence'
        groups=[{'group_id':'complete-answer','all_required':refs,'required_semantics':[c['semantics']],
                 'equivalence_rule':'These are source anchor envelopes, not exact chunk-boundary requirements. The question is authoritative: required_semantics describes the source-grounded exemplar and requested clauses; incidental internals not requested by the question must not exclude an independently source-checked alternative satisfying the same requested operation and explicit scope. Accept smaller/larger committed passages or re-exports with resolved implementation that cover every requested clause. Preserve exact library/field/symbol constraints when explicitly named. Whole-file or class inclusion does not require reproducing irrelevant lines.'}] if satisfying else []
        row=dict(id=case_id,category=c['category'],split=split,question=c['question'],repo=SNAP['repo'],sha=SNAP['sha'],
                 scope={'repository_commit':SNAP['sha'],'paths':sorted({r['path'] for r in refs}),
                        'interpretation':'Question names bound the search when explicit. Otherwise paths are gold source locations, not a restriction excluding independently verified equivalent alternatives.'},
                 expected={'intent':intent,'status_class':status,'proof_claim':c['proof'],
                           'primary_result_required':satisfying,'abstention_required':not satisfying},
                 acceptable_alternative_groups=groups,
                 corrective_context=refs if not satisfying else [],
                 forbidden_results=[c['forbid']] if c['forbid'] else [],
                 rationale=c['semantics'],
                 passage_judgment={'primary_relevance':'A satisfying primary must identify the requested operation/test/field and actually answer a requested semantic clause. A merely lexical/name-overlapping passage fails. For abstention cases no satisfying primary exists; explicitly corrective context may be relevant without satisfying the false premise.',
                                  'every_passage':'Judge EVERY returned passage independently against the question: direct answer; necessary support/context; or irrelevant. Gold overlap is neither necessary nor sufficient. A called helper/type/import/test is allowed only when its actual contents resolve a requested clause, argument identity, or an otherwise opaque dependency in this answer. Record a sentence explaining the relation. Unrelated sibling symbols, tests for a different behavior, and generic module setup fail even when in a gold file.',
                                  'context_completeness':'Assess the entire returned set for every clause actually requested by the question, using required_semantics as the source-grounded exemplar; unrequested incidental algorithm details are not universal constraints on valid alternatives. Anchor envelopes identify independent committed facts, not mandatory chunk boundaries. Multi-part cases fail completeness if any requested clause is missing, even when primary relevance passes. A proof-positive requires source operation plus concrete invoked test operation, full relevant arguments/fixtures and asserted outcome; proximity alone fails.',
                                  'abstention':'Judge correct insufficient-evidence/clarification separately from passage relevance and completeness. A source citation must not be promoted to behavioral proof. For a false premise, useful corrective source may be present, but the requested stronger satisfying result must remain absent.',
                                  'allowed_support':refs,
                                  'extra_passage_rule':'For a passage outside listed anchors, inspect its pinned Git blob and record its specific causal/contract link to this question. It passes only if that link is independently demonstrated. A vague same module/topic claim fails. Missing source access means unjudged, never automatic pass.'})
        rows.append(row)
    (ROOT/'draft').mkdir(exist_ok=True)
    for split in ('development','acceptance'):
        data=''.join(json.dumps(r,sort_keys=True,ensure_ascii=False)+'\n' for r in rows if r['split']==split).encode()
        (ROOT/'draft'/f'{split}.jsonl').write_bytes(data)
    inventory={'state':'draft_pending_independent_source_review','authoring':'300 independently handwritten questions and semantic keys; serializer does not generate question text or infer answers from docstrings.',
               'repo':SNAP['repo'],'sha':SNAP['sha'],'split_rule':'Within each category rank SHA256(question UTF-8) lexicographically; first25 development, last25 acceptance. No candidate outputs used.',
               'counts':dict(counts),'splits':dict(collections.Counter(r['split'] for r in rows)),
               'module_diversity':sorted({r['path'].split('/')[0] for row in rows for r in row['passage_judgment']['allowed_support']}),
               'path_count':len({r['path'] for row in rows for r in row['passage_judgment']['allowed_support']}),
               'cases':[{'id':r['id'],'category':r['category'],'split':r['split'],'content_sha256':sha256(json.dumps(r,sort_keys=True,ensure_ascii=False).encode())} for r in rows],
               'files':{f'draft/{s}.jsonl':sha256((ROOT/'draft'/f'{s}.jsonl').read_bytes()) for s in ('development','acceptance')}}
    (ROOT/'draft/inventory.json').write_text(json.dumps(inventory,sort_keys=True,indent=2)+'\n')
    print(json.dumps({k:inventory[k] for k in ['state','counts','splits','module_diversity','path_count','files']},indent=2))
if __name__=='__main__':
    build()
