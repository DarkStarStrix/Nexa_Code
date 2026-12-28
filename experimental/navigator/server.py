"""Experimental stdio surface. Snapshot and budget ownership stay in one process."""

from collections import OrderedDict
import json
import re
import secrets
import sqlite3
import subprocess
import time

from nexa_code.index import MissingIndex, identity
from nexa_code.mcp_server import McpServer, TOOL

from .search import Catalog
from .session import Session

REF = {"type": "string", "pattern": r"^(?:[0-9a-f]{10}|[0-9a-f]{20})$"}
LINE = {"type": "integer", "minimum": 1}
SESSION = {"type": "string", "pattern": "^[0-9a-f]{21}$"}
PAGE = {
    "budget": {
        "type": "integer",
        "minimum": 256,
        "maximum": 65536,
        "description": "Maximum bytes for this structured reply within the total cap.",
    },
    "offset": {"type": "integer", "minimum": 0},
    "limit": {"type": "integer", "minimum": 1, "maximum": 32},
}
DISCOVERY = {
    k: v for k, v in TOOL["inputSchema"]["properties"].items() if k != "max_bytes"
}
START = {
    "workspace",
    "repo",
    "sha",
    "scope",
    "max_bytes",
    "max_calls",
    "seconds",
    "reserve_bytes",
}
REQUESTS = {
    "type": "array",
    "minItems": 1,
    "maxItems": 16,
    "items": {
        "oneOf": [
            REF,
            {
                "type": "object",
                "required": ["ref", "start", "end"],
                "additionalProperties": False,
                "properties": {"ref": REF, "start": LINE, "end": LINE},
            },
        ]
    },
}


def tool(name, description, properties, required):
    return dict(
        name=name,
        description=description,
        inputSchema=dict(
            type="object",
            properties={**PAGE, **properties},
            required=required,
            additionalProperties=False,
        ),
        annotations=dict(readOnlyHint=True, openWorldHint=False, idempotentHint=False),
    )


