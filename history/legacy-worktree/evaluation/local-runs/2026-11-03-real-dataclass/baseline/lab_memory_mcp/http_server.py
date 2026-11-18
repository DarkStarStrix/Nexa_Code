from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .config import LabMemoryConfig
from .lifecycle import lifecycle_status
from .management import nas_status, storage_status
from .obsidian import export_obsidian
from .registry import list_registered_nodes, list_registered_sources, node_health, source_health
from .storage import KnowledgeStore
from .v3 import build_v3_spec


def serve_http(config: LabMemoryConfig) -> None:
    store = KnowledgeStore(config.db_path)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - stdlib API.
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                self._json({"ok": True, "local_only": True})
                return
            if parsed.path == "/sources":
                self._json({"sources": store.list_sources(limit=500)})
                return
            if parsed.path == "/registered-sources":
                self._json({"sources": list_registered_sources(config, store)})
                return
            if parsed.path == "/source-health":
                query = parse_qs(parsed.query)
                self._json(source_health(config, store, query.get("name", [""])[0]))
                return
            if parsed.path == "/nodes":
                self._json({"nodes": list_registered_nodes(config)})
                return
            if parsed.path == "/node-health":
                query = parse_qs(parsed.query)
                self._json(node_health(config, query.get("name", [""])[0]))
                return
            if parsed.path == "/storage":
                self._json(storage_status(config, store))
                return
            if parsed.path == "/nas":
                self._json(nas_status(config))
                return
            if parsed.path == "/lifecycle":
                self._json(lifecycle_status(config, store))
                return
            if parsed.path == "/v3-spec":
                self._json(build_v3_spec(config))
                return
            if parsed.path == "/graph":
                query = parse_qs(parsed.query)
                topic = query.get("topic", [""])[0]
                self._json(store.map_topic(topic, depth=2))
                return
            self.send_error(404)

        def do_POST(self) -> None:  # noqa: N802 - stdlib API.
            parsed = urlparse(self.path)
            if parsed.path != "/export/obsidian":
                self.send_error(404)
                return
            length = int(self.headers.get("content-length", "0"))
            body = self.rfile.read(length).decode("utf-8") if length else "{}"
            payload = json.loads(body or "{}")
            output_path = Path(payload.get("output_path") or config.obsidian_export_path).expanduser()
            self._json(export_obsidian(store, output_path, topic=payload.get("topic")))

        def log_message(self, format: str, *args: object) -> None:
            return

        def _json(self, payload: object) -> None:
            data = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    if config.localhost_host != "127.0.0.1":
        raise ValueError("HTTP helper refuses to bind anywhere except 127.0.0.1")
    server = ThreadingHTTPServer((config.localhost_host, config.localhost_port), Handler)
    print(f"Lab Memory HTTP helper listening on http://{config.localhost_host}:{config.localhost_port}")
    server.serve_forever()
