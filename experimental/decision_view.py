"""Incremental, line-addressable display for a trusted, pinned source client.

The caller verifies Git or MCP responses and owns the raw transport ledger.
Only delivered lines receive citation labels. No file access or automatic reads.
"""

from copy import deepcopy
from contextlib import contextmanager
from dataclasses import dataclass
import json
import re
from typing import TYPE_CHECKING

from nexa_code.repository import valid_scope
from .contract_search import valid_path
from .decision_context import _merge, _runs
from .source_refs import SourceRefs

if TYPE_CHECKING:
    from .required_facts import RequiredFacts


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def show_call_limit(text, *, calls_left, spare_bytes):
    """Label a mixed Git/MCP reply after charging this call, including failures.

    The client owns the combined allowance. Charge any added display bytes to
    that ledger. Never shorten a read or change the underlying server page.
    """
    if (
        type(calls_left) is not int
        or calls_left < 0
        or type(spare_bytes) is not int
        or spare_bytes < 0
    ):
        raise ValueError("Invalid shared allowance")
    header, sep, body = text.partition("\n")
    try:
        meta = json.loads(header)
    except json.JSONDecodeError:
        # The last bytes of the display budget may contain a clipped error.
        return text
    if not isinstance(meta, dict):
        return text
    server = meta.get("calls_left")
    if calls_left > 2 and (server is None or server == calls_left):
        return text
    meta["shared_calls_left"] = calls_left
    labeled = _json(meta)
    if len(labeled.encode()) - len(header.encode()) > spare_bytes:
        return text
    return labeled + sep + body


def _display(marked):
    """Keep line labels outside source. A tab after > represents four spaces."""
    tag, body = marked.split("|", 1)
    if not body.isprintable():
        return tag + "=" + json.dumps(body, ensure_ascii=True)
    depth = (len(body) - len(body.lstrip(" "))) // 4
    if depth:
        return tag + ">" + "\t" * depth + body[4 * depth :]
    return marked


@dataclass(frozen=True)
class _Lead:
    path: str
    first: int
    last: int
    ref: str


def _leads(page):
    for path, first, last, name, ref in page.get("deferred", ()):
        yield _Lead(path, first, last, ref), name
    for item in page.get("suggestions", ()):
        r = item["request"]
        yield _Lead(item["path"], r["start"], r["end"], r["ref"]), item["match"]


