from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


APP_NAME = "lab-memory-mcp"
DEFAULT_CONFIG_PATH = Path.home() / ".config" / APP_NAME / "config.yml"
DEFAULT_DATA_DIR = Path.home() / ".local" / "share" / APP_NAME
DEFAULT_DB_PATH = DEFAULT_DATA_DIR / "index.sqlite"
DEFAULT_OBSIDIAN_PATH = Path.home() / "LabMemoryObsidianExport"
DEFAULT_SOURCES_PATH = Path.home() / ".config" / APP_NAME / "sources.yml"
DEFAULT_NODES_PATH = Path.home() / ".config" / APP_NAME / "nodes.yml"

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

SUPPORTED_EXTS = {
    ".md",
    ".markdown",
    ".txt",
    ".rst",
    ".json",
    ".yaml",
    ".yml",
    ".pdf",
    ".ipynb",
}


@dataclass(frozen=True)
class RegistrySource:
    name: str
    path: Path
    kind: str = "documents"
    tags: list[str] = field(default_factory=list)
    index: bool = True
    read_only: bool = True


@dataclass(frozen=True)
class RegistryNode:
    name: str
    kind: str
    address: str = "local"
    roles: list[str] = field(default_factory=list)
    mount: Path | None = None


@dataclass(frozen=True)
class LabMemoryConfig:
    roots: list[Path] = field(default_factory=list)
    sources: list[RegistrySource] = field(default_factory=list)
    nodes: list[RegistryNode] = field(default_factory=list)
    db_path: Path = DEFAULT_DB_PATH
    obsidian_export_path: Path = DEFAULT_OBSIDIAN_PATH
    max_file_bytes: int = 25 * 1024 * 1024
    chunk_chars: int = 3_500
    ignore_dirs: set[str] = field(default_factory=lambda: set(DEFAULT_IGNORE_DIRS))
    ignore_names: set[str] = field(default_factory=lambda: set(DEFAULT_IGNORE_NAMES))
    ignore_exts: set[str] = field(default_factory=lambda: set(DEFAULT_IGNORE_EXTS))
    supported_exts: set[str] = field(default_factory=lambda: set(SUPPORTED_EXTS))
    localhost_host: str = "127.0.0.1"
    localhost_port: int = 8765
    code_index_path: Path | None = None

    @property
    def data_dir(self) -> Path:
        return self.db_path.parent


def default_roots() -> list[Path]:
    candidates = [
        Path.home() / "Documents",
        Path.home() / "Nexa_compute" / "docs",
        Path.home() / "Nexa_compute" / "nexa_data" / "reports",
        Path.home() / "Nexa_compute" / "nexa_research" / "reports",
        Path.home() / "PyC" / "PyC" / "docs",
        Path.home() / "auto_research",
    ]
    return [p for p in candidates if p.exists()]


def default_config_text() -> str:
    roots = "\n".join(f"  - {p}" for p in default_roots())
    if not roots:
        roots = f"  - {Path.home() / 'Documents'}"
    return f"""# Lab Memory MCP local-only configuration.
# Only paths listed under roots are indexed.
roots:
{roots}

sources_path: {DEFAULT_SOURCES_PATH}
nodes_path: {DEFAULT_NODES_PATH}

db_path: {DEFAULT_DB_PATH}
obsidian_export_path: {DEFAULT_OBSIDIAN_PATH}
max_file_bytes: {25 * 1024 * 1024}
chunk_chars: 3500
localhost_host: 127.0.0.1
localhost_port: 8765

ignore_dirs:
  - .git
  - .venv
  - __pycache__
  - node_modules
  - build
  - dist
  - target

ignore_names:
  - .env
  - .env.local
  - id_rsa
  - id_ed25519
"""


def default_sources_text() -> str:
    return f"""# Named local/NAS sources. Add mounted NAS paths here when available.
sources:
  - name: documents
    path: {Path.home() / 'Documents'}
    kind: documents
    tags: local,docs
    index: true
    read_only: true
  - name: nexa_docs
    path: {Path.home() / 'Nexa_compute' / 'docs'}
    kind: repository_docs
    tags: nexa,repo,docs
    index: true
    read_only: true
  - name: pyc_docs
    path: {Path.home() / 'PyC' / 'PyC' / 'docs'}
    kind: repository_docs
    tags: pyc,repo,docs
    index: true
    read_only: true
  # Example NAS source for later:
  # - name: nas_papers
  #   path: /Volumes/LabNAS/LabMemory/raw/papers
  #   kind: papers
  #   tags: nas,papers
  #   index: true
  #   read_only: true
"""


def default_nodes_text() -> str:
    return f"""# Private lab node registry. This is descriptive/health-check metadata only.
nodes:
  - name: macbook_air_m4
    kind: dev_machine
    address: local
    roles: control,indexing,mcp_client
  - name: nas
    kind: storage
    address: local_mount
    roles: canonical_storage,archive
    mount: /Volumes/LabNAS
  - name: gpu_rack
    kind: gpu_worker
    address: gpu-rack.local
    roles: training,inference,embeddings
  - name: workstation
    kind: workstation
    address: workstation.local
    roles: builds,preprocessing,indexing
"""