TOOLS = [
    tool(
        "discover",
        "Find committed source previews. Start a search or reuse its session for another question at the same commit. Use text=true for text-only files.",
        {
            **DISCOVERY,
            "read": {
                "enum": ["seed", "before", "after", "test", "code", "find"],
                "description": "Code-only. Start with seed, question and max_bytes. Then ask one missing question at the same session. Use before or after with at, or code or test with an optional single symbol. Use find with at and literal to read a matching line in a previously seen file. Returns exact source leads, no proof.",
            },
            "literal": {
                "type": "string",
                "minLength": 1,
                "maxLength": 256,
                "description": "Only for find. Case-sensitive, single line, no regular expressions.",
            },
            "at": {
                "type": "integer",
                "minimum": 0,
                "description": "Zero-based excerpt across directed replies in session order.",
            },
            "compact": {
                "type": "boolean",
                "description": "Return source preview rows without call lists.",
            },
            "addresses_only": {
                "type": "boolean",
                "description": "Compact discovery only. Omit preview text when immediately inspecting every row. Keep the same page and reserve the saved bytes for suggestions and their next read.",
            },
            "reserve_bytes": {
                "type": "integer",
                "minimum": 0,
                "description": "Keep this many session bytes for inspect only. Set at start.",
            },
            "passages": {
                "type": "boolean",
                "description": "Explicit slower source search on the question. Combine with compact for addresses only. Null text denotes an unread range. Use inspect for selected lines.",
            },
            "session": SESSION,
            "text": {"type": "boolean"},
            "max_bytes": {
                "type": "integer",
                "minimum": 1024,
                "maximum": 65536,
                "description": "Total structured bytes for this investigation, default 8192.",
            },
            "max_calls": {"type": "integer", "minimum": 1, "maximum": 64},
            "seconds": {"type": "number", "exclusiveMinimum": 0, "maximum": 3600},
        },
        ["question"],
    ),
    tool(
        "inspect",
        "Read Git-verified source at selected references. Optional ranges must fit within their preview spans.",
        {
            "session": SESSION,
            "refs": REQUESTS,
            "expand": {
                "enum": ["flow", "recover", "connected", "planned", "suggest"],
                "description": "Compact inspection only. Preserve the requested reads, then use spare bytes for clipped definitions and possible Python links. Use recover to search deferred definitions and assertions, with up to two additional linked excerpts for test questions. Connected also follows statement dependencies. Planned also reads paths through deferred definitions. Suggest returns the connected reads and optional candidate addresses for a later inspect. Pass a selected suggestion’s request in refs. All return unverified leads.",
            },
            "compact": {
                "type": "boolean",
                "description": "Rows identify zero-based input index, lines, text and encoding.",
            },
        },
        ["session", "refs"],
    ),
    tool(
        "follow",
        "Use flow with whole Python refs for lexical callers, sibling operations and possible implementations. Line refers to the input file, via names a sibling’s enclosing caller. Verify bindings separately. Use guide for a single compact page of local and related ranges. File index i>=0 refers to input refs[i], -1 to files[0], -2 to files[1] and so on. Use related on discovery refs to find other files, including imports and alternative matches. Inspect these leads before drawing conclusions. Follow static call sites. Use outline to list decorators, imports, module statements and other definitions in the same files. For callers or outline pass whole reference IDs. For mentions select an identifier in the source to find literal uses, including imports. These are unverified leads.",
        {
            "session": SESSION,
            "refs": REQUESTS,
            "compact": {
                "type": "boolean",
                "description": "For flow, outline or related. Rows start with the input ref index for outline or the new path for related.",
            },
            "identifier": {"type": "string", "minLength": 1, "maxLength": 256},
            "direction": {
                "enum": [
                    "callers",
                    "callees",
                    "mentions",
                    "outline",
                    "related",
                    "guide",
                    "flow",
                ]
            },
        },
        ["session", "refs"],
    ),
]
SCHEMAS = {item["name"]: item["inputSchema"] for item in TOOLS}


