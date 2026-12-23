"""Opt-in transport boundary for connected evidence. No server state on failure."""

import json
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import time

from nexa_code.index import MissingIndex
from nexa_code.repository import valid_scope, Revision
from nexa_code.workspace import workspace_revision
from .session import Session
from .search import Catalog


def schema(name):
    path = Path(__file__).with_name("contracts") / f"{name}.schema.json"
    return json.loads(path.read_bytes())


REQUEST = schema("request")
SITE = {
    "type": "object",
    "required": ["session", "ref", "line"],
    "additionalProperties": False,
    "properties": {
        "session": {"type": "string", "pattern": "^[0-9a-f]{21}$"},
        "ref": {"type": "string", "pattern": "^(?:[0-9a-f]{10}|[0-9a-f]{20})$"},
        "line": {"type": "integer", "minimum": 1},
        "callee": {"type": "string", "minLength": 1, "maxLength": 256},
        "budget": {"type": "integer", "minimum": 1024, "maximum": 8192},
    },
}
TOOL = dict(
    name="connect",
    description=(
        "After compact discovery, trace one selected Python call using session, ref "
        "and its starting line. For multiple calls include callee as spelled, e.g. obj.save. "
        "Returns caller, static bindings and implementation when available. Inspect "
        "the destination ref for more. A definition with no edge is only a lead. "
        "Use inspect directly for ordinary reads. "
        "Alternatively start a separate one-shot trace with repo, workspace and question. "
        "Candidate edges and gaps are unresolved. No runtime or test proof."
    ),
    inputSchema={
        "type": "object",
        "properties": {**SITE["properties"], **REQUEST["properties"]},
        "additionalProperties": False,
        "if": {"required": ["session"]},
        "then": SITE,
        "else": REQUEST,
    },
    outputSchema=schema("reply"),
    annotations=dict(readOnlyHint=True, openWorldHint=False, idempotentHint=False),
)
ERRORS = {
    "E_INPUT": "Invalid connect request.",
    "E_WORKSPACE": "Select the registered checkout.",
    "E_SNAPSHOT": "Prepare the requested commit and index first.",
    "E_STALE": "Discard this trace and start again at the same commit.",
    "E_BUDGET": "Insufficient space for a result.",
    "E_IO": "Cannot read verified evidence.",
}


class Failure(ValueError):
    pass


def validate(args):
    spec = REQUEST
    if (
        not isinstance(args, dict)
        or args.keys() - spec["properties"].keys()
        or set(spec["required"]) - args.keys()
    ):
        raise Failure("E_INPUT")
    for name, value in args.items():
        field = spec["properties"][name]
        if name == "tests":
            ok = type(value) is bool
        elif name == "max_bytes":
            ok = type(value) is int and field["minimum"] <= value <= field["maximum"]
        elif name == "symbols":
            ok = (
                isinstance(value, list)
                and 1 <= len(value) <= 4
                and all(
                    isinstance(s, str)
                    and len(s) <= 256
                    and re.fullmatch(field["items"]["pattern"], s)
                    for s in value
                )
                and len(set(value)) == len(value)
            )
        else:
            ok = (
                isinstance(value, str)
                and "\0" not in value
                and not re.search(r"[\ud800-\udfff]", value)
                and len(value) >= field.get("minLength", 0)
                and len(value) <= field.get("maxLength", len(value))
                and ("pattern" not in field or re.search(field["pattern"], value))
            )
        if not ok:
            raise Failure("E_INPUT")
    if "sha" in args and not re.fullmatch(
        spec["properties"]["sha"]["pattern"], args["sha"]
    ):
        raise Failure("E_INPUT")
    try:
        valid_scope(args.get("scope", ""))
    except ValueError as exc:
        raise Failure("E_INPUT") from exc


