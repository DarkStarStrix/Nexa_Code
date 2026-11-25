"""Standalone repository allowlist and local cache configuration."""
from __future__ import annotations
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_CONFIG_PATH = Path.home() / ".config/nexa-code/config.toml"
DEFAULT_DATA_DIR = Path.home() / ".local/share/nexa-code"

DEFAULT_IGNORE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".cache",
    "node_modules",
    "dist",
    "build",
    "target",
    ".next",
    ".turbo",
    ".gradle",
    ".idea",
    ".vscode",
}

DEFAULT_IGNORE_NAMES = {
    ".env",
    ".env.local",
    ".envrc",
    "id_rsa",
    "id_ed25519",
    "known_hosts",
}

DEFAULT_IGNORE_EXTS = {
    ".bin",
    ".dylib",
    ".so",
    ".a",
    ".o",
    ".pyc",
    ".pyo",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".mp4",
    ".mov",
    ".mp3",
    ".wav",
    ".zip",
    ".tar",
    ".gz",
    ".xz",
    ".zst",
    ".gguf",
    ".ggml",
    ".safetensors",
    ".pt",
    ".pth",
    ".onnx",
}


@dataclass(frozen=True)
class RegistrySource:
    name: str
    path: Path
    kind: str = "repository"


@dataclass(frozen=True)
class DiagnosticCatalog:
    path: Path
    public_key: Path
    public_key_sha256: str


@dataclass(frozen=True)
class ProofReview:
    path: Path
    public_key: Path
    public_key_sha256: str


@dataclass(frozen=True)
class CodeConfig:
    sources: list[RegistrySource] = field(default_factory=list)
    default_repo: str | None = None
    # Reserved legacy document-store identity: prevents cache collisions during migration.
    # Nexa_Code never opens or creates this file.
    db_path: Path = DEFAULT_DATA_DIR / "reserved.sqlite"
    code_index_path: Path | None = None
    max_file_bytes: int = 25 * 1024 * 1024
    ignore_dirs: set[str] = field(default_factory=lambda: set(DEFAULT_IGNORE_DIRS))
    ignore_names: set[str] = field(default_factory=lambda: set(DEFAULT_IGNORE_NAMES))
    ignore_exts: set[str] = field(default_factory=lambda: set(DEFAULT_IGNORE_EXTS))
    diagnostic_catalog: DiagnosticCatalog | None = None
    proof_review: ProofReview | None = None


def signed_file(raw, field, kind):
    if raw is None:
        return None
    if (not isinstance(raw, dict) or set(raw) != {"path", "public_key", "public_key_sha256"}
            or not all(isinstance(value, str) for value in raw.values())):
        raise ValueError(f"{field} requires path, public_key and public_key_sha256")
    path, key = (Path(raw[name]).expanduser() for name in ("path", "public_key"))
    digest = raw["public_key_sha256"]
    if not path.is_absolute() or not key.is_absolute() or len(digest) != 64 or any(
        char not in "0123456789abcdef" for char in digest
    ):
        raise ValueError(f"{field} requires absolute paths and a lowercase SHA-256 digest")
    return kind(path, key, digest)

def find_source(config: CodeConfig, name: str) -> RegistrySource:
    for source in config.sources:
        if source.name == name:
            return source
    raise ValueError(f"Unknown repository: {name}. Registered repositories: " + ", ".join(s.name for s in config.sources))

def load_config(path: Path | None = None) -> CodeConfig:
    path = path or Path(os.environ.get("NEXA_CODE_CONFIG", DEFAULT_CONFIG_PATH)).expanduser()
    with path.open("rb") as stream:
        raw = tomllib.load(stream)
    allowed = {"default_repo", "code_index_path", "max_file_bytes", "ignore_dirs", "ignore_names",
               "ignore_exts", "repositories", "diagnostic_catalog", "proof_review"}
    if raw.keys() - allowed:
        raise ValueError("Unknown configuration fields: " + ", ".join(sorted(raw.keys() - allowed)))
    sources = []
    for name, item in raw.get("repositories", {}).items():
        if not isinstance(item, dict) or set(item) != {"path"} or not isinstance(item["path"], str):
            raise ValueError(f"Repository {name} requires exactly one path")
        root = Path(item["path"]).expanduser()
        if not root.is_absolute():
            raise ValueError("Repository paths must be absolute")
        sources.append(RegistrySource(name, root))
    default = raw.get("default_repo")
    if default is not None and (not isinstance(default, str) or default not in {s.name for s in sources}):
        raise ValueError("default_repo must name a registered repository")
    size = raw.get("max_file_bytes", 25 * 1024 * 1024)
    if type(size) is not int or size < 1:
        raise ValueError("max_file_bytes must be a positive integer")
    policy = {}
    for key, defaults in (("ignore_dirs", DEFAULT_IGNORE_DIRS), ("ignore_names", DEFAULT_IGNORE_NAMES), ("ignore_exts", DEFAULT_IGNORE_EXTS)):
        extra = raw.get(key, [])
        if not isinstance(extra, list) or any(not isinstance(v, str) for v in extra):
            raise ValueError(f"{key} must be an array of strings")
        policy[key] = defaults | {v.lower() if key == "ignore_exts" else v for v in extra}
    cache = raw.get("code_index_path")
    if cache is not None and (not isinstance(cache, str) or not Path(cache).expanduser().is_absolute()):
        raise ValueError("code_index_path must be absolute")
    catalog = signed_file(raw.get("diagnostic_catalog"), "diagnostic_catalog", DiagnosticCatalog)
    review = signed_file(raw.get("proof_review"), "proof_review", ProofReview)
    if review and (not catalog or review.public_key_sha256 == catalog.public_key_sha256):
        raise ValueError("proof_review requires a catalog and a separate reviewer key")
    return CodeConfig(sources=sources, default_repo=default, max_file_bytes=size,
                      code_index_path=Path(cache).expanduser() if cache else None,
                      diagnostic_catalog=catalog, proof_review=review, **policy)
