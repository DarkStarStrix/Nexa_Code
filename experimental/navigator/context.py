"""Opt-in local engineering context server. No external providers."""

import argparse
from copy import copy, deepcopy
import json
import re
import sqlite3
import subprocess
import time

from nexa_code.evidence import result_size
from nexa_code.repository import Revision, valid_scope
from nexa_code.workspace import workspace_revision
from . import connect_protocol as protocol
from .context_index import lookup
from .server import Navigator
from . import intent

BASE = {
    "topic": dict(type="string", minLength=1, maxLength=512),
    "remaining_ms": dict(type="integer", minimum=1, maximum=200),
    "limit": dict(type="integer", minimum=1, maximum=4),
    "budget": dict(type="integer", minimum=1024, maximum=8192),
}
PIN = {
    k: protocol.REQUEST["properties"][k] for k in ("repo", "workspace", "sha", "scope")
}
OPTIONS = {
    "history": dict(type="boolean"),
    "backend": dict(type="string", maxLength=160),
}
KINDS = ("recall", "evidence")
NEEDS = {"contract": "recall", "qualification": "evidence"}


def spec(properties, *required):
    return dict(
        type="object",
        properties=properties,
        required=list(required),
        additionalProperties=False,
    )


def tools():
    decision = spec(
        {
            **protocol.SITE["properties"],
            **BASE,
            **OPTIONS,
            "mode": {"const": "decision"},
            "needs": dict(
                type="array",
                items=dict(enum=["binding", *NEEDS]),
                uniqueItems=True,
                minItems=2,
                maxItems=3,
                contains={"const": "binding"},
            ),
        },
        "session",
        "ref",
        "line",
        "mode",
        "topic",
        "needs",
    )
    connect = protocol.TOOL.copy()
    connect.pop("outputSchema")
    connect["inputSchema"] = {
        "type": "object",
        "oneOf": [protocol.SITE, protocol.REQUEST, decision],
    }
    connect["description"] += (
        " For local context use mode=decision, topic and needs including binding plus contract or qualification. Matches are leads only."
    )
    yield connect
    for kind, option, description in (
        (
            "recall",
            "history",
            "Find committed decision and contract excerpts. Archived guidance requires history=true.",
        ),
        (
            "evidence",
            "backend",
            "Find recorded observations. Check tested SHA and limits. Never proves current readiness.",
        ),
    ):
        props = {**BASE, option: OPTIONS[option]}
        if kind == "recall":
            props["memory"] = dict(
                type="boolean",
                default=False,
                description="Opt in to local Supermemory reranking only for unresolved terminology or rationale. Sends the topic on unscoped lookups only.",
            )
        yield dict(
            name=kind,
            description=description,
            annotations=connect["annotations"],
            inputSchema={
                "type": "object",
                "oneOf": [
                    spec({**PIN, **props}, "repo", "workspace", "topic"),
                    spec(
                        {"session": protocol.SITE["properties"]["session"], **props},
                        "session",
                        "topic",
                    ),
                ],
            },
        )


def validate(name, args):
    if not isinstance(args, dict):
        raise ValueError
    allowed = set(BASE)
    if name == "connect":
        allowed.update((*protocol.SITE["properties"], "mode", "needs"))
        needs = args.get("needs")
        if (
            args.get("mode") != "decision"
            or not isinstance(needs, list)
            or not all(isinstance(n, str) for n in needs)
            or len(set(needs)) != len(needs)
            or "binding" not in needs
            or not 2 <= len(needs) <= 3
            or set(needs) - {"binding", *NEEDS}
            or not {"ref", "session", "line"} <= args.keys()
        ):
            raise ValueError
        kinds = [NEEDS[n] for n in needs if n in NEEDS]
    else:
        kinds = [name]
        if "session" in args:
            allowed.add("session")
        else:
            allowed.update(PIN)
            if not all(
                isinstance(args.get(k), str) and args[k].strip()
                for k in ("repo", "workspace")
            ):
                raise ValueError
            if "sha" in args and not re.fullmatch(
                r"[a-f0-9]{40}(?:[a-f0-9]{24})?", args["sha"]
            ):
                raise ValueError
    if name == "recall":
        allowed.add("memory")
        if type(args.get("memory", False)) is not bool:
            raise ValueError
    if "recall" in kinds:
        allowed.add("history")
    if "evidence" in kinds:
        allowed.add("backend")
    if (
        args.keys() - allowed
        or any(v is None for v in args.values())
        or type(args.get("history", False)) is not bool
        or "session" in args
        and not re.fullmatch(r"[a-f0-9]{21}", args["session"])
    ):
        raise ValueError
    for k, lo, hi in (
        ("budget", 1024, 8192),
        ("limit", 1, 4),
        ("remaining_ms", 1, 200),
    ):
        if k in args and (type(args[k]) is not int or not lo <= args[k] <= hi):
            raise ValueError
    for k, size in (("topic", 512), ("backend", 160)):
        if k == "backend" and k not in args:
            continue
        if (
            not isinstance(args.get(k), str)
            or not 0 < len(args[k]) <= size
            or not args[k].strip()
        ):
            raise ValueError
    return kinds


