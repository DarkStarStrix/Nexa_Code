"""Checked source anchors for selected public Nexa contracts."""

import ast
import os
import re
from pathlib import PurePosixPath

from .pairing import local_nodes, tokens


def definition(data, name, owner=None):
    if not data:
        return None
    body = data[2].body
    if owner:
        classes = [n for n in body if isinstance(n, ast.ClassDef) and n.name == owner]
        if len(classes) != 1 or owner not in data[4]:
            return None
        body = classes[0].body
    matches = [n for n in body if isinstance(n, ast.FunctionDef) and n.name == name]
    return matches[0] if len(matches) == 1 and not matches[0].decorator_list else None


def node_with(tree, source):
    if tree is None:
        return None
    expected = ast.dump(ast.parse(source).body[0])
    matches = [node for node in local_nodes(tree) if isinstance(node, ast.stmt) and ast.dump(node) == expected]
    return matches[0] if len(matches) == 1 else None


def named_test(data, name):
    if not data:
        return None
    body = [n for stmt in data[2].body for n in (
        stmt.body if isinstance(stmt, ast.ClassDef) and stmt.name.startswith("Test") else [stmt]
    )]
    matches = [n for n in body if isinstance(n, ast.FunctionDef) and n.name == name]
    return matches[0] if len(matches) == 1 else None


def qualified_import(data, name, qualified):
    return data and data[3].get(name) == qualified


def validate_rubric(sources, impl, test):
    public = sources.load(PurePosixPath("nexa_evals/__init__.py"))
    if not qualified_import(public, "Rubric", "nexa_evals.core.judge.Rubric") or not qualified_import(test, "Rubric", "nexa_evals.Rubric"):
        return None
    source = node_with(definition(impl, "__post_init__", "Rubric"), """
if self.direction not in ("max", "min"):
    raise ValueError(f"Rubric direction must be 'max' or 'min', got {self.direction!r}")
""")
    fixture = node_with(named_test(test, "test_invalid_direction_rejected"), """
with pytest.raises(ValueError, match="direction"):
    Rubric("accuracy", 0.9, direction="sideways")
""")
    return (source.body[0].lineno, fixture.body[0].lineno) if source and fixture else None


def validate_metric(sources, impl, test):
    public = sources.load(PurePosixPath("nexa_evals/__init__.py"))
    if not qualified_import(public, "MetricRegistry", "nexa_evals.core.metrics.MetricRegistry") or not qualified_import(test, "MetricRegistry", "nexa_evals.MetricRegistry"):
        return None
    source = node_with(definition(impl, "compute", "MetricRegistry"), """
if name not in self._metrics:
    available = ", ".join(sorted(self._metrics)) or "<none>"
    raise KeyError(f"Metric '{name}' not registered. Available: {available}")
""")
    fixture = node_with(named_test(test, "test_unknown_metric_lists_available"), """
with pytest.raises(KeyError, match="Available: a"):
    registry.compute(["missing"])
""")
    registration = node_with(named_test(test, "test_unknown_metric_lists_available"), 'registry = MetricRegistry({"a": lambda: 1.0})')
    return (source.body[-1].lineno, fixture.body[0].lineno) if source and fixture and registration and registration.lineno < fixture.lineno else None


def validate_vector(sources, impl, test):
    if not qualified_import(test, "VectorDBClient", "nexa_inference.spectral.vector_db.VectorDBClient"):
        return None
    method = definition(impl, "_ensure_collection", "VectorDBClient")
    if not method:
        return None
    for block in method.body:
        if not isinstance(block, ast.Try) or len(block.handlers) != 1:
            continue
        handler = block.handlers[0]
        guard = node_with(handler, """raise RuntimeError(f"Failed to initialize vector collection {self.collection_name!r}") from exc""")
        calls = {ast.unparse(n.func) for stmt in block.body for n in ast.walk(stmt) if isinstance(n, ast.Call)}
        if not guard or handler.name != "exc" or ast.unparse(handler.type) != "Exception" or not {"self.client.create_collection", "self.client.get_collections"} <= calls:
            continue
        fixture = named_test(test, "test_vector_collection_initialization_failure_preserves_cause")
        exercise = node_with(fixture, """
with pytest.raises(RuntimeError, match="required_collection") as error:
    client._ensure_collection()
""")
        origin = node_with(fixture, 'original = OSError("transport unavailable")')
        binding = node_with(fixture, 'client = VectorDBClient.__new__(VectorDBClient)')
        assertion = node_with(fixture, "assert error.value.__cause__ is original")
        if exercise and origin and binding and assertion and binding.lineno < exercise.lineno < assertion.lineno:
            return guard.lineno, assertion.lineno
    return None