class DecisionView:
    """One display per investigation. Feed full pin fields even on Git pages."""

    instructions = (
        "Cite visible labels like A17 or A17-21, inclusive. Check the last label "
        "actually contains the effect. | is literal text, > uses leading tabs for "
        "groups of four spaces, = is a JSON string. @ leads are unread. "
        "at lists MCP row labels from its stated zero-based index."
    )
    # Optional guidance for a supported decision. Keep ordinary lookup concise.
    decision_instructions = instructions + (
        "\nOrganize the answer around the outcomes requested. For each, pair the "
        "exact result with what makes it apply here. When crossing an ownership "
        "boundary, cite the declaration or import that connects the two excerpts. "
        "Include constraints that change the interpretation of a result, and "
        "distinguish what was configured from what was checked. Do not substitute "
        "a related fact for the requested one."
    )
    proof_instructions = instructions + (
        "\nBatch known addresses in one investigate continuation with just "
        "question and ranges (up to four path/start/end objects, 200 lines total). "
        "Check guessed paths separately. "
        "Inspect offered leads together. If a lookup misses, follow a visible "
        "caller or try a different source of evidence. Keep reads focused."
        "\nTrace each requested outcome from the input and guard to the final "
        "effect, including conversions, order and exceptions that change it. "
        "Check complete arguments against receiving fields. For a derived value "
        "give the defining expression and units. Preserve where each input is "
        "read. Would a delay or a changed value between steps alter your claim? "
        "Respect package version guards. A matching name alone cannot establish "
        "an active dependency. "
        "Stop at the verified call boundary if the runtime is unknown.\n"
        "Would a reader with ONLY your citations know which code ran and why "
        "the result follows? For each conclusion keep the operative statement "
        "and its conditions. When linking separate bodies, cite the actual "
        "binding, call and receiving definition. For an instance created in "
        "one excerpt and a method in another, show what ties the two together. "
        "For behavior established within one body, omit standalone names and "
        "unrelated setup. Keep a nearby signature with the decisive statement. "
        "Split at every unread gap. "
        "For narrow Git reads use at most 120 lines."
    )
    shared_instructions = decision_instructions + (
        "\nWhen present, shared_calls_left counts remaining reads across all "
        "tools, including Git. At zero, submit now. Describe the final result "
        "separately from intermediate processing when the distinction matters."
    )
    outcome_instructions = proof_instructions + (
        "\nReturn JSON only: "
        '{"claims":[{"fact":"A requested result, with its conditions.",'
        '"proof":["A17-20","B6"]}],"gaps":[]}. '
        "Give each requested result its own proof. Reuse shared labels. "
        "First determine which boundary the question names. For an end-to-end "
        "result, inspect the entry point and the selected configuration for "
        "earlier exits. Resolving a helper alone cannot establish reachability. "
        "If only the helper is verified, qualify its result explicitly and "
        "put the unresolved outer decision in gaps. "
        "Include the actual assertion for a requested regression. "
        "Avoid volunteering API syntax, exception types and other details "
        "the question does not need. Each range must prove a specific part "
        "of its fact. Omit isolated container openings, punctuation, routine "
        "returns and name-only headers unless they determine the answer. "
        "Check every line number of a proposed span was shown."
    )
    focused_instructions = instructions + (
        "\nList the outcomes the question actually needs before reading. "
        "For each, work back from the observable result to the decisive "
        "condition, including early exits, overrides and exceptions. "
        "For system behavior verify the active entry point and configuration. "
        "Verify the launcher and selected package before inferring a runtime conflict. "
        "Keep derived values tied to their units and where inputs are read. "
        "For tests prove the decisive setup, stimulus and assertions."
        "\nAsk which fact is still missing before each read. Aim for 6 KiB "
        "in total. Spend more if needed for correctness. Use precise slices "
        'of offered leads, e.g. [["@1",21,32]]. Batch known gaps using '
        "investigate with only question and ranges (up to four path/start/end "
        "objects). Prefer 8 to 20 lines around each use. Expand if clipped."
        "\nReturn JSON only: "
        '{"claims":[{"fact":"One requested result with its conditions.",'
        '"proof":["A17-20","B6"]}],"gaps":[]}. '
        "Use a single concise claim for related effects sharing proof. "
        "Check each claim against its citations alone. Include the import "
        "or binding connecting separate files, even for a test. Trace stored "
        "fields and positional arguments to their definitions when decisive. "
        "Prove order or precedence through the end of the expression. "
        "Use up to 16 tight, visible ranges per claim. Skip navigational detail. "
        "Put every missing fact that could change a requested outcome in gaps. "
        "For a local decision state the proven conditions in the claim. "
        "Do not expand the question to unrelated implementation details or "
        "execution guarantees. Never imply an unverified result."
    )

    @staticmethod
    def inspection_schema():
        """Agent input for inspect labels, before converting to MCP refs."""
        label = dict(type="string", pattern="^@[1-9][0-9]*$")
        line = dict(type="integer", minimum=1)
        subset = dict(
            type="array", minItems=3, maxItems=3, prefixItems=[label, line, line]
        )
        return dict(
            type="array",
            minItems=1,
            maxItems=16,
            uniqueItems=True,
            items=dict(anyOf=[label, subset]),
            description="Each entry is a whole @ lead or [lead, first, last] within it.",
        )

    def __init__(self, *, repo, sha, scope="", max_bytes=16384):
        if (
            not isinstance(repo, str)
            or not repo.strip()
            or not isinstance(sha, str)
            or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha)
            or type(max_bytes) is not int
            or not 1 <= max_bytes <= 65536
        ):
            raise ValueError("Invalid decision view")
        self.pin = dict(repo=repo, sha=sha, scope=valid_scope(scope))
        self._max_bytes = max_bytes
        self.remaining = max_bytes
        self.session = None
        self.refs = SourceRefs()
        self.lines = {}
        self._leads = {}
        self._next_lead = 1
        self._at = 0
        self._started = False
        self._interrupted = False
        self._pending = False

    @contextmanager
    def _request(self):
        # If the server advanced without a delivered reply, the local 'at'
        # index can no longer be used safely. Never continue that session.
        if self._interrupted or self._pending:
            raise ValueError("Restart the interrupted investigation")
        try:
            yield
        except BaseException:
            self._interrupted = True
            raise

    def investigate(self, call, **args):
        """Yield labeled pages, keeping recovery and raw limits in the regular client."""
        from .managed_client import investigate

        if args.keys() & {
            "repo",
            "sha",
            "scope",
            "ref",
            "session",
            "resume",
            "collect",
        }:
            raise ValueError("The view owns the investigation pin and continuation")
        if self.session is None:
            args.update(self.pin)
            args.setdefault("max_bytes", self.remaining)
        else:
            args["session"] = self.session
        pages = investigate(call, **args)
        if self._pending:
            raise ValueError("Finish collecting the pending investigation")
        while True:
            with self._request():
                page = next(pages)
                if not page.get("session") and not page.get("resume"):
                    # No further reads are possible after failed preparation.
                    self._interrupted = True
                text = self._deliver(page)
            if not page.get("resume"):
                yield text
                return
            # A repair retires the previous session but preserves its source
            # row order. Never let a stale lead alias a new handle.
            self._leads.clear()
            self.session = None
            self._pending = True
            yield text
            self._pending = False

    def _check(self, page):
        if any(page.get(k) != v for k, v in self.pin.items()):
            raise ValueError("Different decision pin")
        if "session" in page and (
            not isinstance(page["session"], str)
            or not page["session"]
            or self.session is not None
            and page["session"] != self.session
        ):
            raise ValueError("Different investigation session")

    def deliver(self, page):
        """Present normalized rows once, retaining all non-source status fields."""
        if self._interrupted or self._pending or "resume" in page:
            raise ValueError("Use investigate for preparation and recovery")
        if "session" in page:
            with self._request():
                return self._deliver(page)
        return self._deliver(page)

    def _deliver(self, page):
        self._check(page)
        rows = page.get("items", [] if page.get("state") == "pending" else None)
        if not isinstance(rows, list):
            raise ValueError("Expected normalized source rows")
        lines = self.lines.copy()
        _merge(lines, rows, self.pin["scope"])
        fresh = {key: value for key, value in lines.items() if key not in self.lines}
        refs = deepcopy(self.refs)
        leads = self._leads.copy()
        next_lead = self._next_lead
        # Never reorder the server's source row indices when coalescing display.
        body = []
        for row in refs.mark(_runs(fresh)):
            path, _, _, text = row
            first = path not in refs.files
            refs.accept(row)
            if first:
                body.append(refs.files[path] + " " + _json(path))
            body.extend(_display(line) for line in text.split("\n"))
        meta = {
            k: v
            for k, v in page.items()
            if k
            not in (
                "repo",
                "sha",
                "scope",
                "session",
                "items",
                "deferred",
                "suggestions",
                "columns",
                "resume",
            )
        }
        if not self._started:
            meta.update(self.pin)
        at = self._at
        if ("session" in page or "resume" in page) and rows:
            meta["at"] = [at, [f"{refs.files[p]}{a}-{b}" for p, a, b, _ in rows]]
            at += len(rows)
        if rows and not fresh:
            meta["already_opened"] = True
        for lead, name in _leads(page):
            if (
                not page.get("session")
                or not valid_path(lead.path)
                or self.pin["scope"]
                and not lead.path.startswith(self.pin["scope"] + "/")
                or type(lead.first) is not int
                or type(lead.last) is not int
                or not 1 <= lead.first <= lead.last
                or not isinstance(lead.ref, str)
                or not lead.ref
                or not isinstance(name, str)
            ):
                raise ValueError("Invalid inspection lead")
            label = f"@{next_lead}"
            next_lead += 1
            leads[label] = lead
            meta.setdefault("inspect", []).append(
                [label, lead.path, lead.first, lead.last, name]
            )
        text = "\n".join([_json(meta), *body])
        cost = len(text.encode())
        if cost > self.remaining:
            raise ValueError("Display budget exceeded, request a smaller range")
        self.lines, self.refs, self._leads = lines, refs, leads
        self._next_lead = next_lead
        self.session = page.get("session", self.session)
        self._at = at
        self.remaining -= cost
        self._started = True
        return text

    def _select(self, labels):
        if not isinstance(labels, list) or not 1 <= len(labels) <= 16:
            raise ValueError("Select one to sixteen displayed leads")
        for choice in labels:
            if isinstance(choice, str):
                choice = [choice, None, None]
            if (
                not isinstance(choice, list)
                or len(choice) != 3
                or not isinstance(choice[0], str)
                or choice[0] not in self._leads
            ):
                raise ValueError("Unknown inspection lead")
            label, a, b = choice
            lead = self._leads[label]
            if a is None and b is None:
                a, b = lead.first, lead.last
            if (
                type(a) is not int
                or type(b) is not int
                or not lead.first <= a <= b <= lead.last
            ):
                raise ValueError(
                    "Use a subrange of the lead or investigate the path directly"
                )
            yield lead.path, dict(ref=lead.ref, start=a, end=b)

    def inspect(self, call, labels):
        """Bind indices to this exact call. Wider reads use investigate with a path."""
        selected = list(self._select(labels))
        with self._request():
            return self._inspect(call, labels, selected)

    def _inspect(self, call, labels, selected):
        page = call(
            "inspect",
            session=self.session,
            compact=True,
            refs=[dict(r) for _, r in selected],
        )
        self._check(page)
        if page.get("operation") != "inspect" or not page.get("session"):
            raise ValueError("Expected a pinned inspection")
        rows = []
        seen = set()
        stop = page.get("next_offset", len(selected))
        if type(stop) is not int or not 0 <= stop <= len(selected):
            raise ValueError("Invalid inspection continuation")
        for i, a, b, text, enc in page["items"]:
            if type(i) is not int or not 0 <= i < stop or i in seen:
                raise ValueError("Invalid inspection index")
            seen.add(i)
            path, r = selected[i]
            if enc != "utf-8" or (a, b) != (r["start"], r["end"]):
                raise ValueError("Different inspection range or encoding")
            rows.append([path, a, b, text])
        missing = sorted(set(range(stop)) - seen)
        if missing != page.get("omitted_indices", []) or [
            selected[i][1]["ref"] for i in missing
        ] != page.get("omitted", []):
            raise ValueError("Unaccounted inspection rows")
        normalized = dict(page, items=rows)
        normalized.pop("omitted", None)
        if missing or stop < len(selected):
            normalized["unread"] = [
                labels[i] for i in missing + list(range(stop, len(selected)))
            ]
        return self.deliver(normalized)

    def recheck(self, question, raw, *, stopped=False):
        """Offer one independent read of the same lines for an unusable draft.

        The caller owns time and call limits. A stopped attempt stays stopped.
        No grade, answer key, proposed claim or additional source enters the packet.
        """
        from .decision_context import prepare
        from .navigator.declarations import needs_runtime_check

        if stopped or self._pending or self._interrupted or not self.lines:
            return None
        if not isinstance(raw, str) or not raw.strip():
            return None
        try:
            decision, audit = self.submit(raw)
        except ValueError:
            reason, gaps = "invalid_draft", ()
        else:
            if not decision["abstain"]:
                return None
            reason, gaps = "unresolved", tuple(audit["gaps"])
        # The planner stores a lossless JSON copy internally. The actual
        # review packet uses the same compact labels and cap as discovery.
        rows = list(_runs(self.lines))
        if needs_runtime_check(rows):
            return None
        snapshot = DecisionView(**self.pin, max_bytes=self._max_bytes)
        packet = snapshot.deliver(dict(**self.pin, items=rows))
        context = prepare(
            question,
            rows,
            **self.pin,
            root=None,
            opened_only=True,
            max_bytes=65536,
        )
        if (
            snapshot.refs.files != context.refs.files
            or snapshot.refs.visible != context.refs.visible
        ):
            raise ValueError("Recheck labels differ from delivered source")
        return DecisionRecheck(context.required_facts(), question, packet, reason, gaps)

    def submit(self, raw):
        """Resolve a draft against this view. The agent still judges entailment."""
        from .decision_answer import normalize

        if not isinstance(raw, str):
            raise ValueError("Expected a text decision")
        decision, audit = normalize(self.refs, raw)
        # Check original labels too. Overlap with a valid claim must never
        # disguise an empty or oversized reference in another claim.
        for _, links in audit["links"]:
            self.citations([label for _, label in links])
        # The request limit applies to each proof list above. The union
        # indexes the audit links and must retain every distinct block.
        if any(b - a >= 200 for _, a, b in decision["citations"]):
            raise ValueError("Merged citation exceeds 200 lines")
        decision["abstain"] = bool(audit["gaps"])
        return decision, audit

    def citations(self, labels):
        """Resolve agent choices. Never extend a range to supply a missing claim."""
        if not isinstance(labels, list) or not 1 <= len(labels) <= 16:
            raise ValueError("Expected one to sixteen citations")
        citations = []
        for label in labels:
            row = self.refs.resolve(label)
            if row is None:
                raise ValueError("Citation crosses unread source")
            path, a, b = row
            if b - a >= 200 or not any(
                self.lines[path, i].strip() for i in range(a, b + 1)
            ):
                raise ValueError("Expected nonblank proof of at most 200 lines")
            citations.append(row)
        return citations


@dataclass(frozen=True)
class DecisionRecheck:
    """Use the frozen fact planner, with the same limits as the first answer."""

    planner: "RequiredFacts"
    question: str
    packet: str
    reason: str
    prior_gaps: tuple[str, ...]

    @property
    def prompt(self):
        from .required_facts import FORMAT

        return "\n".join(
            (FORMAT, DecisionView.instructions, _json(self.question), self.packet)
        )

    def submit(self, raw):
        decision, audit = self.planner.submit(raw)
        if any(len(links) > 16 for _, links in audit["links"]) or any(
            b - a >= 200 for _, a, b in decision["citations"]
        ):
            raise ValueError("Review exceeds the original citation limits")
        decision["abstain"] = bool(audit["gaps"])
        audit.update(reason=self.reason, prior_gaps=self.prior_gaps)
        return decision, audit
