"""Opt-in managed tools sharing the stable server's pinned navigation sessions."""

import re
import secrets
import sqlite3
import subprocess
import time
from collections import OrderedDict
from copy import copy, deepcopy
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass

from nexa_code.config import load_config
from nexa_code.evidence import result_size
from nexa_code.index import identity

from . import managed_read
from .interactive import DEFAULT, InteractiveServer
from .maintenance import Maintenance, health, resolve
from .retention import recently_used
from .search import Catalog
from .server import DISCOVERY, SESSION
from .session import Session

VERSION = "0.6.3"


def _managed_tool(tool):
    if tool["name"] != "check_decision":
        return tool
    # The interactive server also serves the original seven-tool contract.
    tool = deepcopy(tool)
    tool["description"] += (
        " For investigate, pass just session and citations to check coordinates "
        "in one call. Verified blank gaps are split out. Read missing lines "
        "before citing. This mode does not assess claims."
    )
    line = dict(type="integer", minimum=1, maximum=2**31)
    tool["inputSchema"]["properties"]["citations"] = dict(
        description="Proposed [path, first, last] ranges, inclusive, at most 200 lines each.",
        type="array",
        minItems=1,
        maxItems=16,
        items=dict(
            type="array",
            minItems=3,
            maxItems=3,
            prefixItems=[dict(type="string", minLength=1, maxLength=2048), line, line],
        ),
    )
    tool["inputSchema"]["properties"]["review_claim"] = dict(
        type="string",
        minLength=1,
        maxLength=4096,
        description="Optional claim to review against these citations. Leads identify Python lines to check and never establish support.",
    )
    return tool


PIN = {k: DISCOVERY[k] for k in ("workspace", "repo", "sha", "scope")}
LIMIT = dict(type="integer", minimum=1024, maximum=65536, default=DEFAULT)
READ = dict(
    question=DISCOVERY["question"],
    shared_bytes_left=dict(
        type="integer",
        minimum=1024,
        maximum=65536,
        description="On continuation, lower the remaining investigation budget after external reads such as Git.",
    ),
    symbols=DISCOVERY["symbols"],
    at=dict(
        type="integer",
        minimum=0,
        description="Index of a previously opened source row, starting at zero.",
    ),
    line=dict(type="integer", minimum=1),
    relation=dict(enum=["test", "callers", "callees"]),
    path=dict(type="string", minLength=1, maxLength=2048),
    start=dict(type="integer", minimum=1),
    end=dict(type="integer", minimum=1),
    literal=dict(type="string", minLength=1, maxLength=256),
    add_outcomes=dict(
        type="array",
        minItems=1,
        maxItems=12,
        items=dict(type="string", minLength=1, maxLength=160),
        uniqueItems=True,
    ),
    offset=dict(type="integer", minimum=0, maximum=96),
    context=dict(
        type="array",
        items=dict(enum=["recall", "evidence"]),
        maxItems=2,
        uniqueItems=True,
    ),
)
RANGES = dict(
    type="array",
    minItems=1,
    maxItems=4,
    description="Continuation only. Read up to four known source ranges together, at most 200 lines combined. Specify path, start and end for each. Only new lines are returned.",
    items=dict(
        type="object",
        properties={k: READ[k] for k in ("path", "start", "end")},
        required=["path", "start", "end"],
        additionalProperties=False,
    ),
)
READ["ranges"] = RANGES
FIELDS = dict(
    **PIN,
    **READ,
    declarations=dict(
        enum=["python"],
        description="Include Python owners, local field assignments, test imports, package checks and single blank separators between visible excerpts when they fit on initial discovery. Static source alone cannot prove execution.",
    ),
    initial_windows=dict(
        type="integer",
        minimum=1,
        maximum=16,
        description="Preferred number of full source windows for initial discovery. Remaining [path, start, end, name, ref] rows are leads. Open several with compact inspect in one call.",
    ),
    initial_files=dict(
        type="integer",
        minimum=1,
        maximum=16,
        description="Show every selected window in the first N distinct files. Use instead of initial_windows. Group deferred leads by exact path and open the needed refs together with compact inspect.",
    ),
    session=SESSION,
    resume=SESSION,
    collect=dict(
        enum=["wait"],
        description="With resume only, await the final result until the original deadline on a dedicated connection.",
    ),
    ref=dict(type="string", maxLength=512),
    max_bytes=LIMIT,
    max_calls=dict(type="integer", minimum=1, maximum=64),
    seconds=dict(type="integer", minimum=1, maximum=3600),
    required_outcomes=dict(
        type="array",
        maxItems=12,
        items=dict(type="string", minLength=1, maxLength=160),
        uniqueItems=True,
    ),
)
REVIEW = dict(
    repo=PIN["repo"],
    workspace=PIN["workspace"],
    scope=PIN["scope"],
    base=PIN["sha"],
    head=PIN["sha"],
    comparison=dict(enum=["direct", "pr"]),
    topic=DISCOVERY["question"],
    max_bytes=LIMIT,
)