def validate_launch(sources, impl, test):
    public = sources.load(PurePosixPath("nexa_train/distributed.py"))
    session = sources.load(PurePosixPath("nexa_train/core/training/session.py"))
    if (not qualified_import(public, "run_distributed_training", "nexa_train.core.training.session.run_distributed_training")
            or not qualified_import(session, "launch_local_strict", "nexa_train.core.training.distributed.launch_local_strict")
            or not qualified_import(test, "run_distributed_training", "nexa_train.distributed.run_distributed_training")):
        return None
    route = definition(session, "run_distributed_training")
    if not route:
        return None
    forwards = [call for call in local_nodes(route) if isinstance(call, ast.Call)
                and ast.unparse(call.func) == "launch_local_strict"
                and any(k.arg == "failure_root" and ast.unparse(k.value) == "failure_root" for k in call.keywords)]
    source = definition(impl, "launch_local_strict")
    guard = node_with(source, "failure_root.mkdir(parents=True, exist_ok=False)")
    fixture = node_with(named_test(test, "test_stale_failure_directory_rejected_before_launch"), """
with pytest.raises(FileExistsError):
    run_distributed_training(policy(), _fail, str(tmp_path), failure_root=tmp_path)
""")
    spawn = [n for n in local_nodes(source) if isinstance(n, ast.Call) and ast.unparse(n.func) == "mp.spawn"] if source else []
    if len(forwards) == 1 and len(spawn) == 1 and guard and fixture and guard.lineno < spawn[0].lineno:
        return guard.lineno, fixture.body[0].lineno
    return None


def validate_probe(sources, impl, test):
    if not qualified_import(test, "inspect_container_state", "nexa_compute.runtime.host.inspect_container_state"):
        return None
    source = node_with(definition(impl, "inspect_container_state"), """
if result.returncode != 0:
    error = result.stderr.lower()
    absent = result.returncode == 1 and any(
        f"no such {kind}: {container_id}".lower() in error for kind in ("container", "object")
    )
    return ("missing" if absent else "unknown"), None
""")
    fixture = named_test(test, "test_container_probe_does_not_confuse_failure_with_absence")
    assertion = node_with(fixture, 'assert inspect_container_state(ProbeRunner(code, error), "container-123") == ("unknown", None)')
    runner = node_with(definition(test, "run", "ProbeRunner"), 'return CommandResult(tuple(args), self.code, "", self.error)')
    if source and assertion and runner:
        rows = [n for decorator in fixture.decorator_list
                if isinstance(decorator, ast.Call) and ast.unparse(decorator.func) == "pytest.mark.parametrize"
                and len(decorator.args) == 2 and ast.unparse(decorator.args[0]) == "('code', 'error')"
                for n in ast.walk(decorator.args[1])
                if isinstance(n, ast.Tuple) and ast.unparse(n) == "(1, 'Cannot connect to the Docker daemon')"]
        if len(rows) == 1:
            return source.body[-1].lineno, rows[0].lineno
    return None


def validate_checkpoint(sources, impl, test):
    public = sources.load(PurePosixPath("nexa_train/distributed.py"))
    session = sources.load(PurePosixPath("nexa_train/core/training/session.py"))
    if (not qualified_import(public, "run_distributed_training", "nexa_train.core.training.session.run_distributed_training")
            or not qualified_import(test, "run_distributed_training", "nexa_train.distributed.run_distributed_training")
            or not qualified_import(test, "torch", "torch")):
        return None
    guard = node_with(definition(impl, "_model_state"), """
if any(module._non_persistent_buffers_set for module in model.modules()):
    raise ValueError("non-persistent buffers are not qualified for exact recovery")
""")
    save = node_with(definition(impl, "save_training_checkpoint"), "model, state = _model_state(model)")
    restore = node_with(definition(impl, "restore_training_checkpoint"), "model, target = _model_state(model)")
    public_save = definition(session, "save_checkpoint", "TrainingContext")
    public_restore = definition(session, "restore_checkpoint", "TrainingContext")
    if not (guard and save and restore and public_save and public_restore):
        return None
    for method, target in ((public_save, "save_training_checkpoint"), (public_restore, "restore_training_checkpoint")):
        route = node_with(method, f"from .recovery import {target}")
        returned = method.body[-1]
        if not (route and isinstance(returned, ast.Return) and isinstance(returned.value, ast.Call)
                and ast.unparse(returned.value.func) == target and len(returned.value.args) >= 3
                and ast.unparse(returned.value.args[2]) == "model"):
            return None
    fixture = named_test(test, "test_nonpersistent_model_state_is_rejected")
    if fixture is None:
        return None
    worker = next((n for n in fixture.body if isinstance(n, ast.FunctionDef) and n.name == "worker"), None)
    launch = node_with(fixture, "run_distributed_training(DistributedTrainingSpec(1, 2, 1), worker)")
    context = node_with(definition(session, "_training_worker"), "worker(TrainingContext(context, spec), *args)")
    registration = node_with(worker, 'model.register_buffer("hidden", torch.ones(1), persistent=False)')
    if not (registration and launch and context):
        return None
    for block in worker.body:
        if (isinstance(block, ast.With) and len(block.items) == len(block.body) == 1
                and ast.unparse(block.items[0].context_expr) == "pytest.raises(ValueError, match='non-persistent')"
                and isinstance(block.body[0], ast.Expr) and isinstance(block.body[0].value, ast.Call)):
            call = block.body[0].value
            if (registration.lineno < block.lineno and ast.unparse(call.func) == "context.save_checkpoint"
                    and len(call.args) >= 2 and ast.unparse(call.args[1]) == "model"):
                return guard.body[0].lineno, registration.lineno
    return None