def from_site(server, args):
    props = SITE["properties"]
    if args.keys() - props.keys() or set(SITE["required"]) - args.keys():
        raise Failure("E_INPUT")
    for name in ("session", "ref"):
        if not isinstance(args[name], str) or not re.fullmatch(
            props[name]["pattern"], args[name]
        ):
            raise Failure("E_INPUT")
    if type(args["line"]) is not int or args["line"] < 1:
        raise Failure("E_INPUT")
    if "callee" in args:
        name = args["callee"]
        if (
            not isinstance(name, str)
            or len(name) > 256
            or not all(part.isidentifier() for part in name.split("."))
        ):
            raise Failure("E_INPUT")
    if "budget" in args and (
        type(args["budget"]) is not int or not 1024 <= args["budget"] <= 8192
    ):
        raise Failure("E_INPUT")
    sid = args["session"]
    session = server.sessions.get(sid)
    if session is None or session.deadline <= time.monotonic():
        raise Failure("E_STALE")
    loc = session.locations.get(args["ref"])
    if not loc or not loc.start <= args["line"] <= loc.end:
        raise Failure("E_INPUT")
    reply = session.connect(sid, "", (), False, site=args)
    server.sessions.move_to_end(sid)
    return reply


def start(server, args):
    if isinstance(args, dict) and "session" in args:
        return from_site(server, args)
    validate(args)
    try:
        repo, head = workspace_revision(server.config, args["repo"], args["workspace"])
    except (ValueError, FileNotFoundError, NotADirectoryError, RuntimeError) as exc:
        raise Failure("E_WORKSPACE") from exc
    try:
        sha = args.get("sha") or head or Revision.at_head(server.config, repo).sha
        session = Session(
            server.config,
            repo=repo,
            sha=sha,
            scope=args.get("scope", ""),
            max_bytes=args.get("max_bytes", 8192),
            seconds=300,
        )
    except ValueError as exc:
        raise Failure("E_SNAPSHOT") from exc
    catalog = server.catalog
    if catalog is None or not catalog.current(session.rev):
        catalog = Catalog(session.rev)
    if catalog.prepared is None:
        raise Failure("E_SNAPSHOT")
    session.catalog = catalog
    sid = secrets.token_hex(11)[:21]
    reply = session.connect(
        sid, args["question"], args.get("symbols", ()), args.get("tests", False)
    )
    for key in list(server.sessions):
        if server.sessions[key].deadline <= time.monotonic():
            del server.sessions[key]
    server.catalog = catalog
    server.sessions[sid] = session
    if len(server.sessions) > 4:
        server.sessions.popitem(last=False)
    return reply


def error(code):
    return dict(
        content=[dict(type="text", text=f"{code} {ERRORS[code]}")], isError=True
    )


def response(server, args):
    try:
        result = start(server, args)
    except Failure as exc:
        return error(str(exc))
    except MissingIndex:
        return error("E_SNAPSHOT")
    except (sqlite3.Error, OSError, subprocess.SubprocessError):
        return error("E_IO")
    except (ValueError, OverflowError, RecursionError):
        return error("E_STALE")
    return dict(
        content=[dict(type="text", text=json.dumps(result, separators=(",", ":")))],
        structuredContent=result,
    )


def serve(server):
    # Preserve the legacy decoder for other operations. JSON objects otherwise
    # lose duplicate arguments before tool-level validation can see them.
    for line in sys.stdin:
        if not line.strip():
            continue
        duplicate = False

        def pairs(items):
            nonlocal duplicate
            value = dict(items)
            duplicate |= len(value) != len(items)
            return value

        try:
            req = json.loads(line, object_pairs_hook=pairs)
        except (ValueError, UnicodeError, RecursionError):
            reply = server.error(None, -32700, "Parse error")
        else:
            if (
                duplicate
                and isinstance(req, dict)
                and req.get("method") == "tools/call"
            ):
                reply = (
                    server.result(req.get("id"), error("E_INPUT"))
                    if "id" in req
                    else None
                )
            else:
                reply = server.handle(req)
        if reply is not None:
            print(json.dumps(reply, separators=(",", ":")), flush=True)