def ensure_default_config(path: Path = DEFAULT_CONFIG_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(default_config_text(), encoding="utf-8")
    if path == DEFAULT_CONFIG_PATH:
        ensure_registry_files(DEFAULT_SOURCES_PATH, DEFAULT_NODES_PATH)
    return path


def ensure_registry_files(
    sources_path: Path = DEFAULT_SOURCES_PATH, nodes_path: Path = DEFAULT_NODES_PATH
) -> tuple[Path, Path]:
    sources_path.parent.mkdir(parents=True, exist_ok=True)
    nodes_path.parent.mkdir(parents=True, exist_ok=True)
    if not sources_path.exists():
        sources_path.write_text(default_sources_text(), encoding="utf-8")
    if not nodes_path.exists():
        nodes_path.write_text(default_nodes_text(), encoding="utf-8")
    return sources_path, nodes_path


def load_config(path: Path | None = None) -> LabMemoryConfig:
    config_path = path or DEFAULT_CONFIG_PATH
    if not config_path.exists():
        ensure_default_config(config_path)
    raw = _parse_simple_yaml(config_path.read_text(encoding="utf-8"))

    roots = [Path(os.path.expanduser(str(p))).resolve() for p in raw.get("roots", default_roots())]
    sources_path = Path(os.path.expanduser(str(raw.get("sources_path", DEFAULT_SOURCES_PATH)))).resolve()
    nodes_path = Path(os.path.expanduser(str(raw.get("nodes_path", DEFAULT_NODES_PATH)))).resolve()
    ensure_registry_files(sources_path, nodes_path)
    sources = load_sources(sources_path)
    nodes = load_nodes(nodes_path)
    for source in sources:
        if source.index and source.path not in roots:
            roots.append(source.path)
    db_path = Path(os.path.expanduser(str(raw.get("db_path", DEFAULT_DB_PATH)))).resolve()
    obsidian_path = Path(
        os.path.expanduser(str(raw.get("obsidian_export_path", DEFAULT_OBSIDIAN_PATH)))
    ).resolve()

    ignore_dirs = set(DEFAULT_IGNORE_DIRS)
    ignore_dirs.update(str(v) for v in raw.get("ignore_dirs", []))
    ignore_names = set(DEFAULT_IGNORE_NAMES)
    ignore_names.update(str(v) for v in raw.get("ignore_names", []))
    ignore_exts = set(DEFAULT_IGNORE_EXTS)
    ignore_exts.update(str(v).lower() for v in raw.get("ignore_exts", []))

    return LabMemoryConfig(
        roots=roots,
        sources=sources,
        nodes=nodes,
        db_path=db_path,
        code_index_path=Path(os.path.expanduser(str(raw["code_index_path"]))) if raw.get("code_index_path") else None,
        obsidian_export_path=obsidian_path,
        max_file_bytes=int(raw.get("max_file_bytes", 25 * 1024 * 1024)),
        chunk_chars=int(raw.get("chunk_chars", 3_500)),
        ignore_dirs=ignore_dirs,
        ignore_names=ignore_names,
        ignore_exts=ignore_exts,
        localhost_host=str(raw.get("localhost_host", "127.0.0.1")),
        localhost_port=int(raw.get("localhost_port", 8765)),
    )


def load_sources(path: Path = DEFAULT_SOURCES_PATH) -> list[RegistrySource]:
    raw = _parse_simple_yaml_records(path.read_text(encoding="utf-8"), "sources") if path.exists() else []
    return [
        RegistrySource(
            name=str(item["name"]),
            path=Path(os.path.expanduser(str(item["path"]))).resolve(),
            kind=str(item.get("kind", "documents")),
            tags=_split_csv(item.get("tags", "")),
            index=_coerce_bool(item.get("index", True)),
            read_only=_coerce_bool(item.get("read_only", True)),
        )
        for item in raw
        if item.get("name") and item.get("path")
    ]


def load_nodes(path: Path = DEFAULT_NODES_PATH) -> list[RegistryNode]:
    raw = _parse_simple_yaml_records(path.read_text(encoding="utf-8"), "nodes") if path.exists() else []
    return [
        RegistryNode(
            name=str(item["name"]),
            kind=str(item.get("kind", "node")),
            address=str(item.get("address", "local")),
            roles=_split_csv(item.get("roles", "")),
            mount=Path(os.path.expanduser(str(item["mount"]))).resolve() if item.get("mount") else None,
        )
        for item in raw
        if item.get("name")
    ]


def _parse_simple_yaml(text: str) -> dict[str, Any]:
    """Parse the tiny YAML subset used by the default config.

    This intentionally avoids a PyYAML dependency. It supports top-level scalar
    keys and top-level lists written as:

      key:
        - value
    """
    result: dict[str, Any] = {}
    current_list: str | None = None

    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        stripped = line.strip()
        if stripped.startswith("- "):
            if current_list is not None:
                result.setdefault(current_list, []).append(_coerce_scalar(stripped[2:].strip()))
            continue
        current_list = None
        if ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value == "":
            result[key] = []
            current_list = key
        else:
            result[key] = _coerce_scalar(value)
    return result


def _parse_simple_yaml_records(text: str, root_key: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    in_root = False
    current: dict[str, Any] | None = None
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        stripped = line.strip()
        if stripped == f"{root_key}:":
            in_root = True
            continue
        if not in_root:
            continue
        if stripped.startswith("- "):
            if current:
                records.append(current)
            current = {}
            remainder = stripped[2:].strip()
            if remainder and ":" in remainder:
                key, value = remainder.split(":", 1)
                current[key.strip()] = _coerce_scalar(value.strip())
            continue
        if current is not None and ":" in stripped:
            key, value = stripped.split(":", 1)
            current[key.strip()] = _coerce_scalar(value.strip())
    if current:
        records.append(current)
    return records


def _coerce_scalar(value: str) -> Any:
    value = value.strip().strip('"').strip("'")
    if value.lower() in {"true", "false"}:
        return value.lower() == "true"
    try:
        return int(value)
    except ValueError:
        return value


def _coerce_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in {"false", "0", "no", "off"}


def _split_csv(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [part.strip() for part in str(value).split(",") if part.strip()]