RULES = (
    ({"rubric", "direction", "sideway"}, "nexa_evals/core/judge.py", "tests/evals/test_evals_core.py", validate_rubric,
     "The rubric guard accepts only min and max. The test supplies sideways.", False),
    ({"metric", "available", "unknown"}, "nexa_evals/core/metrics.py", "tests/evals/test_evals_core.py", validate_metric,
     "The missing-metric branch formats the registered names. The test requests a missing metric.", False),
    ({"vector", "collection", "original", "error"}, "nexa_inference/spectral/vector_db.py", "tests/inference/test_required_capability_failures.py", validate_vector,
     "The collection guard raises from the original exception. The regression checks object identity.", False),
    ({"distributed", "failure", "directory", "existing"}, "nexa_train/core/training/distributed.py", "tests/training/test_distributed_interface.py", validate_launch,
     "The launcher creates the supplied failure directory before spawning workers, with exist_ok=False. The test supplies an existing directory.", False),
    ({"exact", "checkpoint", "recovery", "buffer"}, "nexa_train/core/training/recovery.py", "tests/training/test_shared_checkpoint.py", validate_checkpoint,
     "The code contradicts the premise. Exact save and restore use the guard that rejects non-persistent buffers. The test registers such a buffer and expects save to raise.", True),
    ({"container", "probe", "missing", "docker", "daemon"}, "nexa_compute/runtime/host.py", "tests/runtime/test_runtime_probe_failures.py", validate_probe,
     "The code contradicts the premise. A failed connection lacks explicit container absence, so the probe reports unknown. The test supplies the daemon connection error.", True),
)


def contract_candidates(sources, query):
    topic = tokens(query.lower())
    for required, impl_path, test_path, verify, reason, contradiction in RULES:
        if not required <= topic or not re.search(r"\b(?:test|regression)\b", query, re.I):
            continue
        if contradiction:
            claim, _, citation = query.strip().partition("?")
            if not re.fullmatch(
                r"\s*(?:cite|show) (?:the )?(?:guard|branch) and (?:the )?(?:test|regression)(?: that (?:registers|supplies) [a-z -]+)?\.?",
                citation, re.I,
            ):
                continue
            patterns = {
                validate_probe: (
                    r"(?:can|does) (?:the )?container probe (?:report (?:it |the container )?missing when docker "
                    r"(?:cannot|can’t|can't) connect to the daemon|classify a docker daemon connection failure as missing)"
                ),
                validate_checkpoint: r"can exact checkpoint recovery (?:accept|handle) (?:a )?model with (?:a )?non[- ]persistent buffer",
            }
            if not re.fullmatch(patterns[verify], claim, re.I):
                continue
        impl, test = sources.load(PurePosixPath(impl_path)), sources.load(PurePosixPath(test_path))
        if impl is None or not qualified_import(test, "pytest", "pytest"):
            continue
        anchors = verify(sources, impl, test)
        if anchors:
            rows = [(os.fsencode(path), data[0], "text", "", line, line, data[1][line - 1])
                    for path, data, line in zip((impl_path, test_path), (impl, test), anchors, strict=True)]
            return rows, reason, contradiction
    return None
