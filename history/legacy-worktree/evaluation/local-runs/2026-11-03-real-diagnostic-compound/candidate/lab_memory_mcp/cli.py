from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import DEFAULT_CONFIG_PATH, ensure_default_config, load_config
from .github_sync import sync_github
from .http_server import serve_http
from .ingest import reindex
from .lifecycle import lifecycle_status
from .management import management_status, nas_status, storage_status
from .mcp_server import McpServer
from .obsidian import export_obsidian
from .registry import (
    list_registered_nodes,
    list_registered_sources,
    node_health,
    source_health,
    write_source_manifest,
)
from .storage import KnowledgeStore
from .v3 import build_v3_spec


def run(program: str, identity: str) -> None:
    parser = argparse.ArgumentParser(prog=program)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    sub = parser.add_subparsers(dest="command", required=True)

    index = sub.add_parser("index", help="Index one registered Git revision for code retrieval")
    index.add_argument("repo")
    index.add_argument("sha")
    literal = sub.add_parser("search-code", help="Find literal lines at a commit")
    read_code = sub.add_parser("read-code", help="Read pinned source lines")
    symbol = sub.add_parser("find-symbol", help="Locate Python definitions")
    ranked = sub.add_parser("retrieve-context", help="Rank source spans")
    for command in (literal, read_code, symbol, ranked):
        command.add_argument("repo")
        command.add_argument("sha")
    for command in (read_code, symbol, ranked):
        command.add_argument("--scope", default="")
    literal.add_argument("query")
    literal.add_argument("--limit", type=int, default=50)
    read_code.add_argument("path")
    read_code.add_argument("--start-line", type=int, default=1)
    read_code.add_argument("--end-line", type=int)
    symbol.add_argument("name")
    symbol.add_argument("--limit", type=int, default=25)
    ranked.add_argument("query")
    ranked.add_argument("--limit", type=int, default=10)
    sub.add_parser("init-config")
    sub.add_parser("ingest").add_argument("--scope")
    search = sub.add_parser("search")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=10)
    read = sub.add_parser("read-source")
    read.add_argument("source_id", type=int)
    graph = sub.add_parser("map-topic")
    graph.add_argument("topic")
    graph.add_argument("--depth", type=int, default=1)
    note = sub.add_parser("append-note")
    note.add_argument("title")
    note.add_argument("body")
    note.add_argument("--tag", action="append", default=[])
    note.add_argument("--link", action="append", default=[])
    obsidian = sub.add_parser("export-obsidian")
    obsidian.add_argument("--topic")
    obsidian.add_argument("--output-path", type=Path)
    source_health_cmd = sub.add_parser("source-health")
    source_health_cmd.add_argument("name")
    index_source_cmd = sub.add_parser("index-source")
    index_source_cmd.add_argument("name")
    manifest_cmd = sub.add_parser("write-source-manifest")
    manifest_cmd.add_argument("name")
    node_health_cmd = sub.add_parser("node-health")
    node_health_cmd.add_argument("name")
    sub.add_parser("list-registered-sources")
    sub.add_parser("list-nodes")
    sub.add_parser("v3-spec")
    sub.add_parser("storage-status")
    sub.add_parser("nas-status")
    sub.add_parser("lifecycle-status")
    recent_activity = sub.add_parser("recent-activity")
    recent_activity.add_argument("--limit", type=int, default=20)
    github = sub.add_parser("sync-github")
    github.add_argument("--owner", default="DarkStarStrix")
    github.add_argument("--limit", type=int, default=100)
    github.add_argument("--export-obsidian", action="store_true")
    github.add_argument("--obsidian-output-path", type=Path)
    sub.add_parser("stats")
    sub.add_parser("serve")
    http = sub.add_parser("serve-http")
    http.add_argument("--port", type=int)

    args = parser.parse_args()

    if args.command == "init-config":
        print(ensure_default_config(args.config))
        return

    config = load_config(args.config)
    from nexa_code import build_index, search_code
    from nexa_code.tools import OPERATIONS
    code_commands = {"index": build_index, "search-code": search_code,
                     **{name.replace("_", "-"): fn for name, fn in OPERATIONS.items()}}
    if args.command in code_commands:
        params = {k: v for k, v in vars(args).items() if k not in {"config", "command"}}
        try:
            response = code_commands[args.command](config, **params)
        except (ValueError, OSError, KeyError) as exc:
            parser.exit(1, f"{program}: {exc}\n")
        print(json.dumps(response, indent=2))
        return
    if args.command == "serve":
        McpServer(config, identity=identity).serve_stdio()
        return
    if args.command == "serve-http":
        if args.port:
            config = config.__class__(**{**config.__dict__, "localhost_port": args.port})
        serve_http(config)
        return

    store = KnowledgeStore(config.db_path)
    try:
        if args.command == "ingest":
            result = reindex(config, store, scope=args.scope)
            print(json.dumps({"indexed": result.indexed, "skipped": result.skipped, "errors": result.errors}, indent=2))
        elif args.command == "search":
            print(json.dumps([r.__dict__ for r in store.search(args.query, limit=args.limit)], indent=2))
        elif args.command == "read-source":
            print(json.dumps(store.read_source(args.source_id), indent=2))
        elif args.command == "map-topic":
            print(json.dumps(store.map_topic(args.topic, depth=args.depth), indent=2))
        elif args.command == "append-note":
            note_id = store.append_note(title=args.title, body=args.body, tags=args.tag, links=args.link, author="cli")
            print(json.dumps({"note_id": note_id}, indent=2))
        elif args.command == "export-obsidian":
            output_path = args.output_path or config.obsidian_export_path
            print(json.dumps(export_obsidian(store, output_path, topic=args.topic), indent=2))
        elif args.command == "list-registered-sources":
            print(json.dumps({"sources": list_registered_sources(config, store)}, indent=2))
        elif args.command == "source-health":
            print(json.dumps(source_health(config, store, args.name), indent=2))
        elif args.command == "index-source":
            health = source_health(config, store, args.name)
            result = reindex(config, store, scope=health["path"])
            print(json.dumps({"source": args.name, "indexed": result.indexed, "skipped": result.skipped, "errors": result.errors}, indent=2))
        elif args.command == "write-source-manifest":
            print(json.dumps(write_source_manifest(config, store, args.name), indent=2))
        elif args.command == "list-nodes":
            print(json.dumps({"nodes": list_registered_nodes(config)}, indent=2))
        elif args.command == "node-health":
            print(json.dumps(node_health(config, args.name), indent=2))
        elif args.command == "v3-spec":
            print(json.dumps(build_v3_spec(config), indent=2))
        elif args.command == "storage-status":
            print(json.dumps(storage_status(config, store), indent=2))
        elif args.command == "nas-status":
            print(json.dumps(nas_status(config), indent=2))
        elif args.command == "lifecycle-status":
            print(json.dumps(lifecycle_status(config, store), indent=2))
        elif args.command == "recent-activity":
            print(json.dumps(store.recent_activity(limit=args.limit), indent=2))
        elif args.command == "sync-github":
            result = sync_github(config, store, owner=args.owner, limit=args.limit)
            payload = {
                "owner": result.owner,
                "staged_path": str(result.staged_path),
                "repo_count": result.repo_count,
                "files_written": result.files_written,
                "indexed": {
                    "indexed": result.indexed.indexed,
                    "skipped": result.indexed.skipped,
                    "errors": result.indexed.errors,
                },
                "stats": store.stats(),
            }
            if args.export_obsidian:
                output_path = args.obsidian_output_path or config.obsidian_export_path
                payload["obsidian"] = export_obsidian(store, output_path, topic="GitHub")
            print(json.dumps(payload, indent=2))
        elif args.command == "stats":
            print(json.dumps(store.stats(), indent=2))
        elif args.command == "serve":
            McpServer(config).serve_stdio()
    finally:
        store.close()


def main() -> None:
    run("lab-memory", "lab-memory")


if __name__ == "__main__":
    main()