def tool(name, description, fields, required):
    return dict(
        name=name,
        description=description,
        inputSchema=dict(
            type="object",
            properties=fields,
            additionalProperties=False,
            required=required,
        ),
        annotations=dict(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )


TOOLS = [
    tool(
        "investigate",
        "Start here for one decision. Pass workspace, question and context=[]. For focused discovery "
        "use initial_files=1 and, for Python, declarations='python'. Omit initial_files if ownership is unclear. "
        "Optional required_outcomes name the facts to check. "
        "Use one path with start/end or literal, or exact symbols. Follow a selected definition with session, "
        "question, at and relation. Use resume alone to collect a pending result. May prepare local indexes. "
        "Pass selected suggestions as compact inspect refs. Only opened source can support a claim. Inspect test assertions before concluding.",
        FIELDS,
        [],
    ),
    tool(
        "review_change",
        "Compare two local commits by full SHA. pr uses the unique merge base. Returns committed "
        "hunks and verified static caller evidence. Optional topic reads approved contracts at both commits. May prepare missing local indexes. No working edits or test execution.",
        REVIEW,
        ["repo", "base", "head", "comparison"],
    ),
]


def _validate_ranges(requests):
    fields = RANGES["items"]["properties"]
    if not isinstance(requests, list) or not 1 <= len(requests) <= RANGES["maxItems"]:
        raise ValueError("Use one to four source ranges")
    lines = 0
    for row in requests:
        if not isinstance(row, dict) or row.keys() != fields.keys():
            raise ValueError("Each range requires path, start and end")
        validate(row, fields)
        if row["end"] < row["start"]:
            raise ValueError("Reversed source range")
        lines += row["end"] - row["start"] + 1
    if lines > 200:
        raise ValueError("Use at most 200 lines across the requested ranges")


def validate(args, fields):
    if not isinstance(args, dict) or args.keys() - fields.keys():
        raise ValueError("Unknown or invalid arguments")
    for k, x in args.items():
        f = fields[k]
        if k == "ranges":
            _validate_ranges(x)
            continue
        if f.get("type") == "integer":
            ok = type(x) is int and f["minimum"] <= x <= f.get("maximum", 2**31)
        elif f.get("type") == "array":
            ok = isinstance(x, list) and f.get("minItems", 0) <= len(x) <= f["maxItems"]
            if ok:
                for value in x:
                    validate({k: value}, {k: f["items"]})
                ok = len({v.strip().casefold() for v in x}) == len(x)
        else:
            ok = (
                isinstance(x, str)
                and (k == "scope" or x.strip())
                and len(x) <= f.get("maxLength", 4096)
                and not re.search(r"[\x00\ud800-\udfff]", x)
                and ("enum" not in f or x in f["enum"])
                and ("pattern" not in f or re.fullmatch(f["pattern"], x))
            )
        if not ok:
            raise ValueError(f"Invalid {k}")


def validate_read(args):
    validate(args, FIELDS)
    keys = args.keys()
    if "resume" in args:
        if keys - {"resume", "collect"}:
            raise ValueError("Use resume alone")
        return
    if "collect" in args:
        raise ValueError("Only a continuation can wait")
    if "question" not in args or (
        "session" in args and keys - READ.keys() - {"session"}
    ):
        raise ValueError("Provide a question and keep session pins and limits fixed")
    if "ranges" in args and (
        "session" not in args
        or keys - {"session", "question", "ranges", "shared_bytes_left", "context"}
        or args.get("context")
    ):
        raise ValueError("Use ranges alone in a code continuation")
    if len(keys & {"symbols", "path", "at"}) > 1 or (
        "at" in args and ("session" not in args or "relation" not in args)
    ):
        raise ValueError("Choose one anchor. Use at with a session and relation")
    if "add_outcomes" in args and "session" not in args:
        raise ValueError("Use required_outcomes on the first call")
    if "shared_bytes_left" in args and "session" not in args:
        raise ValueError("Use max_bytes on the first call")
    previews = keys & {"initial_windows", "initial_files"}
    if "declarations" in args and keys & {
        "path",
        "symbols",
        "relation",
        "initial_windows",
    }:
        raise ValueError(
            "Use declarations only on initial discovery without a window count"
        )
    if previews and (len(previews) > 1 or keys & {"path", "symbols", "relation"}):
        raise ValueError("Choose one preview option only for unanchored discovery")
    if "offset" in args and (
        "session" not in args or not ("at" in args or len(args.get("symbols", [])) == 1)
    ):
        raise ValueError("Page an explicit selection in the same session")
    if "line" in args and "at" not in args:
        raise ValueError("Use line within an opened row selected with at")
    if "relation" in args and len(args.get("symbols", [])) > 1:
        raise ValueError("Choose one implementation to follow")
    if keys & {"start", "end", "literal"} and "path" not in args:
        raise ValueError("A direct read needs a file path")
    if "literal" in args and (
        keys & {"start", "end"} or len(args["literal"].splitlines()) != 1
    ):
        raise ValueError("Search a single literal or select a range")
    if (
        "end" in args
        and not args.get("start", 1) <= args["end"] < args.get("start", 1) + 200
    ):
        raise ValueError("Invalid source range")


def charge(s, out):
    # At transitions such as 999 -> 1000 the digit count can oscillate.
    # Use the lower value when a fixed point is impossible.
    out.update(calls_left=s.calls_left - 1, bytes_left=0)
    room = s.remaining - result_size(out) + 1
    left = max(0, room - len(str(max(room, 0))))
    out["bytes_left"] = max(0, room - len(str(left)))
    size = result_size(out)
    if out["bytes_left"] > s.remaining - size:
        out["bytes_left"] = left
        size = result_size(out)
    if not s.calls_left or size > s.remaining:
        raise ValueError("Investigation budget exhausted")
    # A soft latency target never overrides the session's explicit hard deadline.
    s.check_time()
    s.remaining = out["bytes_left"]
    s.calls_left -= 1


def record(s, out):
    if out["items"]:
        s.opened_rows.extend(out["items"])
        s.read_spans.extend(tuple(row[:3]) for row in out["items"])
        s.decision_packet = None


@dataclass
class Pending:
    session: Session
    future: Future
    sid: str
    poll_allowance: int
    polls: int = 0


class ManagedServer(InteractiveServer):
    def __init__(self, root, config=None, *, maintenance=None, registry=None, **kw):
        super().__init__(root, config, **kw)
        self.registry = registry
        self.maintenance = maintenance or Maintenance()
        self.pending = OrderedDict()
        self._resumer = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="nexa-reads"
        )

    def close(self):
        for task in self.pending.values():
            task.future.cancel()
        self.maintenance.close()
        self._resumer.shutdown(wait=True, cancel_futures=True)
        self.pending.clear()
        if self._reader:
            self._reader.shutdown(wait=True, cancel_futures=True)

    def handle(self, request):
        if (
            self.registry
            and isinstance(request, dict)
            and request.get("method") == "tools/call"
        ):
            try:
                current = load_config(self.registry)
            except (ValueError, OSError):
                current = None
            if current != self.config:
                return self.result(
                    request.get("id"),
                    dict(
                        isError=True,
                        content=[
                            dict(
                                type="text",
                                text="Registry changed or unavailable. Restart the managed server.",
                            )
                        ],
                    ),
                )
        reply = super().handle(request)
        if not reply or "result" not in reply:
            return reply
        if request.get("method") == "tools/list":
            listed = reply["result"]["tools"]
            reply["result"]["tools"] = [_managed_tool(t) for t in listed] + list(TOOLS)
        if request.get("method") == "initialize":
            info = reply["result"]
            info["serverInfo"]["version"] = VERSION
            info["instructions"] = (
                "Start with investigate(workspace, question, context=[]). Verify the repo and SHA. "
                "For one likely owner use initial_files=1, plus declarations='python' for Python discovery. "
                "Choose the missing fact before each read. Inspect selected deferred refs together or "
                "continue with session, question and up to four ranges. Use resume only if returned. "
                "Check entry conditions, overrides, actual effects and failure paths. "
                "Trace decisive stored fields to assignments and positional arguments to parameters. "
                "Check the selected runtime before reporting a signature conflict. Cite only opened lines "
                "that prove a requested fact or binding. check_decision checks references, not truth. "
                "For a draft with gaps or unread citations, reconstruct the required facts once from "
                "opened evidence. Keep missing outcomes explicit. If package selection is uncertain, "
                "verify the launcher or leave the runtime claim open. Respect hard stops. "
                "Use recall for intent, evidence for recorded outcomes and review_change for committed diffs. "
                "State remaining gaps. Inspect dirty edits separately."
            )
        return reply

    def call(self, name, arguments, **kwargs):
        if name == "investigate":
            return self.investigate(arguments)
        if name in ("discover", "follow", "inspect") and isinstance(arguments, dict):
            sid = arguments.get("session")
            if isinstance(sid, str) and hasattr(
                self.sessions.get(sid), "required_outcomes"
            ):
                if name == "inspect":
                    s = self.sessions[sid]
                    if health(s.rev, cached=s.catalog)["navigation"] != "ready":
                        raise ValueError("Reopen pinned source with investigate")
                    before = len(s.opened_rows)
                    page = super().call(name, arguments)
                    s.read_spans.extend(
                        tuple(row[:3]) for row in s.opened_rows[before:]
                    )
                    return page
                raise ValueError(
                    "Continue an investigation with investigate and the same session"
                )
        if name == "review_change":
            from .change_review import _pack, review_change

            validate(arguments, REVIEW)
            if {"repo", "base", "head", "comparison"} - arguments.keys():
                raise ValueError("Expected repo, base, head and comparison")
            options = arguments.copy()
            topic = options.pop("topic", None)
            out = review_change(self.config, **options)
            for side in ("before", "head"):
                if side in out and any(
                    f"{side}:{cause}" in out["gaps"]
                    for cause in ("missing_index", "missing_navigation")
                ):
                    rev = resolve(self.config, repo=out["repo"], sha=out[side])
                    try:
                        self.maintenance.submit(rev)
                    except ValueError:
                        out["gaps"].append(f"{side}:repair_throttled")
            limit = arguments.get("max_bytes", DEFAULT)
            out = _pack(out, limit)
            if topic and "before" in out:
                # Optional contracts use only leftover room. A partial collection
                # cannot displace the diff or establish a runtime outcome.
                room = min(2048, (limit - result_size(out) - 256) // 2)
                if room < 1024:
                    return _pack(
                        dict(out, gaps=out["gaps"] + ["contract_budget"]), limit
                    )
                for side in ("before", "head"):
                    view = Session(
                        self.config, repo=out["repo"], sha=out[side], scope=out["scope"]
                    )
                    context = self._context_page(
                        view, topic, ["recall"], room, time.monotonic(), None
                    )
                    out.setdefault("contracts", {})[side] = dict(
                        sha=out[side], **context
                    )
                    out["gaps"].extend(side + ":" + gap for gap in context["gaps"])
                if result_size(out) > limit:
                    del out["contracts"]
                    out["gaps"].append("contract_budget")
                    return _pack(out, limit)
            return out
        if (
            name == "check_decision"
            and isinstance(arguments, dict)
            and isinstance(arguments.get("session"), str)
        ):
            s = self.sessions.get(arguments["session"])
            if s and hasattr(s, "required_outcomes"):
                if not s.calls_left:
                    raise ValueError("Investigation budget exhausted")
                if health(s.rev, cached=s.catalog)["navigation"] != "ready":
                    raise ValueError(
                        "Reopen pinned source with investigate before checking a decision"
                    )
                out = super().call(name, arguments)
                charge(s, out)
                return out
        return super().call(name, arguments, **kwargs)

    def _activate(self, s, sid, out):
        s.check_time()
        if identity(s.rev) != s.key:
            raise ValueError("Changed policy")
        s.catalog.validate(s.rev)
        charge(s, out)
        record(s, out)
        self.remember(s.catalog)
        self.sessions[sid] = s
        self.sessions.move_to_end(sid)
        while len(self.sessions) > 4:
            self.sessions.popitem(last=False)
        return out

    def _resume(self, token, *, collect=False):
        task = self.pending.get(token)
        if task is None:
            raise ValueError("Unknown or expired continuation")
        s = task.session
        s.check_time()
        if identity(s.rev) != s.key:
            del self.pending[token]
            raise ValueError("Changed policy")
        if collect and not task.future.done():
            wait([task.future], timeout=max(0, s.deadline - time.monotonic()))
            s.check_time()
        if not task.future.done():
            if task.polls >= task.poll_allowance:
                raise ValueError(
                    "Collection reserved. Wait for preparation before retrying this token."
                )
            task.polls += 1
            out = dict(
                repo=s.rev.repo,
                sha=s.rev.sha,
                scope=s.scope,
                state="pending",
                resume=token,
                retry_ms=min(10000, 500 * 2**task.polls),
            )
            charge(s, out)
            return out
        del self.pending[token]
        try:
            view, out = task.future.result()
        except (
            OSError,
            sqlite3.Error,
            ValueError,
            subprocess.SubprocessError,
            CancelledError,
        ):
            last = health(s.rev).get("last_preparation")
            reason = (
                last["reason"]
                if last and last["status"] == "failed"
                else "repair_or_resume_failed"
            )
            out = dict(
                repo=s.rev.repo,
                sha=s.rev.sha,
                scope=s.scope,
                state="failed",
                items=[],
                gaps=[reason],
            )
            charge(s, out)
            return out
        s.catalog = view.catalog
        s.locations, s.terms = view.locations, view.terms
        s.anchor = getattr(view, "anchor", None)
        if hasattr(view, "context_generation"):
            s.context_generation = view.context_generation
        return self._activate(s, task.sid, out)

    def _defer(self, s, sid, args, state):
        token = secrets.token_hex(11)[:21]
        out = dict(
            repo=s.rev.repo,
            sha=s.rev.sha,
            scope=s.scope,
            items=[],
            state="pending",
            gaps=[],
            source=state["source"],
            navigation=state["navigation"],
        )
        item = managed_read.partial_read(s, args, state, out)
        # Even a large encoded scope must fit again on the collection page.
        reserve = result_size([s.rev.repo, s.scope]) + 320
        if item:
            managed_read.add_rows(s, out, [item], max(0, s.remaining - reserve - 180))
            if out["items"]:
                out.update(
                    state="partial", origin="git" if "path" in args else "index_lead"
                )
        if (
            "unavailable" in (state["source"], state["navigation"])
            or s.calls_left <= 1
            or len(self.pending) >= 8
        ):
            out["gaps"].append("repair_unavailable")
            if not out["items"]:
                out["state"] = "failed"
            charge(s, out)
            return out
        if result_size(out) + 160 + reserve > s.remaining:
            out["gaps"].append("continuation_exceeds_budget")
            if not out["items"]:
                out["state"] = "failed"
            charge(s, out)
            return out
        s.check_time()
        try:
            job = self.maintenance.submit(s.rev)
        except ValueError:
            out["gaps"].append("repair_throttled")
            if not out["items"]:
                out["state"] = "failed"
            charge(s, out)
            return out
        out.update(resume=token, retry_ms=500)
        out["gaps"].append("navigation_pending")
        charge(s, out)
        record(s, out)
        # Only a detached session may run off-thread. The serial MCP loop
        # owns budgets, publication of handles, and collection of results.
        trial = copy(s)
        trial.read_spans = list(s.read_spans)
        trial.locations, trial.terms = {}, {}
        # Reserve enough room for bounded progress replies and one collection
        # before dispatch. Collection never spends the same bytes as a poll.
        poll_cost = result_size([s.rev.repo, s.scope]) + 224
        polls = min(
            6, s.calls_left - 1, max(0, (s.remaining - max(1024, reserve)) // poll_cost)
        )
        if "initial_windows" in args or "initial_files" in args:
            # When possible keep a poll, collection and batch inspect. With
            # fewer calls preserve the existing poll and return full source.
            if s.calls_left >= 3:
                polls = min(polls, s.calls_left - 2)
            trial.calls_left -= polls
        trial.remaining -= polls * poll_cost

        def resume():
            job.result()
            trial.check_time()
            if identity(trial.rev) != trial.key:
                raise ValueError("Changed policy")
            trial.catalog = Catalog(trial.rev, require_prepared=True)
            reply = managed_read.answer(
                trial, sid, args, self, initial="session" not in args
            )
            return trial, reply

        self.pending[token] = Pending(s, self._resumer.submit(resume), sid, polls)
        return out

    def investigate(self, args):
        validate_read(args)
        for key, session in list(self.sessions.items()):
            if session.deadline <= time.monotonic():
                del self.sessions[key]
        for key, job in list(self.pending.items()):
            if job.session.deadline <= time.monotonic():
                job.future.cancel()
                del self.pending[key]
        if "resume" in args:
            return self._resume(args["resume"], collect=args.get("collect") == "wait")
        sid = args.get("session")
        if sid:
            s = self.sessions.get(sid)
            if s is None or not hasattr(s, "required_outcomes"):
                raise ValueError("Unknown managed investigation")
            s.check_time()
            if not s.calls_left or s.remaining < 256 or identity(s.rev) != s.key:
                raise ValueError("Investigation limit or policy changed")
            # Never mutate delivered evidence or labels on a rejected request.
            trial = copy(s)
            if "shared_bytes_left" in args:
                trial.remaining = min(trial.remaining, args["shared_bytes_left"])
            if "add_outcomes" in args:
                outcomes = s.required_outcomes + tuple(args["add_outcomes"])
                if len(outcomes) > 12 or len(
                    {v.strip().casefold() for v in outcomes}
                ) != len(outcomes):
                    raise ValueError(
                        "At most twelve distinct outcomes per investigation"
                    )
                trial.required_outcomes = outcomes
                trial.decision_packet = None
            if "at" in args and args["at"] >= len(s.read_spans):
                raise ValueError("Choose an opened row")
            state = health(s.rev, cached=s.catalog)
            if state["navigation"] != "ready" or not s.catalog.current(s.rev):
                trial.decision_packet = None
                trial.locations, trial.terms = {}, {}
                if state["navigation"] != "ready":
                    # Transfer ownership to the continuation. The original handle
                    # cannot spend its budget a second time during preparation.
                    out = self._defer(trial, secrets.token_hex(11)[:21], args, state)
                    del self.sessions[sid]
                    return out
                trial.catalog = Catalog(s.rev, require_prepared=True)
            out = managed_read.answer(trial, sid, args, self, initial=False)
            return self._activate(trial, sid, out)
        rev = resolve(
            self.config,
            **{k: args[k] for k in ("repo", "workspace", "sha", "ref") if k in args},
        )
        if args.get("workspace") and getattr(self.root, "name", None) == "context":
            recently_used(args["workspace"], self.root.parent, mark=True)
        s = Session(
            self.config,
            repo=rev.repo,
            sha=rev.sha,
            scope=args.get("scope", ""),
            max_bytes=args.get("max_bytes", DEFAULT),
            max_calls=args.get("max_calls", 8),
            seconds=args.get("seconds", 300),
        )
        s.anchor = None
        s.decision_packet = None
        s.required_outcomes = tuple(args.get("required_outcomes", ()))
        s.decision_question = args["question"]
        s.opened_rows = []
        s.read_spans = []
        sid = secrets.token_hex(11)[:21]
        cached = self._catalogs.get(s.key)
        state = health(s.rev, cached=cached)
        if state["navigation"] != "ready":
            return self._defer(s, sid, args, state)
        s.catalog = (
            cached
            if cached and cached.prepared and cached.current(s.rev)
            else Catalog(s.rev, require_prepared=True)
        )
        return self._activate(
            s, sid, managed_read.answer(s, sid, args, self, initial=True)
        )


if __name__ == "__main__":
    # Only the benchmark runner gets to supply frozen DB locations. Ordinary
    # managed launch always sets its own private paths in experimental.managed.
    import os
    from pathlib import Path
    from .context import main

    class FrozenMaintenance:
        def submit(self, rev):
            raise ValueError("Repairs disabled on frozen inputs")

        def close(self):
            pass

    class FrozenServer(ManagedServer):
        def __init__(self, *args, **kwargs):
            super().__init__(
                *args,
                maintenance=FrozenMaintenance(),
                registry=Path(os.environ["NEXA_CODE_CONFIG"]),
                **kwargs,
            )

    main(FrozenServer)
