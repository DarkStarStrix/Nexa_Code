from __future__ import annotations

import json
import os
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .config import LabMemoryConfig, RegistryNode, RegistrySource
from .ingest import iter_files, should_skip_file
from .storage import KnowledgeStore


MANIFEST_NAME = ".labmanifest.json"


def list_registered_sources(config: LabMemoryConfig, store: KnowledgeStore) -> list[dict[str, Any]]:
    return [source_health(config, store, source.name) for source in config.sources]


def list_registered_nodes(config: LabMemoryConfig) -> list[dict[str, Any]]:
    return [node_health(config, node.name) for node in config.nodes]


def find_source(config: LabMemoryConfig, name: str) -> RegistrySource:
    for source in config.sources:
        if source.name == name:
            return source
    raise KeyError(f"Unknown source: {name}")


def find_node(config: LabMemoryConfig, name: str) -> RegistryNode:
    for node in config.nodes:
        if node.name == name:
            return node
    raise KeyError(f"Unknown node: {name}")


def source_health(config: LabMemoryConfig, store: KnowledgeStore, name: str) -> dict[str, Any]:
    source = find_source(config, name)
    path = source.path.expanduser().resolve()
    exists = path.exists()
    mounted = is_mount_available(path)
    indexed = _indexed_under(store, path)
    file_count = 0
    indexable_count = 0
    total_bytes = 0
    manifest_path = path / MANIFEST_NAME if path.is_dir() else path.with_name(MANIFEST_NAME)
    if exists:
        for file_path in iter_files(path, config) if path.is_dir() else [path]:
            file_count += 1
            try:
                total_bytes += file_path.stat().st_size
            except OSError:
                pass
            if not should_skip_file(file_path, config):
                indexable_count += 1
    return {
        "name": source.name,
        "kind": source.kind,
        "path": str(path),
        "tags": source.tags,
        "index": source.index,
        "read_only": source.read_only,
        "exists": exists,
        "mounted": mounted,
        "file_count": file_count,
        "indexable_count": indexable_count,
        "total_bytes": total_bytes,
        "indexed_sources": indexed["sources"],
        "indexed_chunks": indexed["chunks"],
        "last_indexed_at": indexed["last_indexed_at"],
        "manifest_path": str(manifest_path),
        "manifest_exists": manifest_path.exists(),
    }


def node_health(config: LabMemoryConfig, name: str) -> dict[str, Any]:
    node = find_node(config, name)
    mount_exists = node.mount.exists() if node.mount else None
    return {
        "name": node.name,
        "kind": node.kind,
        "address": node.address,
        "roles": node.roles,
        "mount": str(node.mount) if node.mount else None,
        "mount_exists": mount_exists,
        "local": node.address in {"local", "local_mount", "127.0.0.1", "localhost"},
    }


def write_source_manifest(config: LabMemoryConfig, store: KnowledgeStore, name: str) -> dict[str, Any]:
    source = find_source(config, name)
    if not source.path.exists():
        raise FileNotFoundError(source.path)
    health = source_health(config, store, name)
    payload = {
        "schema": "lab-memory-source-manifest-v1",
        "generated_at": time.time(),
        "source": {
            "name": source.name,
            "kind": source.kind,
            "path": str(source.path),
            "tags": source.tags,
            "index": source.index,
            "read_only": source.read_only,
        },
        "health": health,
    }
    manifest_path = Path(health["manifest_path"])
    manifest_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"manifest_path": str(manifest_path), "source": source.name}


def all_allowlisted_paths(config: LabMemoryConfig) -> list[str]:
    paths = [str(path) for path in config.roots]
    for source in config.sources:
        if str(source.path) not in paths:
            paths.append(str(source.path))
    return paths


def is_mount_available(path: Path) -> bool:
    if not path.exists():
        return False
    parts = path.resolve().parts
    if len(parts) >= 3 and parts[1] == "Volumes":
        return Path(*parts[:3]).exists()
    return True


def _indexed_under(store: KnowledgeStore, path: Path) -> dict[str, Any]:
    path_str = str(path)
    like = path_str.rstrip("/") + "/%"
    row = store.conn.execute(
        """
        SELECT COUNT(DISTINCT s.id) AS source_count,
               COUNT(c.id) AS chunk_count,
               MAX(s.indexed_at) AS last_indexed_at
        FROM sources s
        LEFT JOIN chunks c ON c.source_id = s.id
        WHERE s.path = ? OR s.path LIKE ?
        """,
        (path_str, like),
    ).fetchone()
    return {
        "sources": int(row["source_count"] or 0),
        "chunks": int(row["chunk_count"] or 0),
        "last_indexed_at": row["last_indexed_at"],
    }


def serializable_config(config: LabMemoryConfig) -> dict[str, Any]:
    return {
        "roots": [str(path) for path in config.roots],
        "sources": [_source_dict(source) for source in config.sources],
        "nodes": [_node_dict(node) for node in config.nodes],
        "db_path": str(config.db_path),
        "obsidian_export_path": str(config.obsidian_export_path),
        "max_file_bytes": config.max_file_bytes,
        "chunk_chars": config.chunk_chars,
    }


def _source_dict(source: RegistrySource) -> dict[str, Any]:
    data = asdict(source)
    data["path"] = str(source.path)
    return data


def _node_dict(node: RegistryNode) -> dict[str, Any]:
    data = asdict(node)
    data["mount"] = str(node.mount) if node.mount else None
    return data
