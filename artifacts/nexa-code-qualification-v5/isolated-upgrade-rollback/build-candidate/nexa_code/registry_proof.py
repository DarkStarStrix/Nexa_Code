"""Resolve the spectral constructor's registry lookup at an indexed snapshot."""

import ast
from pathlib import PurePosixPath

from .behavior_relationships import expression, match
from .pairing import bindings, dotted
from .receivers import imported_class


def _class_method(cls, path, name):
    if cls.bases or cls.keywords or cls.decorator_list or name not in bindings(cls, path)[1]:
        return None
    return next((node for node in cls.body if isinstance(node, ast.FunctionDef)
                 and node.name == name and not node.decorator_list), None)


def _body(fn):
    return fn.body[1:] if ast.get_docstring(fn) else fn.body


def _registry_owner(sources, exported):
    if exported != "nexa_models.DEFAULT_MODEL_REGISTRY":
        return None
    public = sources.load(PurePosixPath("nexa_models/__init__.py"))
    if not public or public[3].get("import_module") != "importlib.import_module":
        return None
    lazy = next((node for node in public[2].body if isinstance(node, ast.FunctionDef)
                 and node.name == "__getattr__" and not node.decorator_list), None)
    expected = expression("""
def __getattr__(name: str) -> Any:
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module("nexa_models.reference"), name)
    globals()[name] = value
    return value
""")[0]
    if not lazy or "__getattr__" not in public[4] or not match(expected, lazy, {}):
        return None
    if {"getattr", "globals", "DEFAULT_MODEL_REGISTRY"} & public[5]:
        return None
    exports = next((node.value for node in public[2].body if isinstance(node, ast.Assign)
                    and len(node.targets) == 1 and dotted(node.targets[0]) == "__all__"), None)
    if ("__all__" not in public[4] or not isinstance(exports, ast.List)
            or not any(isinstance(item, ast.Constant) and item.value == "DEFAULT_MODEL_REGISTRY"
                       for item in exports.elts)):
        return None
    reference = sources.load(PurePosixPath("nexa_models/reference/__init__.py"))
    origin = reference[3].get("DEFAULT_MODEL_REGISTRY") if reference else None
    if not origin or not origin.endswith(".DEFAULT_MODEL_REGISTRY"):
        return None
    module = origin.rsplit(".", 1)[0]
    path = PurePosixPath(*module.split(".")).with_suffix(".py")
    owner = sources.load(path)
    if not owner or "DEFAULT_MODEL_REGISTRY" not in owner[4] or "KeyError" in owner[5]:
        return None
    instance = expression("DEFAULT_MODEL_REGISTRY = ModelRegistry()")[0]
    if not any(match(instance, node, {}) for node in owner[2].body):
        return None
    return imported_class(sources, module + ".ModelRegistry", follow_export=False)


def registry_witness(sources, path, source, test):
    captures = {}
    if not match(expression("""
CAP_PATH = tmp_path / "model.pt"
torch.save({"model_config": {"name": "unknown"}, "state_dict": {}}, CAP_PATH)
with pytest.raises(KeyError, match="Unknown model 'unknown'"):
    CAP_CLASS(CAP_PATH, device="cpu")
"""), test.body, captures):
        return None
    constructor = dotted(captures["CAP_CLASS"][1])
    local = bindings(test, path)[2]
    if ({"torch", "pytest", "KeyError", constructor} & local or "KeyError" in source[5]
            or source[3].get("torch") != "torch" or source[3].get("pytest") != "pytest"):
        return None
    target = source[3].get(constructor)
    found = imported_class(sources, target) if target else None
    if not found:
        return None
    model_path, cls = found
    init = _class_method(cls, model_path, "__init__")
    loader = _class_method(cls, model_path, "_load_model")
    if not init or not loader:
        return None
    if not match(expression("""
self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
self.embedding_dim = embedding_dim
self.model = self._load_model(checkpoint_path, config_path)
"""), _body(init)[:3], {}):
        return None
    code = _body(loader)
    if not match(expression("""
checkpoint = torch.load(checkpoint_path, map_location=self.device, weights_only=True)
"""), code[:1], {}) or len(code) < 4:
        return None
    branch = code[1]
    if not (isinstance(branch, ast.If)
            and match(ast.parse('"model_config" in checkpoint', mode="eval").body, branch.test, {})
            and match(expression('model_config = checkpoint["model_config"]'), branch.body, {})):
        return None
    if not match(expression("""
model_name = model_config.get("name", "transformer_encoder")
model = DEFAULT_MODEL_REGISTRY.build(
    ModelConfig(name=model_name, parameters=model_config.get("parameters", {}))
)
"""), code[2:4], {}):
        return None
    imports = sources.load(model_path)[3]
    if (imports.get("torch") != "torch" or imports.get("ModelConfig") != "nexa_compute.config.schema.ModelConfig"
            or {"DEFAULT_MODEL_REGISTRY", "ModelConfig", "torch"} & bindings(loader, model_path)[2]):
        return None
    registry = _registry_owner(sources, imports.get("DEFAULT_MODEL_REGISTRY"))
    if not registry:
        return None
    impl, owner_cls = registry
    build = _class_method(owner_cls, impl, "build")
    if not build or not match(expression("""
if config.name not in self._builders:
    raise KeyError(f"Unknown model '{config.name}'. Registered: {list(self._builders)}")
return self._builders[config.name](config)
"""), _body(build), {}):
        return None
    data = sources.load(impl)
    return (impl, data[0], data[1], build), test.body[2].lineno, _body(build)[0].body[0].lineno
