"""Export only numeric observations, fixed labels and opaque IDs. Never raw agent content."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from collections import Counter, defaultdict

from ..decisions import delivered
from ..metrics import evidence, require


def instant(ms):
    # Receipts record relative offsets. Do not infer wall timestamps or queue order.
    return (
        datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=ms)
    ).isoformat(timespec="microseconds")


def outcome(row):
    if row["wrong"]:
        return "false_claim"
    if row["full"]:
        return "supported"
    return "incomplete_with_pins" if row["retrieved"] else "incomplete_missing_pins"


def direct_by_round(attempt, row, rounds):
    """Attribute a valid citation to exactly one delivered excerpt, if identifiable."""
    direct = Counter()
    if not row["direct"]:
        return direct
    raw = (
        attempt["answer"]
        .strip()
        .removeprefix("```json")
        .removeprefix("```")
        .removesuffix("```")
    )
    citations = json.loads(raw)["citations"]
    # Earlier clients cited by file. A range returned twice cannot uniquely
    # attribute the contribution. Keep it separate from evidence of a later read.
    spans = [(i, p, a, b) for i, items in enumerate(rounds) for p, a, b, _ in items]
    for citation, accepted in zip(citations, row["accepted"], strict=True):
        if not accepted:
            continue
        ref, first, last = citation
        matches = {
            i
            for j, (i, p, a, b) in enumerate(spans)
            if (ref == j if "pages" in attempt else ref == p)
            and a <= first <= last <= b
        }
        require(matches, "Accepted citation outside returned ranges")
        direct[next(iter(matches)) if len(matches) == 1 else -1] += 1
    require(sum(direct.values()) == row["direct"], "Direct citation mismatch")
    return direct


def observations(attempt, row, sha, key):
    """Each child is one read round. Legacy discovery + inspect form one round."""
    seed, extra = delivered(attempt, row["repo"], sha)
    pages = attempt.get("pages")
    if pages:
        rounds = [p["items"] for p in pages]
        elapsed = attempt["elapsed"]
        durations = attempt["times"]
    else:
        rounds = [seed]
        elapsed = [attempt.get("first_ms") or sum(row["times"][:2])]
        durations = [sum(row["times"][:2])]
        if "follow" in attempt:
            rounds.append(extra)
            elapsed.append(attempt["returned_ms"])
            durations.append(attempt["extra_ms"])
    require(
        len(rounds) == len(attempt["actions"]) == len(elapsed) == len(durations),
        "Unmatched trace actions",
    )
    direct = direct_by_round(attempt, row, rounds)
    seen = set()
    for i, items in enumerate(rounds):
        action = attempt["actions"][i - 1]["action"] if i else "initial"
        require(
            action in {"initial", "read", "code", "test", "before", "after", "find"},
            "Unknown action",
        )
        result = evidence(items, key)
        hits = set(result["hits"])
        yield (
            action,
            elapsed[i],
            durations[i],
            dict(
                excerpts=len(items),
                direct=direct[i],
                unattributed=direct[-1] if i == 0 else 0,
                useful=result["useful"],
                new_pins=len(hits - seen),
                already_covered=len(seen) == row["pins"],
                closes=len(seen) < row["pins"] == len(seen | hits),
            ),
        )
        seen.update(hits)
    require(seen == set(map(tuple, row["hits"])), "Trace coverage differs from grade")


def spans(study, attempt, row, sha, key):
    tag = f"{study}/{row['k']}/{row['v']}/{row['c']}"
    trace = sha256(tag.encode()).hexdigest()[:32]
    arm = f"dev{row['v']}"

    def span(i, name, start, end, attrs):
        require(0 <= start <= end <= row["submit_ms"] + 0.01, "Invalid span time")
        return dict(
            trace_id=trace,
            span_id=f"{i + 1:016x}",
            parent_span_id=f"{1:016x}" if i else "",
            name=name,
            kind="SPAN_KIND_INTERNAL",
            start_time=instant(start),
            end_time=instant(end),
            status=dict(code="STATUS_CODE_UNSET"),
            scope=dict(name="benchmarks.halo"),
            resource=dict(attributes={"service.name": f"study-{study}"}),
            attributes={
                "inference.agent_name": arm,
                "openinference.span.kind": "TOOL" if i else "AGENT",
                **attrs,
            },
        )

    usage = row["usage"] or {}
    root = dict(
        budget=row["c"],
        task=row["kind"],
        outcome=outcome(row),
        response_bytes=row["bytes"],
        total_pins=row["pins"],
        direct=row["direct"],
        cited=row["n"],
        cached_tokens=usage.get("cachedInputTokens"),
        **{
            "inference.llm.input_tokens": usage.get("inputTokens"),
            "inference.llm.output_tokens": usage.get("outputTokens"),
        },
    )
    yield span(0, "decision", 0, row["submit_ms"], root)
    for i, (action, end, ms, obs) in enumerate(observations(attempt, row, sha, key), 1):
        yield span(i, action, max(0, end - ms), end, dict(tool_ms=ms, **obs))


def analyze(store, filters):
    """Query HALO itself. Separate semantic outcomes from transport errors."""
    overview = store.get_overview(filters)
    require(
        overview.total_traces == 60 and not overview.missing_parent_count,
        "Expected exactly 60 linked traces",
    )
    traces = store.query_traces(filters, limit=60).traces
    counts = Counter()
    modes = defaultdict(Counter)
    alarms = []
    for trace in traces:
        view = store.view_trace(trace.trace_id)
        require(
            not view.oversized and len(view.spans) == trace.span_count, "Partial trace"
        )
        root, first, *later = view.spans
        require(
            root.name == "decision" and first.name == "initial",
            "Unexpected trace layout",
        )
        require(
            sum(
                x.attributes["direct"] + x.attributes["unattributed"]
                for x in view.spans[1:]
            )
            == root.attributes["direct"],
            "Trace citation mismatch",
        )
        status = root.attributes["outcome"]
        counts[status] += 1
        if status == "false_claim":
            alarms.append(trace.trace_id)
        counts["initial_pins"] += first.attributes["new_pins"]
        counts["followed"] += bool(later)
        counts["follow_gain"] += any(x.attributes["new_pins"] for x in later)
        for child in later:
            a = child.attributes
            mode = modes[child.name]
            mode.update(
                calls=1,
                new_pins=a["new_pins"],
                added=bool(a["new_pins"]),
                empty=not a["excerpts"],
                supporting=bool(a["useful"]),
                closes=a["closes"],
                after_coverage=a["already_covered"],
                cited_after_coverage=a["already_covered"] and bool(a["direct"]),
                accepted=bool(a["direct"]),
                unseen_gain=not a["new_pins"] and bool(a["direct"]),
            )
    require(len(traces) == 60, "Truncated trace query")
    return dict(
        traces=len(traces),
        spans=overview.total_spans,
        counts=dict(counts),
        reads=dict(modes),
        alarm_traces=alarms,
        input_tokens=overview.total_input_tokens,
        output_tokens=overview.total_output_tokens,
    )
