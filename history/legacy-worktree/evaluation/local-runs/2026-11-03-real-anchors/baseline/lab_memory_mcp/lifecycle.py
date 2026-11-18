from __future__ import annotations

from typing import Any

from .config import LabMemoryConfig, RegistrySource
from .storage import KnowledgeStore


def default_lifecycle_policies() -> list[dict[str, Any]]:
    return [
        {
            "name": "protect_critical_codebases",
            "match": {"tags": ["critical", "codebase"]},
            "action": "protect",
            "dry_run_required": False,
        },
        {
            "name": "keep_raw_papers_forever",
            "match": {"kind": ["papers"], "source_type": ["paper"]},
            "action": "retain",
            "dry_run_required": False,
        },
        {
            "name": "keep_repo_docs_hot",
            "match": {"tags": ["repo", "docs"]},
            "action": "keep_indexed",
            "dry_run_required": False,
        },
        {
            "name": "archive_old_generated_cache",
            "match": {"kind": ["cache", "temp"]},
            "action": "archive",
            "dry_run_required": True,
        },
    ]


def lifecycle_status(config: LabMemoryConfig, store: KnowledgeStore) -> dict[str, Any]:
    policies = default_lifecycle_policies()
    sources = [_classify_source(source) for source in config.sources]
    protected = [source["name"] for source in sources if source["protection"] == "protected"]
    archivable = [source["name"] for source in sources if source["default_action"] == "archive"]
    retained = [source["name"] for source in sources if source["default_action"] == "retain"]
    hot = [source["name"] for source in sources if source["tier"] == "hot"]
    return {
        "spec_version": "v3-foundation",
        "policies": policies,
        "summary": {
            "registered_sources": len(config.sources),
            "indexed_sources": int(store.stats()["sources"]),
            "protected_sources": len(protected),
            "hot_sources": len(hot),
            "retained_sources": len(retained),
            "archivable_sources": len(archivable),
        },
        "protected_sources": protected,
        "hot_sources": hot,
        "retained_sources": retained,
        "archivable_sources": archivable,
        "sources": sources,
        "defaults": {
            "archive_before_delete": True,
            "delete_requires_dry_run": True,
            "critical_systems_never_delete": True,
            "raw_sources_never_delete": True,
        },
    }


def _classify_source(source: RegistrySource) -> dict[str, Any]:
    tags = {tag.lower() for tag in source.tags}
    kind = source.kind.lower()
    protected = bool(tags & {"critical", "codebase", "system"}) or "repo" in tags or "repository" in kind
    retain = "paper" in kind or "papers" in tags
    archive = kind in {"cache", "temp"}
    if protected:
        action = "protect"
        protection = "protected"
    elif retain:
        action = "retain"
        protection = "retained"
    elif archive:
        action = "archive"
        protection = "review"
    else:
        action = "keep_indexed"
        protection = "standard"
    tier = "hot" if {"repo", "docs"} & tags else "warm"
    return {
        "name": source.name,
        "kind": source.kind,
        "tags": source.tags,
        "tier": tier,
        "protection": protection,
        "default_action": action,
        "read_only": source.read_only,
    }
