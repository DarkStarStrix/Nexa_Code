"""A private, bounded discovery session. Handles are capabilities local to this object."""

import ast
from contextlib import nullcontext
from hashlib import sha256
import json
import time

from nexa_code.evidence import result_size
from nexa_code.index import identity
from nexa_code.navigation import Stop, target_for_call
from nexa_code.prepared_source import PreparedQuery
from nexa_code.repository import Revision, valid_scope
from nexa_code.retrieval import request_index
from nexa_code.workspace import workspace_revision

from . import budget as packing
from . import global_search
from .flow import expand_reads, flow
from .connected import append_connected
from .mentions import mentions
from .related import cross_file
from .outline import outline
from .references import calls, reverse
from .search import Location, candidates, words


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=True).encode()).hexdigest()[:20]


class Session:
    """Pin the search once. No path, symbol, commit or scope overrides on expansion."""

    def __init__(
        self,
        config,
        *,
        repo=None,
        sha=None,
        workspace=None,
        scope="",
        max_bytes=8192,
        max_calls=4,
        reserve_bytes=0,
        seconds=30,
        catalog=None,
        _revision=None,
    ):
        if type(max_calls) is not int or not 1 <= max_calls <= 64:
            raise ValueError("Invalid call cap")
        if type(max_bytes) is not int or not 1024 <= max_bytes <= 65536:
            raise ValueError("Invalid byte cap")
        if type(seconds) not in (float, int) or not 0 < seconds <= 3600:
            raise ValueError("Invalid time cap")
        if repo is not None and (not isinstance(repo, str) or not repo):
            raise ValueError("Expected a repository name")
        if sha is not None and not sha:
            raise ValueError("Expected a full SHA")
        if _revision is not None:
            # Managed investigation already verified this request's entire pin.
            if (
                not isinstance(_revision, Revision)
                or _revision.config is not config
                or any(v is not None for v in (workspace, repo, sha))
            ):
                raise ValueError("Cannot override a resolved revision")
            self.rev = _revision
        else:
            if workspace is not None or repo is None or sha is None:
                repo, head = workspace_revision(config, repo, workspace)
                sha = head if sha is None else sha
            if repo is None:
                repo = config.default_repo
            self.rev = (
                Revision.at_head(config, repo)
                if sha is None
                else Revision(config, repo, sha)
            )
        self.scope = valid_scope(scope)
        self.q = PreparedQuery(
            config, self.rev.repo, self.rev.sha, scope, max_bytes, revision=self.rev
        )
        self.key = identity(self.rev)
        self.snapshot = digest([str(v) for v in self.key] + [self.scope])
        if type(reserve_bytes) is not int or not 0 <= reserve_bytes <= max_bytes - 256:
            raise ValueError("Invalid read reserve")
        self.address_page = None
        self.reserve_bytes = reserve_bytes
        self.remaining = max_bytes
        self.calls_left = max_calls
        self.deadline = time.monotonic() + seconds
        self.read_spans = None
        self.seed_lines = None
        self.text_leads = None
        self.locations = {}
        self.terms = {}
        self.alternatives = {}
        self.global_candidates = {}
        self.discovery_pages = {}
        self.pages = set()
        self.catalog = catalog

    def _read(self, loc):
        src = self.q.origin(loc.path, loc.start, python=False)
        if src.entry.oid != loc.blob or loc.end > len(src.lines) - int(
            not src.lines[-1]
        ):
            raise ValueError("Location does not match the committed blob")
        return src

    def _handle(self, loc):
        return digest((self.snapshot, loc.path, loc.blob, loc.start, loc.end))

    def _lines(self, loc):
        """Verify the pinned bytes without populating the Python syntax cache."""
        self.q.locate(loc.path)
        entry = self.q.entries.get(loc.path)
        if not entry or entry.oid != loc.blob:
            raise ValueError("Source does not match the pinned tree")
        raw = self.seed_lines.get(loc.path) if self.seed_lines is not None else None
        if raw is None:
            raw = self.q._read_verified_entry(entry).split(b"\n")
            if (
                self.seed_lines is not None
                and entry.size <= 256 * 1024
                and len(self.seed_lines) < 16
            ):
                self.seed_lines[loc.path] = raw
        if not 1 <= loc.start <= loc.end <= len(raw) - int(not raw[-1]):
            raise ValueError("Invalid source range")
        return raw

    @staticmethod
    def _excerpt(lines, start, end):
        data = b"\n".join(lines[start - 1 : end])
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return dict(text=data.decode("latin-1"), encoding="latin-1")
        return dict(text=text)

    def _preview(self, loc, reason, terms, compact):
        if compact:
            raw = self._lines(loc)
        else:
            src = self._read(loc)
            raw = src.lines
        lines = range(loc.start, loc.end + 1)

        def priority(i):
            line = raw[i - 1].decode("utf-8", "replace")
            return len(words(line) & terms), int(i != loc.start), -i

        anchor = max(lines, key=priority)
        ref = self._handle(loc)
        item = dict(
            ref=ref,
            path=loc.path,
            name=loc.name,
            span=[loc.start, loc.end],
            match=reason,
            line=anchor,
            preview=raw[anchor - 1].decode("utf-8", "replace")[:144],
        )
        if compact:
            return item
        sites = calls(src, loc)
        if not src.tree:
            item["coverage"] = "unparsed" if loc.path.endswith(".py") else "text"
        if sites:
            names = {}
            for n in sites:
                names.setdefault(ast.unparse(n.func)[:64], n.lineno)
            item["calls"] = dict(list(names.items())[:8])
            item["call_count"] = len(sites)
        return item

    def _dereference(self, ref):
        if not isinstance(ref, str) or ref not in self.locations:
            raise ValueError("Unknown reference for this session")
        return self.locations[ref]

    def _follow(self, ref, loc):
        src = self._read(loc)
        for node in calls(src, loc):
            if time.monotonic() >= self.deadline:
                raise ValueError("Time limit reached")
            edge = dict(origin=ref, line=node.lineno, call=ast.unparse(node.func)[:80])
            try:
                dest, fn = target_for_call(self.q, src, node, cite_bindings=False)
            except Stop:
                yield dict(edge, status="unresolved"), None
                continue
            target = Location(
                str(dest.path), dest.entry.oid, fn.name, fn.lineno, fn.end_lineno
            )
            yield (
                dict(
                    edge,
                    status="static",
                    path=target.path,
                    name=fn.name,
                    span=[target.start, target.end],
                    ref=self._handle(target),
                ),
                target,
            )

    def _items(self, op, refs, direction, identifier):
        if (
            op not in ("inspect", "follow")
            or not isinstance(refs, list)
            or not 1 <= len(refs) <= 16
        ):
            raise ValueError("Specify one to sixteen references for inspect or follow")
        if direction == "flow":
            yield from flow(self, refs)
            return
        if direction == "related":
            yield from cross_file(self, refs)
            return
        if direction == "outline":
            yield from outline(self, refs)
            return
        for request in refs:
            ref = (
                request
                if isinstance(request, str)
                else request.get("ref")
                if isinstance(request, dict)
                else None
            )
            loc = self._dereference(ref)
            if isinstance(request, dict):
                if set(request) != {"ref", "start", "end"}:
                    raise ValueError("Expected ref, start and end")
                a, b = request["start"], request["end"]
                if (
                    type(a) is not int
                    or type(b) is not int
                    or not loc.start <= a <= b <= loc.end
                ):
                    raise ValueError("Requested range is outside the reference")
                loc = Location(loc.path, loc.blob, loc.name, a, b)
            if op == "follow":
                if direction == "mentions":
                    yield from mentions(self, ref, loc, identifier)
                elif direction == "callers":
                    if isinstance(request, dict):
                        raise ValueError(
                            "Caller lookup requires a complete definition reference"
                        )
                    yield from reverse(self, ref, loc)
                else:
                    yield from self._follow(ref, loc)
            else:
                yield (
                    dict(
                        ref=ref,
                        role="source",
                        path=loc.path,
                        blob=loc.blob,
                        start_line=loc.start,
                        end_line=loc.end,
                        **self._excerpt(self._lines(loc), loc.start, loc.end),
                    ),
                    None,
                )

    def check_time(self):
        if time.monotonic() >= self.deadline:
            raise ValueError("Time limit reached")

    def run(
        self,
        op,
        *,
        question="",
        symbols=(),
        refs=None,
        budget=None,
        offset=0,
        limit=None,
        direction="callees",
        identifier=None,
        compact=False,
        text=False,
        session_id=None,
        passages=False,
        addresses_only=False,
        expand=None,
        decorate=None,
    ):
        if identity(self.rev) != self.key or time.monotonic() >= self.deadline:
            raise ValueError("Expired session or changed policy")
        if self.catalog:
            self.catalog.validate(self.rev)
        if not self.calls_left or self.remaining < 256:
            raise ValueError("Investigation limit reached")
        if (
            (limit is not None and (type(limit) is not int or not 1 <= limit <= 32))
            or type(offset) is not int
            or offset < 0
        ):
            raise ValueError("Invalid page")
        if limit is None:
            limit = 80 if direction == "guide" else 16
        if type(passages) is not bool or (
            passages and (op != "discover" or symbols or text or offset)
        ):
            raise ValueError("Passages require an unhinted discovery")
        cap = self.remaining if op == "inspect" else self.remaining - self.reserve_bytes
        if budget is None:
            budget = cap
        if type(budget) is not int or not 256 <= budget <= cap:
            raise ValueError("Invalid response budget")
        if (
            not isinstance(question, str)
            or len(question) > 4096
            or (op == "discover" and not question.strip())
        ):
            raise ValueError("Invalid question")
        if (op == "discover" and refs is not None) or (
            op != "discover" and (symbols or question)
        ):
            raise ValueError("Invalid operation arguments")
        if direction not in (
            "callers",
            "callees",
            "mentions",
            "outline",
            "related",
            "guide",
            "flow",
        ) or (direction != "callees" and op != "follow"):
            raise ValueError("Invalid direction")
        if type(text) is not bool or (text and op != "discover"):
            raise ValueError("Invalid text search")
        if identifier is not None and (
            direction != "mentions"
            or not isinstance(identifier, str)
            or not identifier.isidentifier()
        ):
            raise ValueError("Use an identifier only for mentions")
        if type(compact) is not bool or (
            compact
            and op == "follow"
            and direction not in ("outline", "related", "flow")
        ):
            raise ValueError("Compact rows require outline, related or flow")
        if type(addresses_only) is not bool or (
            addresses_only and (op != "discover" or not compact or passages)
        ):
            raise ValueError("Addresses require compact discovery without passages")
        if expand is not None and (
            op != "inspect"
            or not compact
            or expand not in ("flow", "recover", "connected", "planned", "suggest")
            or offset
        ):
            raise ValueError("Flow expansion requires a first compact inspection")
        query = digest(
            (
                op,
                question,
                symbols,
                refs,
                direction,
                text,
                identifier,
                compact,
                addresses_only,
            )
        )
        if offset and (query, offset) not in self.pages:
            raise ValueError("Continue the same query with its returned next_offset")
        terms = words(question)
        result = dict(
            repo=self.rev.repo,
            sha=self.rev.sha,
            scope=self.scope,
            operation=op,
            items=[],
            omitted=[],
        )
        if session_id:
            # A session already identifies its pinned snapshot. Keep the
            # explicit repo, SHA and scope without a second opaque identifier.
            result["session"] = session_id
        else:
            result["snapshot"] = self.snapshot
        if direction == "related":
            result["coverage"] = "candidate_files_only"
        if direction == "flow":
            result["coverage"] = "lexical_candidates_only"
        if direction == "outline":
            result["coverage"] = "source_outline"
        if compact and op == "discover" and not passages:
            result["columns"] = [
                "path",
                "ref",
                "start",
                "end",
                "name",
                "line",
                "preview",
                "match",
            ]
        elif compact and op == "inspect":
            result["columns"] = ["input", "start", "end", "text", "encoding"]
        elif compact and direction == "flow":
            result["columns"] = [
                "input",
                "match",
                "line",
                "via",
                "path",
                "ref",
                "start",
                "end",
                "name",
            ]
        elif compact and op == "follow":
            result["columns"] = (
                ["path", "ref", "start", "end", "name", "match"]
                if direction == "related"
                else ["input_ref_index", "ref", "start", "end", "name"]
            )
        if direction == "mentions":
            result["coverage"] = "lexical_only_top_100_spans_per_ref"
        if direction == "callers":
            if self.catalog is None:
                raise ValueError("Caller search requires a prepared catalog")
            prefix = self.scope + "/" if self.scope else ""
            incomplete = any(
                p.startswith(prefix) for p in self.catalog.references.incomplete
            )
            result["coverage"] = "partial_index" if incomplete else "static_calls_only"
        # Keep the original source selection stable on the immediate read.
        # Only the incremental address savings fund suggestions and a later read.
        response_cap = budget
        if expand == "suggest" and self.address_page and isinstance(refs, list):
            previous, savings = self.address_page
            requested = tuple(r.get("ref") if isinstance(r, dict) else r for r in refs)
            if requested == previous and self.remaining - savings >= 256:
                budget = min(budget, self.remaining - savings)
        self.address_page = None
        self.calls_left -= 1
        available = {}
        alternatives = ()
        plan = None
        with self.q.batch_blobs():
            if direction == "guide":
                if offset:
                    raise ValueError("Guide has no continuation")
                packing.guide(self, result, refs, budget, available, limit)
            elif passages:
                packing.passages(
                    self, result, question, budget, available, limit, compact
                )
            else:
                if op == "discover":
                    with request_index(self.rev) if symbols else nullcontext():
                        matches, preferred = candidates(
                            self.rev,
                            self.scope,
                            question,
                            symbols,
                            32,
                            self.catalog,
                            text,
                            focus=compact,
                            text_leads=self.text_leads,
                        )
                    if (
                        compact
                        and not symbols
                        and not text
                        and self.catalog
                        and len(matches) > preferred
                    ):
                        primary = [
                            x for x, k in matches[:preferred] if k == "definition"
                        ]
                        plan = self.discovery_pages.get(query)
                        if plan is None:
                            plan = global_search.Discovery(primary, terms, question)
                            self.discovery_pages[query] = plan
                        if offset:
                            matches = plan.resume(
                                self, matches, preferred, offset, limit
                            )
                    if not offset:
                        limit = min(limit, preferred)
                        if compact and not symbols and not text:
                            alternatives = tuple(
                                loc for loc, kind in matches if kind == "definition"
                            )
                    if self.seed_lines is not None:
                        # Batch tree membership, leaving blob verification lazy.
                        paths = {loc.path for loc, _ in matches[:32]}
                        if plan is not None:
                            _, queue = plan.ranked(self)
                            paths.update(loc.path for loc in queue)
                        self.q.locate(*paths)
                    else:
                        self.q.locate(
                            *(loc.path for loc, _ in matches[offset : offset + limit])
                        )
                    items = ((reason, loc) for loc, reason in matches)
                else:
                    items = self._items(op, refs, direction, identifier)
                for i, (item, loc) in enumerate(items):
                    if time.monotonic() >= self.deadline:
                        raise ValueError("Time limit reached")
                    if i < offset:
                        continue
                    if len(result["items"]) >= limit:
                        result["next_offset"] = i
                        break
                    if op == "discover":
                        item = self._preview(loc, item, terms, compact)
                    row = item
                    if compact and op == "discover":
                        row = [
                            loc.path,
                            item["ref"],
                            loc.start,
                            loc.end,
                            loc.name,
                            item["line"],
                            item["preview"],
                            item["match"],
                        ]
                    elif compact and op == "inspect":
                        row = [
                            i,
                            item["start_line"],
                            item["end_line"],
                            item["text"],
                            item.get("encoding", "utf-8"),
                        ]
                    elif compact and direction == "flow":
                        row = [
                            refs.index(item["origin"]),
                            item["match"],
                            item["line"],
                            item["via"],
                            item["path"],
                            item["ref"],
                            *item["span"],
                            item["name"],
                        ]
                    elif compact:
                        coords = [item["ref"], *item["span"], item["name"]]
                        if direction == "related":
                            row = [item["path"], *coords, item["match"]]
                        else:
                            row = [refs.index(item["origin"]), *coords]
                    result["items"].append(row)
                    if result_size(result) + 32 > budget:
                        result["items"].pop()
                        if op == "inspect":
                            # Several subranges may use the same reference. The input
                            # position identifies precisely which one did not fit.
                            result["omitted"].append(item["ref"])
                            result.setdefault("omitted_indices", []).append(i)
                            if result_size(result) + 32 <= budget:
                                continue
                            result["omitted"].pop()
                            result["omitted_indices"].pop()
                            if not result["omitted_indices"]:
                                del result["omitted_indices"]
                        result["next_offset"] = i
                        break
                    if loc:
                        available[item["ref"]] = loc
            if expand and len(result["items"]) == len(refs):
                expand_reads(self, result, refs, budget, recover=expand != "flow")
                if expand in ("connected", "planned", "suggest"):
                    append_connected(
                        self,
                        result,
                        refs,
                        budget,
                        planned=expand == "planned",
                        response_cap=response_cap,
                        suggestions=available
                        if expand == "suggest" and self.calls_left
                        else None,
                    )
        if decorate is not None:
            # Charge only the context actually returned. Never issue handles
            # or skip continuation rows for previews that did not fit.
            result["context"] = decorate(self, result)
            if passages and not compact:
                # Keep the source addresses ahead of optional inline bodies.
                for row in reversed(result["items"]):
                    if result_size(result) <= budget:
                        break
                    row[-1] = None
            while result_size(result) > budget and result["items"]:
                row = result["items"].pop()
                ref = row[1] if passages or compact else row["ref"]
                available.pop(ref, None)
                if passages:
                    result["truncated"] = True
                else:
                    result["next_offset"] = len(result["items"])
        address_page = None
        if addresses_only:
            # Project only after fitting rows and any context. Continuation
            # offsets and reference capabilities are unchanged.
            original = result_size(result)
            del result["columns"][6]
            for row in result["items"]:
                del row[6]
            address_page = (
                tuple(r[1] for r in result["items"]),
                original - result_size(result),
            )
        size = result_size(result)
        if size > response_cap:
            raise ValueError("No space for response metadata")
        if time.monotonic() >= self.deadline:
            raise ValueError("Time limit reached")
        if self.catalog:
            self.catalog.validate(self.rev)
        if "next_offset" in result:
            self.pages.add((query, result["next_offset"]))
        if direction in ("related", "guide", "flow"):
            terms = set().union(*(self.terms.get(r, set()) for r in refs))
        if op == "discover" or direction in ("related", "guide", "flow"):
            for ref in available:
                if alternatives and ref not in self.terms:
                    self.alternatives[ref] = alternatives
                    self.global_candidates[ref] = plan
                self.terms.setdefault(ref, terms)
        self.address_page = address_page
        self.locations.update(available)
        if op == "inspect":
            self.reserve_bytes = max(0, self.reserve_bytes - size)
        self.remaining -= size
        return result

    def connect(self, sid, question, symbols, tests, *, site=None):
        """Publish only the final authorized locations, after a fresh Git check."""
        from copy import copy
        from .connect import Planner
        from .connect_source import TraceQuery
        from .connect_protocol import Failure
        from nexa_code.repository import blob_matches

        if not self.calls_left:
            raise Failure("E_BUDGET")
        limit = self.remaining - self.reserve_bytes
        if site:
            limit = min(limit, site.get("budget", 3072))
        if limit < 1024:
            raise Failure("E_BUDGET")
        self.check_time()
        if identity(self.rev) != self.key:
            raise Failure("E_STALE")
        if self.catalog is None or self.catalog.prepared is None:
            raise Failure("E_SNAPSHOT")
        self.catalog.validate(self.rev)
        # Resolver scratch state must never replace the live inspection query,
        # even on a failed read or a stale snapshot.
        view = copy(self)
        view.q = TraceQuery(self, tests)
        with view.q.batch_blobs(), request_index(self.rev):
            planner = Planner(view, sid, question, symbols, tests)
            if site:
                from .connect_site import read_site

                result, locations = read_site(planner, site, limit)
            else:
                result, locations = planner.plan()
        size = result_size(result)
        if size > limit:
            raise Failure("E_BUDGET")
        files = {f["path"]: f["blob"] for f in result["files"]}
        if files:
            entries = {entry.path: entry for entry in self.rev.entries(*files)}
            if {p: e.oid for p, e in entries.items()} != files:
                raise Failure("E_STALE")
            with self.rev.reader() as read:
                for entry in entries.values():
                    if not blob_matches(entry, read(entry)):
                        raise Failure("E_STALE")
        self.catalog.validate(self.rev)
        self.check_time()
        if identity(self.rev) != self.key:
            raise Failure("E_STALE")
        terms = self.terms.get(site["ref"], set()) if site else words(question)
        for ref, loc in locations.items():
            self.locations.setdefault(ref, loc)
            self.terms.setdefault(ref, terms)
        self.remaining -= size
        self.calls_left -= 1
        return result
