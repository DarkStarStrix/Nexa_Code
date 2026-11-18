"""Static witnesses for calls crossing runtime, reducer and state boundaries."""

import ast

from .behavior_relationships import expression, match, resolved_call
from .pairing import bindings
from .receivers import imported_class
from .registry_proof import _body, _class_method


def same(code, nodes, capture=None):
    return match(expression(code), nodes, {} if capture is None else capture)


def window(code, body):
    pattern = expression(code)
    matches = [body[i:i + len(pattern)] for i in range(len(body) - len(pattern) + 1)
               if match(pattern, body[i:i + len(pattern)], {})]
    return matches[0] if len(matches) == 1 else None


def imports_match(path, source, test, imports):
    local = bindings(test, path)[2]
    return not (imports.keys() & local) and all(source[3].get(name) == target for name, target in imports.items())


def definition(source, name, cls=False):
    kind = ast.ClassDef if cls else ast.FunctionDef
    if name in source[4]:
        return next((node for node in source[2].body if isinstance(node, kind) and node.name == name
                     and not node.decorator_list), None)


def cite(source, path, fn, assertion, anchor):
    return (path, source[0], source[1], fn), assertion.lineno, anchor.lineno


def embedding(sources, path, source, test):
    cap = {}
    if not same("""
path = tmp_path / "vector.pt"
torch.jit.trace(lambda x: x[0], torch.zeros((1, 2))).save(str(path))
_, adapter = CAP_FACTORY(
    path, ModelCapabilities(model_name="vector", task="embedding", input_dim=2, output_dim=2, device="cpu")
)
assert adapter.embed([[1, 2]])["data"][0]["embedding"] == [1, 2]
with pytest.raises(ValueError, match="shape"):
    adapter.embed([[1, 2], [3, 4]])
""", test.body, cap) or not imports_match(path, source, test, {
        "torch": "torch", "pytest": "pytest",
        "ModelCapabilities": "nexa_inference.serving.capabilities.ModelCapabilities",
    }) or "ValueError" in source[5]:
        return None
    resolved = resolved_call(sources, path, source, test, test.body[2].value)
    if not resolved:
        return None
    impl, _, _, factory = resolved
    data = sources.load(impl)
    if not same("""
runtime = TorchInferenceRuntime(checkpoint_path, capabilities)
if capabilities.task == "embedding":
    return runtime, EmbeddingAdapter(capabilities, runtime)
""", _body(factory)[:2]):
        return None
    adapter = definition(data, "EmbeddingAdapter", cls=True)
    base = definition(data, "BaseTaskAdapter", cls=True)
    runtime = definition(data, "TorchInferenceRuntime", cls=True)
    if not adapter or not base or not runtime or len(adapter.bases) != 1 or ast.unparse(adapter.bases[0]) != "BaseTaskAdapter":
        return None
    if "__init__" in bindings(adapter, impl)[2]:
        return None
    init = _class_method(base, impl, "__init__")
    embed = next((node for node in adapter.body if isinstance(node, ast.FunctionDef)
                  and node.name == "embed" and not node.decorator_list), None)
    predict = _class_method(runtime, impl, "predict")
    normalize = _class_method(runtime, impl, "_normalize_outputs")
    if not all((init, embed, predict, normalize)) or "ValueError" in data[5]:
        return None
    if not same("self.capabilities = capabilities\nself.runtime = runtime", _body(init)):
        return None
    if not same("result = self.runtime.predict(inputs)", _body(embed)[:1]) or not same("""
started = time.perf_counter()
tensor_inputs, sample_count = self._tensorize(raw_inputs)
with torch.no_grad():
    outputs = self.model(tensor_inputs.to(self.device))
outputs = self._normalize_outputs(outputs, sample_count)
""", _body(predict)[:4]):
        return None
    shape = window("""
width = self.capabilities.output_dim
scalar_task = self.capabilities.task in {"regression", "scoring"}
if outputs.ndim == 0 and scalar_task and sample_count == 1:
    outputs = outputs.reshape(1, 1)
elif outputs.ndim == 1:
    if sample_count == 1:
        outputs = outputs.reshape(1, -1)
    elif scalar_task and width in {None, 1} and outputs.size == sample_count:
        outputs = outputs.reshape(sample_count, 1)
if outputs.ndim != 2 or outputs.shape[0] != sample_count or (width is not None and outputs.shape[1] != width):
    raise ValueError(f"Unexpected model output shape {outputs.shape} for {sample_count} items and width {width}")
""", _body(normalize))
    if shape and same("""
if isinstance(outputs, dict):
    for key in ("embeddings", "logits", "scores", "output", "outputs"):
        if key in outputs:
            outputs = outputs[key]
            break
if isinstance(outputs, tuple):
    outputs = outputs[0]
if isinstance(outputs, torch.Tensor):
    outputs = outputs.detach().cpu().numpy()
if not isinstance(outputs, np.ndarray):
    raise ValueError(f"Unsupported model output type: {type(outputs)!r}")
""", _body(normalize)[:4]) and _body(normalize)[4] is shape[0]:
        return cite(data, impl, normalize, test.body[-1].body[0], shape[-1])


