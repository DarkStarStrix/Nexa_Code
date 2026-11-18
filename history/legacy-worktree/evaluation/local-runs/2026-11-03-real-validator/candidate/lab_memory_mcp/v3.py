from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import LabMemoryConfig


def build_v3_spec(config: LabMemoryConfig) -> dict[str, Any]:
    nas_node = next((node for node in config.nodes if node.name == "nas" or node.kind in {"nas", "storage"}), None)
    nas_mount = nas_node.mount if nas_node and nas_node.mount else Path("/Volumes/LabNAS")
    nas_root = nas_mount / "LabMemory"
    spec_doc = Path(__file__).resolve().parent.parent / "docs" / "V3_PRODUCTION_PLAN.md"

    return {
        "version": "v3-foundation",
        "status": "foundation_built",
        "scope": {
            "mission": (
                "Turn lab-memory-mcp into a local-first production knowledge base with external connectors, "
                "NAS-backed storage management, and an Obsidian-backed knowledge graph."
            ),
            "local_only": True,
            "spec_document_path": str(spec_doc),
        },
        "major_features": [
            {
                "name": "external_systems",
                "summary": "Ingest from GitHub, ChatGPT exports, Google Drive exports, local repos, papers, and NAS roots.",
                "connectors": [
                    {"kind": "filesystem", "status": "implemented"},
                    {"kind": "nas_mount", "status": "implemented_via_filesystem"},
                    {"kind": "github", "status": "foundation_scaffolded"},
                    {"kind": "chatgpt_export", "status": "foundation_scaffolded"},
                    {"kind": "google_drive_export", "status": "foundation_scaffolded"},
                ],
            },
            {
                "name": "nas_management",
                "summary": "Use the NAS as durable private storage with health checks, manifests, lifecycle policies, and backups.",
                "surfaces": ["management_status", "storage_status", "nas_status", "lifecycle_status"],
            },
            {
                "name": "knowledge_base_and_obsidian",
                "summary": "Turn indexed sources into a queryable knowledge base with provenance and a linked Obsidian vault.",
                "surfaces": ["search_knowledge", "read_source", "map_topic", "export_obsidian", "v3_spec"],
            },
        ],
        "storage_model": {
            "mode": "hybrid",
            "tiers": [
                {
                    "name": "hot",
                    "path": str(config.data_dir),
                    "purpose": "Fast local index, active cache, and MCP query path on the MacBook.",
                },
                {
                    "name": "warm",
                    "path": str(nas_root),
                    "purpose": "Durable raw data, manifests, Obsidian vault, backups, and snapshots on NAS.",
                },
                {
                    "name": "cold",
                    "path": str(nas_root / "archive"),
                    "purpose": "Archived cache, superseded snapshots, and long-retention storage.",
                },
            ],
            "nas_layout": {
                "root": str(nas_root),
                "folders": [
                    "raw",
                    "staging",
                    "cache",
                    "kb",
                    "archive",
                    "backups",
                    "logs",
                ],
            },
        },
        "tooling": {
            "cli": [
                "serve",
                "serve-http",
                "v3-spec",
                "storage-status",
                "nas-status",
                "lifecycle-status",
            ],
            "mcp": [
                "management_status",
                "storage_status",
                "nas_status",
                "lifecycle_status",
                "v3_spec",
            ],
            "http": [
                "/health",
                "/sources",
                "/registered-sources",
                "/storage",
                "/nas",
                "/lifecycle",
                "/v3-spec",
                "/graph",
                "/export/obsidian",
            ],
        },
        "implementation_milestones": [
            {
                "name": "storage_and_nas_foundation",
                "status": "foundation_built",
                "deliverables": ["nas_status", "storage_status", "hybrid storage summary", "spec doc"],
            },
            {
                "name": "connector_framework",
                "status": "foundation_scaffolded",
                "deliverables": ["connectors.base", "auth references", "GitHub/export connector plan"],
            },
            {
                "name": "knowledge_base_upgrade",
                "status": "planned",
                "deliverables": ["claims", "collections", "aliases", "kb_search family"],
            },
            {
                "name": "obsidian_v3_export",
                "status": "planned",
                "deliverables": ["stable topic/source/claim notes", "backlinks", "vault on NAS"],
            },
        ],
    }
