"""Standalone stdio MCP server exposing exactly one code-retrieval tool."""
from __future__ import annotations
import json
import sys

from ._version import __version__
from .config import load_config
from .retrieval import index_reader_session
from .service import retrieve
from .tools import compact_evidence

SUPPORTED_PROTOCOLS = {"2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"}
TOOL = {
    "name": "read_evidence",
    "description": "Search the codebase with a natural-language question. Ask for the implementation, wiring, or test evidence you need. Supply exact symbols when known as starting points. Returns relevant Git-verified source passages and metadata, not a complete behavioral answer. Requests for test-backed proof abstain unless the relationship is established. Uses the configured default repository and its current HEAD unless repo or a full commit sha is supplied. Prepares missing local snapshot indexes internally. Uncommitted code is excluded. Evidence limits remain explicit.",
    "inputSchema": {
        "type": "object",
        "properties": {
            "question": {"type": "string", "minLength": 1, "maxLength": 4096},
            "symbols": {
                "type": "array", "minItems": 1, "maxItems": 4, "uniqueItems": True,
                "items": {"type": "string", "maxLength": 256,
                          "pattern": r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$"},
                "description": "Optional exact Python definition names to guide source discovery. Qualify ambiguous names with the module or class. Proof still requires the existing test verifier.",
            },
            "repo": {"type": "string", "minLength": 1, "description": "Optional registered repository name"},
            "sha": {"type": "string", "pattern": "^(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})$", "description": "Optional full commit SHA; defaults to HEAD resolved once per call"},
            "scope": {"type": "string", "description": "Optional repository-relative directory"},
            "max_bytes": {"type": "integer", "minimum": 1024, "maximum": 65536},
        },
        "required": ["question"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False},
}

class McpServer:
    def __init__(self, config=None):
        self.config = config if config is not None else load_config()

    @staticmethod
    def result(request_id, result):
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def error(request_id, code, message):
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

    def handle(self, request):
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
            return self.error(None, -32600, "Invalid JSON-RPC request")
        method = request["method"]
        request_id = request.get("id")
        if "id" not in request:
            return None
        params = request.get("params", {})
        if not isinstance(params, dict):
            return self.error(request_id, -32602, "params must be an object")
        if method == "initialize":
            requested = params.get("protocolVersion")
            return self.result(request_id, {
                "protocolVersion": requested if isinstance(requested, str) and requested in SUPPORTED_PROTOCOLS else "2025-06-18",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "Nexa_Code", "version": __version__},
                "instructions": "Use read_evidence for code questions. Include exact symbols when known. One call returns cited code or insufficient evidence. The repository default and HEAD are resolved internally. Results distinguish source relevance from test-backed proof. Inspect source_mode, server_version and retrieval_route. Committed code only; source inspection does not prove runtime behavior.",
            })
        if method == "ping":
            return self.result(request_id, {})
        if method == "tools/list":
            return self.result(request_id, {"tools": [TOOL]})
        if method == "tools/call":
            if params.get("name") != "read_evidence":
                return self.error(request_id, -32602, "Unknown tool; use read_evidence")
            args = params.get("arguments", {})
            if not isinstance(args, dict) or args.keys() - TOOL["inputSchema"]["properties"].keys():
                return self.error(request_id, -32602, "Invalid read_evidence arguments")
            try:
                # Python defaults must not turn explicit JSON null into an omitted field.
                if any(value is None for value in args.values()):
                    raise ValueError("Arguments cannot be null; omit optional fields")
                structured = retrieve(self.config, **args)
                return self.result(request_id, {"content": [{"type": "text", "text": compact_evidence(structured)}], "structuredContent": structured})
            except Exception as exc:
                return self.result(request_id, {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True})
        return self.error(request_id, -32601, f"Method not found: {method}")

    def serve_stdio(self):
        with index_reader_session():
            self._serve_stdio()

    def _serve_stdio(self):
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                request = json.loads(line)
            except (ValueError, UnicodeError):
                response = self.error(None, -32700, "Parse error")
            else:
                response = self.handle(request)
            if response is not None:
                sys.stdout.write(json.dumps(response, separators=(",", ":")) + "\n")
                sys.stdout.flush()