def weighted(sources, path, source, test):
    if not same("""
rows = [MeasurementRecord(str(i), "m", float(i == 9), weight=50 if i == 9 else 1) for i in range(10)]
result = aggregate(MetricDefinition("m", "success", "rate"), rows, bootstrap=500, seed=17)
rng = random.Random(17)
samples = []
for _ in range(500):
    hits = sum(rng.randrange(10) == 9 for _ in range(10))
    samples.append(50 * hits / (50 * hits + 10 - hits))
samples.sort()
assert result.value == 50 / 59
assert result.uncertainty["upper"] == samples[int(0.975 * 499)]
""", test.body) or not imports_match(path, source, test, {
        "MeasurementRecord": "nexa_evals.core.evidence.MeasurementRecord",
        "MetricDefinition": "nexa_evals.core.metrics.MetricDefinition", "random": "random",
    }):
        return None
    result = resolved_call(sources, path, source, test, test.body[1].value)
    if not result:
        return None
    impl, _, _, aggregate = result
    reducer = next((node for node in aggregate.body if isinstance(node, ast.FunctionDef)
                    and node.name == "reduce" and not node.decorator_list), None)
    if not reducer or "reduce" not in bindings(aggregate, impl)[1] or sources.load(impl)[3].get("random") != "random":
        return None
    rule = window("""
if metric.reduction in {"weighted_mean", "rate"}:
    weights = [row.weight if row.weight is not None else 1.0 for row in rows]
    total = sum(weights)
    if total == 0:
        raise ValueError(f"{metric.reduction} requires positive total weight")
    return sum(numeric(row) * w for row, w in zip(rows, weights, strict=True)) / total
""", reducer.body)
    draw = window("""
value = reduce(units)
uncertainty: dict[str, float | str] = {}
if bootstrap:
    rng = random.Random(seed)
    population = units
    if metric.reduction in {"weighted_mean", "rate"}:
        population = [unit for unit in units if any(row.weight != 0 for row in unit)]
    samples = [reduce([population[rng.randrange(len(population))] for _ in population]) for _ in range(bootstrap)]
    samples.sort()
    uncertainty = {
        "method": "bootstrap",
        "lower": samples[int(0.025 * (len(samples) - 1))],
        "upper": samples[int(0.975 * (len(samples) - 1))],
    }
""", aggregate.body)
    if rule and draw and aggregate.body[-4:-1] == draw and same("""
if metric.reduction == "paired_difference":
    return mean(numeric(left) - numeric(right) for left, right in draw)
rows = [row for unit in draw for row in unit]
if metric.reduction == "macro_mean":
    groups = draw if metric.statistical_unit == "group" else grouped(rows)
    return mean(mean(numeric(row) for row in group) for group in groups)
if metric.reduction == "count":
    return float(len(rows))
if metric.reduction == "mean":
    return mean(numeric(row) for row in rows)
""", reducer.body[:5]) and reducer.body[5] is rule[0] and same("""
return Estimate(metric.name, float(value), len(valid), len(selected) - len(valid),
                unresolved, metric.statistical_unit, uncertainty)
""", aggregate.body[-1:]):
        return cite(sources.load(impl), impl, aggregate, test.body[-2], rule[0].body[-1])


