"""Local administration; MCP clients use only read_evidence."""
import argparse
import json
from .config import load_config
from .index import build_index, enrich_index
from .service import retrieve
from .mcp_server import McpServer

def main():
    parser = argparse.ArgumentParser(prog="nexa-code")
    parser.add_argument("--config")
    commands = parser.add_subparsers(dest="command", required=True)
    index = commands.add_parser("index")
    index.add_argument("repo")
    index.add_argument("sha")
    index.add_argument("--enrich-limit", type=int, choices=range(1, 65), metavar="1-64",
                       help="Backfill discovery data for up to this many blobs in an existing snapshot.")
    query = commands.add_parser("query")
    query.add_argument("question")
    query.add_argument("--repo")
    query.add_argument("--sha")
    query.add_argument("--scope", default="")
    commands.add_parser("serve")
    args = parser.parse_args()
    from pathlib import Path
    config = load_config(Path(args.config) if args.config else None)
    if args.command == "serve":
        McpServer(config).serve_stdio()
        return
    if args.command == "index":
        result = (build_index(config, args.repo, args.sha) if args.enrich_limit is None
                  else enrich_index(config, args.repo, args.sha, args.enrich_limit))
    else:
        result = retrieve(config, args.question, repo=args.repo, sha=args.sha, scope=args.scope)
    print(json.dumps(result, indent=2))

def serve():
    McpServer().serve_stdio()

if __name__ == "__main__":
    main()