def pack(data, found, limit, cap):
    gaps = data["gaps"]
    for kind, rows in found.items():
        data[kind] = []
        if not rows:
            gaps.append(kind + ":no_match")
        elif len(rows) > limit:
            gaps.append(kind + ":more")
    # Give every requested provider a chance before spending on alternatives.
    for i in range(limit):
        for kind, rows in found.items():
            if i >= len(rows):
                continue
            data[kind].append(rows[i])
            if result_size(data) > cap - 100:
                data[kind].pop()
                if kind + ":budget" not in gaps:
                    gaps.append(kind + ":budget")
    observations = data.get("evidence", [])
    if any(row["revision_match"] is not True for row in observations):
        gaps.append("evidence:revision_unverified")
    if any(row.get("synthetic") for row in observations):
        gaps.append("evidence:synthetic")
    if result_size(data) > cap:
        raise protocol.Failure("E_BUDGET")


class ContextNavigator(Navigator):
    def __init__(self, root, config=None, *, route=False, memory=None):
        super().__init__(config, enable_connect=True)
        self.root = root
        self.route = route
        self.memory = memory

    def call(self, name, arguments):
        requested = None
        if (
            self.route
            and name == "discover"
            and isinstance(arguments, dict)
            and "context" in arguments
        ):
            arguments = arguments.copy()
            requested = arguments.pop("context")
            if (
                "session" in arguments
                or not isinstance(requested, list)
                or any(kind not in KINDS for kind in requested)
                or len(requested) != len(set(requested))
            ):
                raise ValueError(
                    "Choose recall and/or evidence once on initial discovery"
                )
        if not (
            self.route
            and name == "discover"
            and isinstance(arguments, dict)
            and "session" not in arguments
            and isinstance(arguments.get("question"), str)
        ):
            return super().call(name, arguments)
        topic = arguments["question"]
        kinds = intent.providers(topic) if requested is None else requested
        maximum = arguments.get("max_bytes", 8192)
        reserve = arguments.get("reserve_bytes", 0)
        if not kinds or type(maximum) is not int or type(reserve) is not int:
            return super().call(name, arguments)
        cap = arguments.get("budget", maximum - reserve)
        if requested and type(cap) is int and cap < 2048:
            raise ValueError("Combined discovery requires at least 2048 bytes")
        if type(cap) is not int or not 2048 <= cap <= maximum - reserve:
            return super().call(name, arguments)

        start = time.monotonic()
        room = min(2048, cap * 45 // 100)
        data = super().call(name, dict(arguments, budget=cap - room))
        session = self.sessions[data["session"]]
        size = result_size(data)
        deadline = min(start + 0.165, session.deadline)
        extra = dict(relation="topic_candidates_only", gaps=[])
        try:
            generation, found = lookup(
                self.root,
                session.rev,
                session.scope,
                kinds,
                dict(topic=topic, limit=7),
                deadline,
            )
            if "recall" in found:
                found["recall"] = intent.prioritize_topic(topic, found["recall"])
            pack(extra, found, 3, cap - size - 24)
            session.context_generation = generation
        except (TimeoutError, sqlite3.OperationalError):
            extra = dict(
                gaps=[
                    "context:timeout"
                    if time.monotonic() >= deadline
                    else "context:unavailable"
                ]
            )
        except (
            OSError,
            sqlite3.Error,
            subprocess.SubprocessError,
            ValueError,
            protocol.Failure,
        ):
            extra = dict(gaps=["context:unavailable"])
        data["context"] = extra
        if result_size(data) > cap:
            data["context"] = dict(gaps=["context:budget"])
        session.remaining -= result_size(data) - size
        return data

    def prime(self, repo, workspace):
        """Explicit startup cost. Never construct a missing projection."""
        repo, head = workspace_revision(self.config, repo, workspace)
        rev = (
            Revision(self.config, repo, head)
            if head
            else Revision.at_head(self.config, repo)
        )
        self.catalog = protocol.Catalog(rev, require_prepared=True)

    def context(self, name, args):
        start = time.monotonic()
        kinds = validate(name, args)
        # An orchestrator can deduct earlier work in this same logical request.
        # Leave 35 ms for transport, packing and scheduling.
        deadline = start + (args.get("remaining_ms", 200) - 35) / 1000
        if time.monotonic() >= deadline:
            raise TimeoutError
        sid = args.get("session")
        session = None
        cap = args.get("budget", 4096 if name == "connect" else 2048)
        if sid:
            session = self.sessions.get(sid)
            if not session or session.deadline <= time.monotonic():
                raise protocol.Failure("E_STALE")
            cap = min(cap, session.remaining - session.reserve_bytes)
            if not session.calls_left or cap < 1024:
                raise protocol.Failure("E_BUDGET")
            rev, scope = session.rev, session.scope
            deadline = min(deadline, session.deadline)
        else:
            repo, head = workspace_revision(
                self.config, args["repo"], args["workspace"]
            )
            sha = args.get("sha", head)
            rev = (
                Revision(self.config, repo, sha)
                if sha
                else Revision.at_head(self.config, repo)
            )
            scope = valid_scope(args.get("scope", ""))
        search_args = args
        if args.get("memory") and self.memory is not None and not scope:
            # Rerank a bounded pool before applying the caller's output limit.
            search_args = dict(args, limit=7)
        try:
            generation, found = lookup(
                self.root, rev, scope, kinds, search_args, deadline
            )
        except sqlite3.OperationalError as exc:
            if time.monotonic() >= deadline:
                raise TimeoutError from exc
            raise
        if time.monotonic() >= deadline:
            raise TimeoutError
        if session and getattr(session, "context_generation", generation) != generation:
            raise protocol.Failure("E_STALE")
        data = dict(
            version="context.v1",
            repo=rev.repo,
            sha=rev.sha,
            scope=scope,
            generation=generation,
            relation="topic_candidates_only",
            gaps=[],
        )
        if args.get("memory"):
            if scope:
                data["memory"] = "scope_excluded"
            elif self.memory is None:
                data["memory"] = "disabled"
            elif len(found["recall"]) < 2:
                data["memory"] = "no_alternatives"
            else:
                data["memory"] = intent.rerank(
                    self.memory,
                    rev,
                    generation,
                    args["topic"],
                    found["recall"],
                    deadline - 0.01,
                )
        if sid:
            data["session"] = sid
        if name == "connect":
            # Grant new handles only after the *whole* reply fits and passes checks.
            shadow = copy(self)
            shadow.sessions = self.sessions.copy()
            trial = shadow.sessions[sid] = copy(session)
            trial.locations = session.locations.copy()
            trial.terms = session.terms.copy()
            trial.deadline = deadline
            site = {k: v for k, v in args.items() if k in protocol.SITE["properties"]}
            reserve = sum(
                min(result_size(rows[0]), 600) for rows in found.values() if rows
            )
            room = cap - result_size(data) - 144
            if room < 1024:
                raise protocol.Failure("E_BUDGET")
            site["budget"] = min(3072, max(1024, room - reserve))
            data["trace"] = protocol.from_site(shadow, site)
        pack(data, found, args.get("limit", 2), cap)
        size = result_size(data)
        if time.monotonic() >= deadline:
            raise TimeoutError
        if session:
            if name == "connect":
                session.locations, session.terms = trial.locations, trial.terms
            session.context_generation = generation
            session.remaining -= size
            session.calls_left -= 1
            self.sessions.move_to_end(sid)
        return data

    def handle(self, request):
        if (
            not isinstance(request, dict)
            or request.get("jsonrpc") != "2.0"
            or "id" not in request
            or not isinstance(request.get("params", {}), dict)
        ):
            return super().handle(request)
        method = request.get("method")
        params = request.get("params", {})
        name = params.get("name")
        args = params.get("arguments")
        if method == "tools/call" and (
            name in KINDS
            or name == "connect"
            and isinstance(args, dict)
            and "mode" in args
        ):
            try:
                data = self.context(name, args)
            except protocol.Failure as exc:
                result = protocol.error(str(exc))
            except TimeoutError:
                result = dict(
                    isError=True,
                    content=[
                        dict(type="text", text="E_TIMEOUT Context deadline exceeded.")
                    ],
                )
            except (OSError, sqlite3.Error, subprocess.SubprocessError):
                result = protocol.error("E_IO")
            except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
                result = dict(
                    isError=True,
                    content=[
                        dict(
                            type="text",
                            text="Invalid request or unavailable context snapshot.",
                        )
                    ],
                )
            else:
                result = dict(
                    content=[
                        dict(type="text", text=json.dumps(data, separators=(",", ":")))
                    ],
                    structuredContent=data,
                )
            return self.result(request["id"], result)
        reply = super().handle(request)
        if method == "tools/list":
            reply["result"]["tools"] = [
                t for t in reply["result"]["tools"] if t["name"] != "connect"
            ] + list(tools())
            if self.route:
                # The ordinary Navigator shares its tool definitions across servers.
                entries = reply["result"]["tools"]
                for i, entry in enumerate(entries):
                    if entry["name"] == "discover":
                        entries[i] = deepcopy(entry)
                        entries[i]["inputSchema"]["properties"]["context"] = dict(
                            type="array",
                            uniqueItems=True,
                            maxItems=2,
                            items=dict(enum=list(KINDS)),
                            description="First call only. Choose local context for this decision, [] for code only, or omit for automatic routing. Combined budget minimum 2048 bytes.",
                        )
        if method == "initialize" and "result" in reply:
            reply["result"]["serverInfo"]["version"] = "0.6.1.dev3"
            reply["result"]["instructions"] = (
                "Discover compact code previews with limit=8, budget=2800 and reserve_bytes=2560. "
                "Inspect promising ranges directly. Follow guide or related only for missing definitions. "
                "For an unresolved Python binding use connect with the actual caller ref and call line. "
                "Use recall for intended contracts and evidence for recorded outcomes. "
                "Combine a binding and missing context with connect mode=decision. "
                "Reuse the session, preserve a call for inspect and stop when the decision is supported. "
                "Report unresolved gaps. Topic matches and static links cannot prove execution. "
                "Only request recall memory=true for unresolved terminology or rationale."
            )
            if self.route:
                reply["result"]["instructions"] += (
                    " Initial discover can include local recall and/or evidence via context. "
                    "Omit for automatic routing or pass [] for code alone."
                )
        return reply


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--prime", nargs=2, metavar=("REPO", "WORKSPACE"))
    parser.add_argument("--route-intent", action="store_true")
    parser.add_argument("--memory-port", type=int)
    parser.add_argument("--memory-key-file")
    options = parser.parse_args()
    memory = None
    if options.memory_port is not None or options.memory_key_file:
        if not (options.memory_key_file and options.memory_port):
            parser.error("Local memory requires both port and key file")
        with open(options.memory_key_file, encoding="ascii") as src:
            memory = intent.LocalMemory(options.memory_port, src.read(4096).strip())
    server = ContextNavigator(options.root, route=options.route_intent, memory=memory)
    if options.prime:
        server.prime(*options.prime)
    server.serve_stdio()
