import ast
import subprocess
from pathlib import PurePosixPath

from nexa_code.pairing import Sources, parse_source
from nexa_code.composed_proofs import broker, embedding, outbox, weighted

REPO = "/Users/allanmurimiwandia/Nexa_compute"
SHA = "ba09210c4385a6259c9b23dd65800cacad8029d0"


class GitSources(Sources):
    def __init__(self, change=None):
        self.cache = {}
        self.change = change

    def load(self, path):
        if path not in self.cache:
            process = subprocess.run(["git", "show", f"{SHA}:{path}"], cwd=REPO, capture_output=True, text=True)
            result = None
            if not process.returncode:
                body = process.stdout
                if self.change and str(path) == self.change[0]:
                    _, old, new = self.change
                    assert body.count(old) == 1, old
                    body = body.replace(old, new)
                result = ("fixture", *parse_source(path, body))
            self.cache[path] = result
        return self.cache[path]


def check(witness, path, name, changes, **kwargs):
    path = PurePosixPath(path)
    for change in [None] + changes:
        sources = GitSources(change)
        source = sources.load(path)
        test = next(n for n in source[2].body if isinstance(n, ast.FunctionDef) and n.name == name)
        result = witness(sources, path, source, test, **kwargs)
        assert bool(result) == (change is None), (name, change, result)
        print(name, "baseline proven" if change is None else f"mutation rejected {change[1]}")


inference_test = "tests/inference/test_scalar_batch_cardinality.py"
runtime = "nexa_inference/serving/runtime.py"
check(embedding, inference_test, "test_vector_output_is_one_embedding_only_for_one_input", [
    (inference_test, 'adapter.embed([[1, 2], [3, 4]])', 'adapter.embed([[1, 2]])'),
    (runtime, 'self._normalize_outputs(outputs, sample_count)', 'self._normalize_outputs(outputs, 1)'),
])
evals_test = "tests/evals/test_bootstrap_estimators.py"
aggregate = "nexa_evals/core/aggregate.py"
check(weighted, evals_test, "test_rate_bootstrap_uses_same_weights_as_point", [
    (evals_test, 'assert result.value == 50 / 59', 'assert result.value == 0.1'),
    (aggregate, 'samples = [reduce(', 'samples = [mean('),
])
lease_test = "tests/workflows/test_resource_lease_ownership.py"
control = "nexa_compute/workflows/control_plane.py"
check(broker, lease_test, "test_late_release_cannot_revoke_replacement_or_other_expired_owner", [
    (lease_test, '    broker.release(inventory, first.lease_id)', '    broker.release(inventory, replacement.lease_id)'),
    (control, 'lease.allocation.lease_id != lease_id', 'lease.allocation.lease_id == lease_id'),
    (control, 'return self.root / f"{hashlib.sha256(inventory.host.encode()).hexdigest()[:16]}.json"', 'return self.root / "other.json"'),
], unknown=False)
infra_test = "tests/infra/test_bounded_mirror.py"
outbox_src = "nexa_infra/experiments/outbox.py"
check(outbox, infra_test, "test_bounded_priority_retains_old_work_and_eventual_full_drain", [
    (infra_test, 'transport, maximum_items=4, priority_sources=', 'transport, workers=2, maximum_items=4, priority_sources='),
    (outbox_src, 'preferred[:priority_count] + ordinary + preferred[priority_count:]', 'preferred + ordinary'),
    (outbox_src, 'pending = pending[:maximum_items]', 'pending = pending[:maximum_items + 1]'),
])