class Navigator(McpServer):
    """Serial stdio only. Expired or evicted handles never switch to HEAD."""

    def __init__(self, config=None, *, enable_connect=False):
        super().__init__(config)
        self.enable_connect = enable_connect
        self.sessions = OrderedDict()
        self.catalog = None
        self._catalogs = OrderedDict()

    def catalog_for(self, rev):
        # Serial stdio. Sessions own their original pins even after LRU eviction.
        key = identity(rev)
        catalog = self._catalogs.get(key)
        if catalog is None or not catalog.current(rev):
            catalog = Catalog(rev)
        self.remember(catalog)
        return catalog

    def remember(self, catalog):
        self.catalog = catalog
        self._catalogs[catalog.key] = catalog
        self._catalogs.move_to_end(catalog.key)
        while len(self._catalogs) > 2:
            self._catalogs.popitem(last=False)

    def _serve_stdio(self):
        if self.enable_connect:
            from .connect_protocol import serve

            return serve(self)
        return super()._serve_stdio()

    def call(self, name, arguments, *, decorate=None, on_cold=None):
        if self.enable_connect and name == "connect":
            from .connect_protocol import start

            return start(self, arguments)
        if (
            not isinstance(name, str)
            or name not in SCHEMAS
            or not isinstance(arguments, dict)
        ):
            raise ValueError("Unknown operation or invalid arguments")
        schema = SCHEMAS[name]
        if (
            arguments.keys() - schema["properties"].keys()
            or set(schema["required"]) - arguments.keys()
            or any(value is None for value in arguments.values())
        ):
            raise ValueError("Unknown, missing or null arguments")
        args = arguments.copy()
        if "symbols" in args:
            symbols = args["symbols"]
            pattern = DISCOVERY["symbols"]["items"]["pattern"]
            if (
                not isinstance(symbols, list)
                or not 1 <= len(symbols) <= 4
                or any(
                    not isinstance(s, str)
                    or len(s) > 256
                    or not re.fullmatch(pattern, s)
                    for s in symbols
                )
                or len(set(symbols)) != len(symbols)
            ):
                raise ValueError("Expected one to four unique Python symbol names")
        if name == "discover" and (
            not isinstance(args["question"], str)
            or not args["question"].strip()
            or len(args["question"]) > 4096
        ):
            raise ValueError("Expected a nonempty question of at most 4096 characters")
        sid = args.pop("session", None)
        for key in list(self.sessions):
            if self.sessions[key].deadline <= time.monotonic():
                del self.sessions[key]
        initial = sid is None
        if initial:
            if name != "discover":
                raise ValueError("Start with discover")
            opts = {k: args.pop(k) for k in START if k in args}
            opts.setdefault("seconds", 300)
            session = Session(self.config, **opts)
            if on_cold is not None and session.key not in self._catalogs:
                on_cold(session)
            session.catalog = self.catalog_for(session.rev)
            sid = secrets.token_hex(11)[:21]
        else:
            if not isinstance(sid, str) or sid not in self.sessions:
                raise ValueError("Unknown or expired session. Start a fresh discovery.")
            if START.intersection(args):
                raise ValueError("Cannot change a pinned investigation")
            session = self.sessions[sid]
        if "read" in args:
            from .directed import discover

            if decorate is not None:
                raise ValueError("Use context=[] for directed source reads")
            response = discover(session, sid, initial, **args)
        else:
            response = session.run(name, session_id=sid, decorate=decorate, **args)
        self.sessions[sid] = session
        self.sessions.move_to_end(sid)
        while len(self.sessions) > 4:
            self.sessions.popitem(last=False)
        return response

    def handle(self, request):
        if (
            not isinstance(request, dict)
            or request.get("jsonrpc") != "2.0"
            or "id" not in request
            or not isinstance(request.get("params", {}), dict)
        ):
            return super().handle(request)
        method = request.get("method")
        rid = request["id"]
        if method == "initialize":
            response = super().handle(request)
            response["result"].update(
                serverInfo=dict(name="Nexa_Code_Interactive", version="0.6.1.dev1"),
                instructions="Start with compact=true, limit=8 and reserve_bytes=2560. Use follow guide, then compact inspect on chosen ranges. Use discover passages=true for a slower independent source lookup when needed. Use related for missing files and compact outlines for other definitions. Set a small first budget. Committed source only. Static links are not proof of execution.",
            )
            if self.enable_connect:
                response["result"]["instructions"] += (
                    " For a missing Python dependency use connect with the same "
                    "session, caller ref and call line. Keep the inspection reserve."
                )
            return response
        if method == "tools/list":
            if self.enable_connect:
                from .connect_protocol import TOOL as CONNECT

                return self.result(rid, dict(tools=[*TOOLS, CONNECT]))
            return self.result(rid, dict(tools=TOOLS))
        if method != "tools/call":
            return super().handle(request)
        params = request.get("params", {})
        if self.enable_connect and params.get("name") == "connect":
            from .connect_protocol import response

            return self.result(rid, response(self, params.get("arguments")))
        try:
            data = self.call(params.get("name"), params.get("arguments", {}))
        except MissingIndex:
            message = "Index unavailable for the pinned commit and policy. Prepare the registered snapshot first."
        except (ValueError, TypeError, OverflowError) as e:
            message = str(e)
        except (sqlite3.Error, OSError, subprocess.SubprocessError):
            message = "Unable to read committed source or the snapshot index."
        else:
            return self.result(
                rid,
                dict(
                    content=[
                        dict(type="text", text=json.dumps(data, separators=(",", ":")))
                    ],
                    structuredContent=data,
                ),
            )
        return self.result(
            rid, dict(content=[dict(type="text", text=message)], isError=True)
        )
