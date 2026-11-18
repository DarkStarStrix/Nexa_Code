"""Challenge the witness with single changes to committed source in memory."""
import ast
from pathlib import PurePosixPath
import subprocess

from nexa_code.pairing import parse_source
from nexa_code.registry_proof import registry_witness

REPO = "/Users/allanmurimiwandia/Nexa_compute"
SHA = "ba09210c4385a6259c9b23dd65800cacad8029d0"
TEST = "tests/inference/test_shared_model_registry.py"


class Sources:
    def __init__(self, mutation=None):
        self.mutation = mutation

    def load(self, path):
        obj = SHA + ":" + str(path)
        result = subprocess.run(["git", "show", obj], cwd=REPO, capture_output=True, text=True)
        if result.returncode:
            return None
        text = result.stdout
        if self.mutation and str(path) == self.mutation[0]:
            _, old, new = self.mutation
            assert text.count(old) == 1
            text = text.replace(old, new)
        blob = subprocess.check_output(["git", "rev-parse", obj], cwd=REPO, text=True).strip()
        return (blob, *parse_source(path, text))


def run(mutation=None):
    sources = Sources(mutation)
    path = PurePosixPath(TEST)
    data = sources.load(path)
    fn = next(n for n in data[2].body if isinstance(n, ast.FunctionDef)
              and n.name == "test_unknown_architecture_fails_explicitly")
    return registry_witness(sources, path, data, fn)


assert run() is not None
for mutation in (
    (TEST, 'EmbeddingEngine(checkpoint, device="cpu")', 'EmbeddingEngine(tmp_path, device="cpu")'),
    (TEST, "pytest.raises(KeyError,", "pytest.raises(ValueError,"),
    ("nexa_models/__init__.py", 'import_module("nexa_models.reference")', 'import_module("another.registry")'),
    ("nexa_inference/spectral/embedding.py", "ModelConfig(name=model_name,", 'ModelConfig(name="mlp",'),
    ("nexa_models/reference/base.py", "if config.name not in self._builders:", "if config.name in self._builders:"),
):
    assert run(mutation) is None, mutation
    print("Rejected mutation", mutation[0], mutation[1])