def broker(sources, path, source, test, unknown):
    ctor = source[3].get("ResourceBroker")
    found = imported_class(sources, ctor) if ctor and "ResourceBroker" not in bindings(test, path)[2] else None
    if not found:
        return None
    impl, cls = found
    release = _class_method(cls, impl, "release")
    active = _class_method(cls, impl, "active")
    init = _class_method(cls, impl, "__init__")
    if not (release and active and init and same("self.root = root.resolve()", _body(init))
            and same("""
with self._locked(inventory) as path:
    self._save(path, [lease for lease in self._load(path) if lease.allocation.lease_id != lease_id])
""", _body(release)) and same("""
with self._locked(inventory) as path:
    leases = self._load(path)
    self._save(path, leases)
    return leases
""", _body(active))):
        return None
    path_method = _class_method(cls, impl, "_path")
    locked = next((node for node in cls.body if isinstance(node, ast.FunctionDef)
                   and node.name == "_locked" and len(node.decorator_list) == 1
                   and ast.unparse(node.decorator_list[0]) == "contextmanager"), None)
    if (not path_method or not locked or "_locked" not in bindings(cls, impl)[1]
            or not same('return self.root / f"{hashlib.sha256(inventory.host.encode()).hexdigest()[:16]}.json"',
                        _body(path_method))
            or not same("path = self._path(inventory)", _body(locked)[:1])):
        return None
    if unknown:
        if not same("""
inventory = HostInventory(host="local", fingerprint="f" * 64, cpu_total=1)
broker = ResourceBroker(tmp_path)
allocation = broker.allocate(inventory, _attempt("owner"))
clock(10800)
broker.release(inventory, "unknown-lease-id")
assert [lease.allocation for lease in broker.active(inventory)] == [allocation]
""", test.body[:6]):
            return None
        assertion = test.body[5]
    else:
        if not same("""
inventory = HostInventory(host="local", fingerprint="f" * 64, gpu_ids=("GPU-0", "GPU-1"), cpu_total=8)
broker = ResourceBroker(tmp_path)
first = broker.allocate(inventory, _attempt("first", gpus=1))
other = broker.allocate(inventory, _attempt("other", gpus=1))
clock(10800)
restarted = ResourceBroker(tmp_path)
restarted.release(inventory, first.lease_id)
assert [lease.allocation for lease in restarted.active(inventory)] == [other]
replacement = restarted.allocate(inventory, _attempt("replacement", gpus=1))
assert replacement.gpu_ids == first.gpu_ids and replacement.lease_id != first.lease_id
clock(10800)
broker.release(inventory, first.lease_id)
assert {lease.allocation.lease_id for lease in restarted.active(inventory)} == {other.lease_id, replacement.lease_id}
""", test.body[:13]):
            return None
        assertion = test.body[12]
    return cite(sources.load(impl), impl, release, assertion, _body(release)[0].body[0])


def outbox(sources, path, source, test):
    target = source[3].get("SyncOutbox")
    found = imported_class(sources, target) if target and "SyncOutbox" not in bindings(test, path)[2] else None
    if not found:
        return None
    impl, cls = found
    process = _class_method(cls, impl, "process")
    transfer = _class_method(cls, impl, "_transfer")
    transport = definition(source, "RecordingTransport", cls=True)
    if not (process and transfer and transport and sources.load(impl)[3].get("ThreadPoolExecutor") == "concurrent.futures.ThreadPoolExecutor"):
        return None
    record = _class_method(transport, path, "upload_and_verify")
    init = _class_method(transport, path, "__init__")
    workers = dict(zip([arg.arg for arg in process.args.kwonlyargs], process.args.kw_defaults)).get("workers")
    if not (record and init and isinstance(workers, ast.Constant) and type(workers.value) is int and workers.value == 1
            and same("self.names = []", _body(init)) and same("self.names.append(source.name)", _body(record))):
        return None
    if not same("""
outbox = SyncOutbox(tmp_path / "sync/outbox.jsonl")
paths = []
for i in range(8):
    source = tmp_path / f"checkpoint-{i}.pt"
    source.write_bytes(str(i).encode())
    outbox.enqueue(source, f"wasabi:synthetic/{i}")
    paths.append(source)
transport = RecordingTransport()
result = outbox.process(transport, maximum_items=4, priority_sources={str(p) for p in paths[4:]}, base_delay_seconds=0)
assert transport.names == ["checkpoint-4.pt", "checkpoint-5.pt", "checkpoint-0.pt", "checkpoint-1.pt"]
""", test.body[:6]) or "RecordingTransport" in bindings(test, path)[2]:
        return None
    for node in _body(process):
        if not isinstance(node, ast.With):
            continue
        ordered = window("""
if priority_sources:
    ranks = ({source: index for index, source in enumerate(priority_sources)}
             if isinstance(priority_sources, list) else dict.fromkeys(priority_sources, 0))
    pending.sort(key=lambda row: ranks.get(str(row[1]["source"]), len(ranks) + 1))
    if maximum_items is not None:
        preferred = [row for row in pending if str(row[1]["source"]) in priority_sources]
        ordinary = [row for row in pending if str(row[1]["source"]) not in priority_sources]
        priority_count = max(1, maximum_items // 2)
        pending = preferred[:priority_count] + ordinary + preferred[priority_count:]
if maximum_items is not None:
    counts["pending"] += max(0, len(pending) - maximum_items)
    pending = pending[:maximum_items]
futures = {pool.submit(self._transfer, item_id, item, transport): (item_id, item) for item_id, item in pending}
""", node.body)
        if not ordered or not any(ast.unparse(item.context_expr) == "ThreadPoolExecutor(max_workers=workers)"
                                  and isinstance(item.optional_vars, ast.Name) and item.optional_vars.id == "pool"
                                  for item in node.items):
            continue
        body = _body(transfer)
        if not same('source = Path(str(item["source"]))', body[:1]):
            continue
        if not (len(body) > 3 and isinstance(body[3], ast.Try) and window(
            'transport_receipt = transport.upload_and_verify(source, str(item["destination"]), str(item["sha256"]), int(item["bytes"]))',
            body[3].body,
        )):
            continue
        return cite(sources.load(impl), impl, process, test.body[5], ordered[0].body[-1].body[-1])
