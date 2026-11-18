from __future__ import annotations

import json
import os
import secrets
import time
import sys
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

from functools import cached_property

from nexa_code.halo import HaloExporter, evidence_span
from nexa_code.tools import DEFINITIONS, OPERATIONS, compact_evidence, compact_navigation
from . import __version__
from .code_search import search_code
from .config import LabMemoryConfig, load_config
from .ingest import reindex
from .lifecycle import lifecycle_status
from .management import management_status, nas_status, storage_status
from .obsidian import export_obsidian
from .registry import (
    all_allowlisted_paths,
    list_registered_nodes,
    list_registered_sources,
    node_health,
    source_health,
    write_source_manifest,
)
from .storage import KnowledgeStore
from .v3 import build_v3_spec


NAVIGATION = {"follow_symbol", "trace_value", "explain_change", "evidence_workflow"}
SUPPORTED_PROTOCOLS = {"2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"}


class McpServer:
    def __init__(self, config: LabMemoryConfig | None = None, *, identity: str = "lab-memory"):
        self.identity = identity
        self.config = config or load_config()
        self.tools: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            **{name: (lambda args, fn=fn: fn(self.config, **args)) for name, fn in OPERATIONS.items()},
            "search_knowledge": self.tool_search_knowledge,
            "search_code": self.tool_search_code,
            "read_source": self.tool_read_source,
            "map_topic": self.tool_map_topic,
            "list_sources": self.tool_list_sources,
            "reindex": self.tool_reindex,
            "append_note": self.tool_append_note,
            "export_obsidian": self.tool_export_obsidian,
            "list_registered_sources": self.tool_list_registered_sources,
            "source_health": self.tool_source_health,
            "index_source": self.tool_index_source,
            "write_source_manifest": self.tool_write_source_manifest,
            "list_nodes": self.tool_list_nodes,
            "node_health": self.tool_node_health,
            "management_status": self.tool_management_status,
            "storage_status": self.tool_storage_status,
            "nas_status": self.tool_nas_status,
            "lifecycle_status": self.tool_lifecycle_status,
            "v3_spec": self.tool_v3_spec,
            "recent_activity": self.tool_recent_activity,
        }

    @cached_property
    def store(self) -> KnowledgeStore:
        return KnowledgeStore(self.config.db_path)

    def serve_stdio(self) -> None:
        exporter = HaloExporter() if os.environ.get("NEXA_CODE_HALO") == "1" else None
        try:
            self._serve_stdio(exporter)
        finally:
            if exporter:
                exporter.close()

    def _serve_stdio(self, exporter):
        for line in sys.stdin:
            if not line.strip():
                continue
            trace = False
            try:
                request = json.loads(line)
                trace = (exporter is not None and request.get("method") == "tools/call"
                         and isinstance(request.get("params"), dict) and request["params"].get("name") in NAVIGATION | {"read_evidence"})
                if trace:
                    wall_ns, begin = time.time_ns(), time.monotonic_ns()
                response = self.handle(request)
            except Exception as exc:  # noqa: BLE001 - protocol boundary.
                response = self.error(None, -32603, f"Server error: {exc}")
            if response is not None:
                if trace:
                    trace_id = secrets.token_hex(16)
                    if "result" in response:
                        response["result"]["_meta"] = {"nexa_code/trace_id": trace_id}
                wire = json.dumps(response, separators=(",", ":")) + "\n"
                sys.stdout.write(wire)
                sys.stdout.flush()
                if trace:
                    elapsed = time.monotonic_ns() - begin
                    exporter.submit(evidence_span(response.get("result", {}), wall_ns, elapsed, len(wire.encode()), trace_id, request["params"]["name"]))

    def handle(self, request: dict[str, Any]) -> dict[str, Any] | None:
        request_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}

        if method == "initialize":
            requested = str(params.get("protocolVersion", "2025-06-18"))
            protocol = requested if requested in SUPPORTED_PROTOCOLS else "2025-06-18"
            return self.result(
                request_id,
                {
                    "protocolVersion": protocol,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": self.identity,
                        "title": "Local Lab Memory" if self.identity == "lab-memory" else self.identity,
                        "version": __version__,
                    },
                    "instructions": (
                        f"{self.identity}: start a code question with read_evidence(compact=true) for up to two pinned excerpts in one call. Use search_code for literal search and read_code for additional lines. "
                        "From a known call, assertion or history question, use follow_symbol, trace_value or explain_change directly. "
                        "Search, retrieve, map, reindex local snapshots, "
                        "append notes, and export an Obsidian view. Code retrieval stays local."
                    ),
                },
            )
        if method == "notifications/initialized":
            return None
        if method == "ping":
            return self.result(request_id, {})
        if method == "tools/list":
            return self.result(request_id, {"tools": tool_definitions()})
        if method == "tools/call":
            name = params.get("name")
            arguments = params.get("arguments") or {}
            if name not in self.tools:
                return self.error(request_id, -32602, f"Unknown tool: {name}")
            try:
                compact = False
                if name == "read_evidence" and "compact" in arguments:
                    arguments = dict(arguments)
                    compact = arguments.pop("compact")
                    if not isinstance(compact, bool):
                        raise ValueError("compact must be a boolean")
                structured = self.tools[str(name)](arguments)
                if name in NAVIGATION:
                    text = compact_navigation(structured)
                else:
                    text = compact_evidence(structured) if compact else json.dumps(structured, indent=2)
                return self.result(
                    request_id,
                    {
                        "content": [{"type": "text", "text": text}],
                        "structuredContent": structured,
                    },
                )
            except Exception as exc:  # noqa: BLE001 - surface to model as tool error.
                return self.result(
                    request_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=3)}",
                            }
                        ],
                        "isError": True,
                    },
                )
        return self.error(request_id, -32601, f"Method not found: {method}")

    def tool_search_code(self, args: dict[str, Any]) -> dict[str, Any]:
        return search_code(
            self.config, _required_str(args, "repo"), _required_str(args, "sha"),
            _required_str(args, "query"), args.get("limit", 50),
        )

    def tool_search_knowledge(self, args: dict[str, Any]) -> dict[str, Any]:
        query = _required_str(args, "query")
        limit = int(args.get("limit", 10))
        filters = args.get("filters") or {}
        source_type = filters.get("source_type") if isinstance(filters, dict) else None
        results = self.store.search(query, limit=limit, source_type=source_type)
        notes = [] if source_type else self.store.search_notes(query, limit=limit)
        return {
            "query": query,
            "results": [
                {
                    "source_id": r.source_id,
                    "chunk_id": r.chunk_id,
                    "path": r.path,
                    "source_type": r.source_type,
                    "title": r.title,
                    "heading": r.heading,
                    "text": r.text,
                    "rank": r.rank,
                }
                for r in results
            ],
            "notes": [
                {
                    "note_id": n.note_id,
                    "title": n.title,
                    "body": n.body,
                    "tags": n.tags,
                    "links": n.links,
                    "author": n.author,
                    "created_at": n.created_at,
                    "rank": n.rank,
                }
                for n in notes
            ],
        }

    def tool_read_source(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.store.read_source(
            int(args["source_id"]),
            chunk_start=args.get("chunk_start"),
            chunk_end=args.get("chunk_end"),
        )

    def tool_map_topic(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.store.map_topic(
            _required_str(args, "topic"),
            depth=int(args.get("depth", 1)),
            limit=int(args.get("limit", 80)),
        )

    def tool_list_sources(self, args: dict[str, Any]) -> dict[str, Any]:
        filters = args.get("filters") or {}
        source_type = filters.get("source_type") if isinstance(filters, dict) else None
        return {"sources": self.store.list_sources(limit=int(args.get("limit", 200)), source_type=source_type)}

    def tool_reindex(self, args: dict[str, Any]) -> dict[str, Any]:
        result = reindex(self.config, self.store, scope=args.get("scope"))
        return {"indexed": result.indexed, "skipped": result.skipped, "errors": result.errors, "stats": self.store.stats()}

    def tool_append_note(self, args: dict[str, Any]) -> dict[str, Any]:
        note_id = self.store.append_note(
            title=_required_str(args, "title"),
            body=_required_str(args, "body"),
            tags=list(args.get("tags") or []),
            links=list(args.get("links") or []),
            author=str(args.get("author", "agent")),
        )
        return {"note_id": note_id}

    def tool_export_obsidian(self, args: dict[str, Any]) -> dict[str, Any]:
        output_path = Path(args.get("output_path") or self.config.obsidian_export_path).expanduser().resolve()
        return export_obsidian(self.store, output_path, topic=args.get("topic"))

    def tool_list_registered_sources(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"sources": list_registered_sources(self.config, self.store)}

    def tool_source_health(self, args: dict[str, Any]) -> dict[str, Any]:
        return source_health(self.config, self.store, _required_str(args, "name"))

    def tool_index_source(self, args: dict[str, Any]) -> dict[str, Any]:
        health = source_health(self.config, self.store, _required_str(args, "name"))
        result = reindex(self.config, self.store, scope=health["path"])
        return {"source": health["name"], "indexed": result.indexed, "skipped": result.skipped, "errors": result.errors}

    def tool_write_source_manifest(self, args: dict[str, Any]) -> dict[str, Any]:
        return write_source_manifest(self.config, self.store, _required_str(args, "name"))

    def tool_list_nodes(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"nodes": list_registered_nodes(self.config)}

    def tool_node_health(self, args: dict[str, Any]) -> dict[str, Any]:
        return node_health(self.config, _required_str(args, "name"))

    def tool_management_status(self, args: dict[str, Any]) -> dict[str, Any]:
        return management_status(self.config, self.store)

    def tool_storage_status(self, args: dict[str, Any]) -> dict[str, Any]:
        return storage_status(self.config, self.store)

    def tool_nas_status(self, args: dict[str, Any]) -> dict[str, Any]:
        return nas_status(self.config)

    def tool_lifecycle_status(self, args: dict[str, Any]) -> dict[str, Any]:
        return lifecycle_status(self.config, self.store)

    def tool_v3_spec(self, args: dict[str, Any]) -> dict[str, Any]:
        return build_v3_spec(self.config)

    def tool_recent_activity(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.store.recent_activity(limit=int(args.get("limit", 20)))

    @staticmethod
    def result(request_id: Any, value: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": value}

    @staticmethod
    def error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def tool_definitions() -> list[dict[str, Any]]:
    return [
        *DEFINITIONS,
        {
            "name": "search_code",
            "title": "Search code at a commit",
            "description": "Find case-sensitive literal matches in eligible tracked text at a local commit. "
                           "Returns relative paths and one-based line numbers. Check truncated before claiming completeness.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "repo": {"type": "string", "description": "Registered source name of kind repository"},
                    "sha": {"type": "string", "description": "Full Git commit object ID"},
                    "query": {"type": "string", "description": "Single-line literal text"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
                },
                "required": ["repo", "sha", "query"],
            },
            "annotations": {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "search_knowledge",
            "title": "Search Lab Knowledge",
            "description": "Search local indexed lab knowledge with provenance.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer", "default": 10},
                    "filters": {"type": "object"},
                },
                "required": ["query"],
            },
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "read_source",
            "title": "Read Source",
            "description": "Read indexed source chunks by source id.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "source_id": {"type": "integer"},
                    "chunk_start": {"type": "integer"},
                    "chunk_end": {"type": "integer"},
                },
                "required": ["source_id"],
            },
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "map_topic",
            "title": "Map Topic",
            "description": "Build a local graph around a topic.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string"},
                    "depth": {"type": "integer", "default": 1},
                    "limit": {"type": "integer", "default": 80},
                },
                "required": ["topic"],
            },
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "list_sources",
            "title": "List Sources",
            "description": "List indexed local sources.",
            "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer"}, "filters": {"type": "object"}}},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "reindex",
            "title": "Reindex",
            "description": "Reindex configured local roots or one allowlisted local scope.",
            "inputSchema": {"type": "object", "properties": {"scope": {"type": "string"}}},
            "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "append_note",
            "title": "Append Note",
            "description": "Append an agent/user note without modifying source truth.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "body": {"type": "string"},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "links": {"type": "array", "items": {"type": "string"}},
                    "author": {"type": "string"},
                },
                "required": ["title", "body"],
            },
            "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
        },
        {
            "name": "export_obsidian",
            "title": "Export Obsidian",
            "description": "Generate a disposable Obsidian vault view from local graph data.",
            "inputSchema": {
                "type": "object",
                "properties": {"topic": {"type": "string"}, "output_path": {"type": "string"}},
            },
            "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "list_registered_sources",
            "title": "List Registered Sources",
            "description": "List named local/NAS sources with health and index status.",
            "inputSchema": {"type": "object", "properties": {}},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "source_health",
            "title": "Source Health",
            "description": "Inspect one named source: mount state, file counts, index counts, and manifest state.",
            "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "index_source",
            "title": "Index Source",
            "description": "Reindex one named allowlisted source.",
            "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "write_source_manifest",
            "title": "Write Source Manifest",
            "description": "Write a .labmanifest.json file into a named source path.",
            "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "list_nodes",
            "title": "List Nodes",
            "description": "List configured private lab machines and storage nodes.",
            "inputSchema": {"type": "object", "properties": {}},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "node_health",
            "title": "Node Health",
            "description": "Inspect one configured node and mount availability.",
            "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "management_status",
            "title": "Management Status",
            "description": "Summarize local store, sources, nodes, storage, NAS, lifecycle, and the V3 foundation.",
            "inputSchema": {"type": "object", "properties": {}},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "storage_status",
            "title": "Storage Status",
            "description": "Inspect local index storage, DB size, and Obsidian export paths for the V3 hybrid storage model.",
            "inputSchema": {"type": "object", "properties": {}},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "nas_status",
            "title": "NAS Status",
            "description": "Inspect configured NAS mount status, writability, free space, and recommended LabMemory layout.",
            "inputSchema": {"type": "object", "properties": {}},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "lifecycle_status",
            "title": "Lifecycle Status",
            "description": "Summarize default lifecycle policies, protected sources, and archival posture for V3.",
            "inputSchema": {"type": "object", "properties": {}},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "v3_spec",
            "title": "V3 Spec",
            "description": "Return the structured V3 production specification and current implementation milestones.",
            "inputSchema": {"type": "object", "properties": {}},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
        {
            "name": "recent_activity",
            "title": "Recent Activity",
            "description": "Show recent local index events, appended notes, and ingest errors.",
            "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "default": 20}}},
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        },
    ]


def _required_str(args: dict[str, Any], key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing required string argument: {key}")
    return value.strip()


def main() -> None:
    McpServer().serve_stdio()


if __name__ == "__main__":
    main()
