"""Replay only sealed managed replies, offline. No new grades or accuracy estimates.

experimental/run -m benchmarks.audit.view_replay TRIAL --seal SHA256
Display bytes include metadata, errors and claim reviews. Wire bytes count
recorded source replies before formatting, even if display failed. Legacy
errors have no recorded source response. The 16 KiB comparison is observational.
Use replay(..., view_factory=...) to measure another display on the same reads.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter_ns

from benchmarks.audit.completed import CompletedTrial
from benchmarks.inputs import dump
from benchmarks.metrics import quantile, require
from benchmarks.qualification import ARMS, RELEASE_BUDGET, _unique
from experimental.decision_view import DecisionView
from experimental.source_refs import SourceRefs

SOURCE_CALLS = {"start_source", "investigate", "inspect", "git_search", "git_read"}


def _decode(rendered, files, displayed):
    """Reconstruct only what was printed, independent of client state."""
    for line in rendered.split("\n")[1:]:
        header = re.fullmatch(r"([A-Z]+) (.+)", line)
        if header:
            label, path = header.groups()
            require(label not in files, "Duplicate displayed file label")
            files[label] = json.loads(path)
            continue
        source = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)([|>=])(.*)", line)
        require(source, "Malformed displayed source")
        label, number, mode, text = source.groups()
        if mode == "=":
            text = json.loads(text)
        elif mode == ">":
            tail = text.lstrip("\t")
            text = "    " * (len(text) - len(tail)) + tail
        require(label in files, "Unknown displayed file label")
        key = files[label], int(number)
        require(key not in displayed, "Repeated displayed line")
        displayed[key] = text


class _RecordedDisplay:
    """Verify the original labeled protocol without invoking the candidate."""

    def __init__(self, pin):
        self.pin = pin
        self.session = None
        self.started = False
        self.at = 0
        self.files, self.lines, self.leads = {}, {}, {}
        self.refs = SourceRefs()

    def _inspection(self, call, page, meta):
        labels = call["args"]["labels"]
        require(isinstance(labels, list) and 1 <= len(labels) <= 16, "Invalid labels")
        paths, refs = [], []
        for choice in labels:
            label, a, b = (choice, None, None) if isinstance(choice, str) else choice
            require(label in self.leads, "Unknown recorded inspection lead")
            path, first, last, ref = self.leads[label]
            if a is None and b is None:
                a, b = first, last
            require(
                type(a) is type(b) is int and first <= a <= b <= last,
                "Inspection outside recorded lead",
            )
            paths.append(path)
            refs.append(dict(ref=ref, start=a, end=b))
        expected = dict(session=self.session, compact=True, refs=refs)
        require(
            self.session
            and page.get("operation") == "inspect"
            and page.get("session") == self.session
            and dump(call["trace"].get("inspection")) == dump(expected),
            "Different recorded inspection request",
        )
        stop = page.get("next_offset", len(labels))
        require(
            type(stop) is int and 0 <= stop <= len(labels), "Stale inspection offset"
        )
        seen = set()
        for item, row in zip(page["items"], call["rows"], strict=True):
            i, a, b, *_ = item
            require(0 <= i < stop and i not in seen, "Stale inspection index")
            seen.add(i)
            require(
                row[0] == paths[i] and (a, b) == (refs[i]["start"], refs[i]["end"]),
                "Different inspection binding",
            )
        missing = sorted(set(range(stop)) - seen)
        require(
            page.get("omitted_indices", []) == missing
            and meta.pop("omitted", []) == [refs[i]["ref"] for i in missing],
            "Different recorded omissions",
        )
        if len(seen) < len(labels):
            meta["unread"] = [label for i, label in enumerate(labels) if i not in seen]

    def check(self, call, page, lines):
        rows = call["rows"]
        if call["name"] in ("start_source", "investigate", "inspect"):
            require(page.get("session"), "Missing recorded session")
        if "session" in page:
            require(
                isinstance(page["session"], str)
                and page["session"]
                and self.session in (None, page["session"]),
                "Stale recorded session",
            )
            self.session = page["session"]
        if call["name"] == "investigate" and "at" in call["args"]:
            at = call["args"]["at"]
            require(type(at) is int and 0 <= at < self.at, "Stale MCP index")
        hidden = {"session", "items", "deferred", "suggestions", "columns", "resume"}
        meta = {k: v for k, v in page.items() if k not in hidden and k not in self.pin}
        if call["name"] == "inspect":
            self._inspection(call, page, meta)
        if not self.started:
            meta.update(self.pin)
            self.started = True
        if rows and len(lines) == len(self.lines):
            meta["already_opened"] = True
        for row in self.refs.mark(rows):
            self.refs.accept(row)
        if "session" in page and rows:
            labels = [f"{self.refs.files[p]}{a}-{b}" for p, a, b, _ in rows]
            meta["at"] = [self.at, labels]
            self.at += len(rows)
        leads = list(page.get("deferred", []))
        for suggestion in page.get("suggestions", []):
            r = suggestion["request"]
            leads.append(
                [
                    suggestion["path"],
                    r["start"],
                    r["end"],
                    suggestion["match"],
                    r["ref"],
                ]
            )
        for path, a, b, name, ref in leads:
            tag = f"@{len(self.leads) + 1}"
            self.leads[tag] = path, a, b, ref
            meta.setdefault("inspect", []).append([tag, path, a, b, name])
        text = call["result"]
        actual = json.loads(text.partition("\n")[0], object_pairs_hook=_unique)
        require(dump(meta) == dump(actual), "Different recorded metadata")
        _decode(text, self.files, self.lines)
        require(
            self.lines == lines
            and self.files == {v: k for k, v in self.refs.files.items()},
            "Different recorded source",
        )


def _citations(raw, view, lines, original):
    if not raw.strip():
        return dict(empty_answers=1)
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.removeprefix("```").removeprefix("json").removesuffix("```")
    try:
        obj = json.loads(raw, object_pairs_hook=_unique)
    except ValueError:
        return dict(invalid_answers=1)
    if original and isinstance(obj, dict) and obj.keys() & {"claims", "facts"}:
        from experimental.decision_answer import normalize

        try:
            submitted, _ = normalize(original.refs, raw)
            replayed, _ = view.submit(raw)
        except ValueError:
            return dict(invalid_answers=1)
        require(
            submitted["citations"] == replayed["citations"],
            "Different claim binding",
        )
        obj = submitted
        # Normalization resolved the labels against the original display.
        # Verify every resulting coordinate against the replayed source below.
        original = None
    if not isinstance(obj, dict) or not isinstance(obj.get("citations"), list):
        return dict(invalid_answers=1)
    if original and (
        not isinstance(obj.get("answer"), str)
        or type(obj.get("abstain", False)) is not bool
    ):
        return dict(invalid_answers=1)
    hits = 0
    for ref in obj["citations"]:
        row = original.refs.resolve(ref) if original else ref
        if not isinstance(row, list) or len(row) != 3:
            continue
        path, a, b = row
        if not (
            isinstance(path, str)
            and type(a) is type(b) is int
            and 1 <= a <= b < a + len(lines)
            and all((path, n) in lines for n in range(a, b + 1))
        ):
            continue
        if original:
            if b - a >= 200 or not any(lines[path, n].strip() for n in range(a, b + 1)):
                continue
            require(view.citations([ref]) == [row], "Different citation binding")
        label = view.refs.files.get(path)
        require(
            label and view.refs.resolve(f"{label}{a}-{b}") == row,
            "Previously visible citation lost",
        )
        hits += 1
    count = len(obj["citations"])
    return dict(citations=count, citation_hits=hits, invalid_citations=count - hits)


def _page(call, pin, wire):
    require(isinstance(wire, str), "Missing source wire")
    page = json.loads(wire, object_pairs_hook=_unique)
    require(all(page.get(k, v) == v for k, v in pin.items()), "Wrong page pin")
    if "trace" in call and call["name"] in ("start_source", "inspect"):
        require(pin.keys() <= page.keys(), "Missing recorded page pin")
    rows = call["rows"]
    if call["name"] == "inspect":
        # Legacy inspection requests trust the sealed index-to-path mapping.
        # Labeled attempts verify it against the displayed leads separately.
        require(len(page["items"]) == len(rows), "Different inspection count")
        for (index, a, b, text, enc), row in zip(page["items"], rows, strict=True):
            require(
                type(index) is int
                and index >= 0
                and ("trace" in call or "ref" not in call.get("args", {}) or index == 0)
                and type(a) is type(b) is int
                and enc == "utf-8"
                and [a, b, text] == row[1:],
                "Different inspection range, text or encoding",
            )
        if "trace" in call:
            return page
        page["items"] = rows
    else:
        require(page["items"] == rows, "Different rows")
    return {**pin, **page}


def check_control_display(item):
    """Tie plain Git and stable replies to the rows checked against Git.

    Compact inspection rows contain indices, so recover their paths only from
    previously displayed suggestions in this investigation. The caller still
    verifies the rows against the pinned blobs and the frozen assignment.
    """
    event, calls = item["event"], item["events"]
    arm = event["arm"]
    require(arm in ("git", "stable"), "Expected a plain control")
    pin = dict(repo=event["repo"], sha=event["sha"], scope="")
    offers = {}
    session = None
    for call in calls:
        request, text = call["request"], call["result"]
        require(len(text.encode()) == request["returned_bytes"], "Wrong charge")
        if not request["ok"]:
            require(not call["rows"], "Failed read credited source")
            continue
        name = call["name"]
        if name in ("git_search", "git_read"):
            _page(call, pin, text)
            continue
        require(arm == "stable", "Unexpected non-Git request")
        if name == "check_decision":
            require(session and not call["rows"], "Unexpected decision proof")
            continue
        require(name in ("start_source", "discover", "inspect"), "Wrong control tool")
        # The plain arm has no separate wire. Even older receipts without
        # a trace must supply the original pin and compact index.
        page = _page({**call, "trace": {}}, pin, text)
        if name == "start_source":
            require(session is None, "Repeated start")
            session = page.get("session")
        require(
            session and page.get("session") == session, "Unexpected control session"
        )
        if name == "inspect":
            path = offers.get(call["args"]["ref"])
            require(path is not None, "Unknown offer")
            require(
                all(row[0] == 0 for row in page["items"]), "Unexpected control index"
            )
            require(all(row[0] == path for row in call["rows"]), "Wrong offer path")
        for choice in page.get("suggestions", []):
            ref, path = choice["request"]["ref"], choice["path"]
            require(offers.setdefault(ref, path) == path, "Conflicting offer path")


def _render(view, call, page):
    if call["name"] != "inspect" or "trace" not in call:
        return view.deliver(page)

    requested = False

    def recorded(op, **kwargs):
        nonlocal requested
        require(
            not requested and op == "inspect" and kwargs == call["trace"]["inspection"],
            "Different candidate inspection request",
        )
        requested = True
        return page

    rendered = view.inspect(recorded, call["args"]["labels"])
    require(requested, "Missing candidate inspection request")
    return rendered


def _task(record, key, times, view_factory=DecisionView, matches=None):
    event, calls, raw = record["event"], record["events"], record["raw_answer"]
    require(
        (event["id"], event["arm"]) == (key, "managed")
        and event["limits"]["budget_bytes"] == RELEASE_BUDGET
        and event["requests"] == [call["request"] for call in calls]
        and event["answer_sha256"] == sha256(raw.encode()).hexdigest(),
        "Attempt does not match schedule, limits or transcript",
    )
    pin = dict(repo=event["repo"], sha=event["sha"], scope="")
    labeled = any("trace" in c for c in calls)
    require(not labeled or all("trace" in c for c in calls), "Mixed transcript formats")
    original = _RecordedDisplay(pin) if labeled else None
    view = view_factory(**pin, max_bytes=65536)
    lines, files, displayed = {}, {}, {}
    inspection_sizes = []
    wire_bytes = wire_calls = reviewed = 0
    old = new = failed = failed_bytes = delivered = 0
    for call in calls:
        request = call["request"]
        size = request["returned_bytes"]
        require(
            type(request["ok"]) is bool
            and type(size) is int
            and size == len(call["result"].encode()),
            "Wrong recorded charge",
        )
        old += size
        trace = call.get("trace", {})
        wire = trace.get("wire")
        if not labeled and request["ok"]:
            wire = call["result"]
        review = call.get("name") == "review_claim"
        if wire is not None and not review:
            require(isinstance(wire, str), "Invalid recorded wire")
            cost = len(wire.encode())
            wire_bytes += cost
            wire_calls += 1
            if labeled and call["name"] == "inspect":
                inspection_sizes.append(cost)
        if not request["ok"]:
            require(not call["rows"], "Failed reply contains source")
            failed += 1
            failed_bytes += size
            new += size
            continue
        if review:
            require(not call["rows"] and not trace, "Claim review contains source")
            reviewed += 1
            new += size
            continue
        if labeled and (call.get("name") not in SOURCE_CALLS or not wire):
            if matches is not None:
                # No way to reconstruct this page or the state for later reads.
                return None
            raise ValueError("Unsupported call or missing source wire")
        page = _page(call, pin, wire)
        for path, a, b, text in call["rows"]:
            require(text.count("\n") == b - a, "Invalid recorded range")
            delivered += b - a + 1
            for n, line in enumerate(text.split("\n"), a):
                require(lines.setdefault((path, n), line) == line, "Conflicting lines")
        if original:
            original.check(call, page, lines)
        start = perf_counter_ns()
        rendered = _render(view, call, page)
        times.append((perf_counter_ns() - start) / 1e6)
        if labeled and matches is not None:
            matches.append(rendered == call["result"])
        new += len(rendered.encode())
        _decode(rendered, files, displayed)
        require(displayed == lines == view.lines, "Source coverage changed")
        require(
            files == {t: p for p, t in view.refs.files.items()}, "Wrong file labels"
        )
    if labeled:
        require(
            inspection_sizes == record.get("raw_group_inspect_bytes", inspection_sizes),
            "Wrong inspection wire sizes",
        )
    return dict(
        tasks=1,
        labeled_tasks=int(labeled),
        calls=len(calls),
        wire_calls=wire_calls,
        wire_bytes=wire_bytes,
        review_calls=reviewed,
        failed_calls=failed,
        failed_bytes=failed_bytes,
        original_bytes=old,
        view_bytes=new,
        delta_bytes=new - old,
        original_over_16k=old > RELEASE_BUDGET,
        view_over_16k=new > RELEASE_BUDGET,
        delivered_lines=delivered,
        unique_lines=len(lines),
        retained_lines=len(view.lines),
        **_citations(raw, view, lines, original),
    )


def _comparison(calls, matches, same_invocation):
    reasons = set()
    if not calls:
        reasons.add("no_calls")
    if same_invocation is not True:
        reasons.add("invocation_unconfirmed")
    for i, call in enumerate(calls):
        if not call["request"]["ok"]:
            reasons.add("error")
        if not call["trace"].get("wire"):
            reasons.add("missing_wire")
        if call.get("name") not in SOURCE_CALLS:
            reasons.add("unhandled_call")
        if (call.get("name") == "start_source") != (i == 0) or not isinstance(
            call.get("args"), dict
        ):
            reasons.add("different_invocation")
    if not all(matches):
        reasons.add("changed_display")
    return dict(
        equal_pages=matches.count(True),
        changed_pages=matches.count(False),
        identical_display=not reasons and len(matches) == len(calls),
        reasons=sorted(reasons),
    )


def replay(
    trial,
    seal,
    *,
    view_factory=DecisionView,
    compare_display=False,
    same_invocation=False,
):
    """Optionally compare full displayed strings by zero-padded scheduled slot.

    Set same_invocation only when the caller has independently checked the tool
    and prompt contract. Equality concerns recorded pages only, never reuse of
    decisions, grades, model behavior or timing.
    """
    archive = CompletedTrial(trial, seal)
    schedule = archive.read("schedule.json")
    slots = {}
    for i, (key, arm) in enumerate(schedule):
        require(arm in ARMS, "Unknown arm")
        if arm == "managed":
            require(key not in slots, "Duplicate managed attempt")
            slots[key] = f"attempts/{i:03d}.gz"
    require(slots, "No managed attempts")
    totals = Counter(
        empty_answers=0,
        invalid_answers=0,
        invalid_citations=0,
        citations=0,
        citation_hits=0,
    )
    times, comparisons = [], {}
    incomplete = False
    for key, name in slots.items():
        record = archive.read(name)
        matches = [] if compare_display else None
        stats = _task(record, key, times, view_factory, matches)
        if stats is None:
            incomplete = True
        else:
            totals.update(stats)
        calls = record["events"]
        if compare_display and (not calls or "trace" in calls[0]):
            comparisons[Path(name).stem] = _comparison(calls, matches, same_invocation)
    archive.recheck()
    report = dict(
        measurement="Offline reply replay only. No new grades or accuracy estimates.",
        seal=seal,
        model_calls=0,
    )
    if comparisons:
        report["display_comparison"] = comparisons
    if incomplete:
        return dict(report, incomplete=True)
    return dict(
        report,
        rendered_calls=len(times),
        render_p95_ms=quantile(times) if times else None,
        **totals,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--seal", required=True)
    args = parser.parse_args()
    print(json.dumps(replay(args.trial, args.seal), indent=2, sort_keys=True))
