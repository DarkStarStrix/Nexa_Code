from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from .config import LabMemoryConfig
from .lifecycle import lifecycle_status
from .registry import all_allowlisted_paths, list_registered_nodes, list_registered_sources
from .storage import KnowledgeStore
from .v3 import build_v3_spec


def management_status(config: LabMemoryConfig, store: KnowledgeStore) -> dict[str, Any]:
    return {
        "spec_version": "v3-foundation",
        "stats": store.stats(),
        "allowlisted_paths": all_allowlisted_paths(config),
        "sources": list_registered_sources(config, store),
        "nodes": list_registered_nodes(config),
        "storage": storage_status(config, store),
        "nas": nas_status(config),
        "lifecycle": lifecycle_status(config, store),
        "v3": build_v3_spec(config),
        "local_only": True,
    }


def storage_status(config: LabMemoryConfig, store: KnowledgeStore) -> dict[str, Any]:
    db_path = config.db_path
    db_exists = db_path.exists()
    local_root = config.data_dir
    local_usage = _disk_usage(local_root if local_root.exists() else Path.home())
    obsidian_path = config.obsidian_export_path
    return {
        "mode": "hybrid_foundation",
        "local_store": {
            "path": str(local_root),
            "exists": local_root.exists(),
            "db_path": str(db_path),
            "db_exists": db_exists,
            "db_size_bytes": db_path.stat().st_size if db_exists else 0,
            "usage": local_usage,
        },
        "obsidian_export": {
            "path": str(obsidian_path),
            "exists": obsidian_path.exists(),
        },
        "index": {
            "stats": store.stats(),
        },
    }


def nas_status(config: LabMemoryConfig) -> dict[str, Any]:
    nas_node = next((node for node in config.nodes if node.name == "nas" or node.kind in {"nas", "storage"}), None)
    mount = nas_node.mount if nas_node and nas_node.mount else Path("/Volumes/LabNAS")
    mounted = mount.exists()
    writable = os.access(mount, os.W_OK) if mounted else False
    usage = _disk_usage(mount) if mounted else None
    lab_memory_root = mount / "LabMemory"
    return {
        "name": nas_node.name if nas_node else "nas",
        "configured": nas_node is not None,
        "mount_path": str(mount),
        "mounted": mounted,
        "writable": writable,
        "usage": usage,
        "recommended_root": str(lab_memory_root),
        "recommended_layout": [
            "raw",
            "staging",
            "cache",
            "kb",
            "archive",
            "backups",
            "logs",
        ],
    }


def _disk_usage(path: Path) -> dict[str, int] | None:
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    return {
        "total_bytes": usage.total,
        "used_bytes": usage.used,
        "free_bytes": usage.free,
    }
