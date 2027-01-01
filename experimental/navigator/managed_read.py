"""Pinned source reads for investigation. Only delivered ranges become citable."""

import os
import sqlite3
import time
from collections import Counter
from copy import copy

from nexa_code.evidence import result_size
from nexa_code.retrieval import _symbol_matches, open_revision_index, scoped_index

from experimental.decision_context import _runs

from . import directed, intent
from .assertion_links import _owner
from .search import words, Location
from .corpus import require_publication
from .statement_index import lookup


def source_range(s, path, first, last=None, literal=None, *, allow_short=False):
    """Read one authorized Git blob even when the source index is absent."""
    src = s.q.origin(path, first, python=False)
    end = len(src.lines) - int(src.lines[-1] == b"")
    if literal is not None:
        needle = literal.encode()
        first = next((i for i, row in enumerate(src.lines, 1) if needle in row), None)
        if first is None:
            return None
        last = first
    if last is None:
        last = min(end, first + 39)
    if not first <= last <= first + 199 or (last > end and not allow_short):
        raise ValueError("Requested range outside file or over 200 lines")
    last = min(last, end)
    return [path, first, last, b"\n".join(src.lines[first - 1 : last]).decode("utf-8")]


def indexed_lead(s, question, symbols):
    """Read one bounded lead without opening or synthesizing the ranking catalog."""
    prefix = os.fsencode(s.scope + "/" if s.scope else "")
    with open_revision_index(s.rev, ranking=False) as (db, snapshot):
        db, params, result = scoped_index(db, snapshot, s.rev, s.scope, prefix, False)
        if symbols:
            answer = _symbol_matches(db, params, result, symbols[0], 1)
            if answer["truncated"] or not answer["matches"]:
                return None
            hit = answer["matches"][0]
            path, first, last = hit["path"], hit["start_line"], hit["end_line"]
        else:
            query = " AND ".join(f'"{t}"' for t in sorted(words(question))[:12])
            if not query:
                return None
            until = time.monotonic() + 0.03
            db.set_progress_handler(lambda: time.monotonic() > until, 1000)
            try:
                row = db.execute(
                    """SELECT v.path, s.start, s.end
                    FROM ranked CROSS JOIN members m ON m.variant=ranked.variant
                    JOIN variants v ON v.id=m.variant JOIN spans s ON s.id=ranked.span
                    WHERE ranked MATCH ? AND m.snapshot=? AND substr(v.path,1,?)=?
                    LIMIT 1""",
                    (query, *params),
                ).fetchone()
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode != sqlite3.SQLITE_INTERRUPT:
                    raise
                return None
            finally:
                db.set_progress_handler(None, 0)
            if not row:
                return None
            path, first, last = os.fsdecode(row[0]), row[1], row[2]
    return source_range(s, path, first, min(first + 23, last))


def path_read(s, args, out):
    """Only an explicit path window may overrun EOF. Structural spans must match."""
    row = source_range(
        s,
        args["path"],
        args.get("start", 1),
        args.get("end"),
        args.get("literal"),
        allow_short=True,
    )
    if row and row[2] < args.get("end", 0):
        out["short_read"] = dict(requested_end=args["end"], actual_end=row[2])
        out["gaps"].append("end_past_eof")
    return row


def partial_read(s, args, health, out):
    if "ranges" in args:
        # Reject bad addresses before repair takes ownership of the old session.
        # Do not publish a prefix or an unrelated discovery lead while pending.
        _range_rows(s, args["ranges"])
        return None
    if "path" in args:
        return path_read(s, args, out)
    if health["source"] == "ready" and "at" not in args:
        return indexed_lead(s, args["question"], args.get("symbols", []))
    return None


def source_windows(items):
    """Return contiguous seed windows in rank order without inventing missing lines.

    The seed may contain two overlapping views of the same branch. Subtracting
    each view from its successors first can leave isolated blank lines or
    partial statements. Assemble each covered run before subtracting prior reads.
    """
    lines = {}
    rank = {}
    for i, (path, first, last, text) in enumerate(items):
        parts = text.split("\n")
        if len(parts) != last - first + 1:
            raise ValueError("Invalid discovery range")
        for n, line in enumerate(parts, first):
            key = path, n
            if lines.setdefault(key, line) != line:
                raise ValueError("Conflicting bytes in the same source window")
            rank.setdefault(key, i)

    def earliest(row):
        path, first, last, _ = row
        return min(rank[path, n] for n in range(first, last + 1))

    return sorted(_runs(lines), key=earliest)


def distinct(items, seen):
    """Preserve exact lines while removing overlaps within this one pin."""
    spans = list(seen)
    for path, first, last, text in items:
        lines = text.split("\n")
        if len(lines) != last - first + 1:
            raise ValueError("Invalid source range")
        for a, b in directed._unread(Location(path, "", "", first, last), spans):
            yield [path, a, b, "\n".join(lines[a - first : b - first + 1])]
        spans.append((path, first, last))


def add_rows(s, out, rows, room):
    for row in distinct(
        rows, s.read_spans + [(p, a, b) for p, a, b, _ in out["items"]]
    ):
        if result_size(out) + result_size(row) + 64 > room:
            out["gaps"].append("range_exceeds_budget")
            break
        out["items"].append(row)


def _supplements(trial, shown):
    """Prefer short hits, then finish the code they refer to if it fits."""

    def touches(loc):
        return any(
            path == loc.path and a <= loc.end + 1 and loc.start <= b + 1
            for path, a, b in shown
        )

    leads = sorted(trial.text_leads, key=touches, reverse=True)
    owners = {}
    for loc in leads:
        if loc.path.endswith(".py"):
            owner = _owner(trial.catalog, loc.path, loc.start)
            if owner and loc.end <= owner.end:
                owners[owner] = None
                if owner.end - owner.start < 16:
                    yield owner, owner.start, owner.end
                if loc.end - loc.start < 16:
                    yield (
                        loc,
                        max(owner.start, loc.start - 1),
                        min(owner.end, loc.end + 1),
                    )
        if loc.end - loc.start < 16:
            yield loc, loc.start, loc.end

    if owners and trial.catalog.prepared:
        index = lookup(trial.catalog.prepared, owners)
        for loc in owners:
            facts = index.get((loc.blob, loc.start), ())
            reads = {
                v
                for row in facts
                if any(p == loc.path and a <= row.start <= b for p, a, b in shown)
                for v in row.reads
                if v.isupper()
            }
            reads.difference_update(v for row in facts for v in row.writes)
            if reads:
                module = index.get((loc.blob, 0), ())
                counts = Counter(v for row in module for v in row.writes)
                for row in module:
                    if row.kind == "bind" and any(
                        v in reads and counts[v] == 1 for v in row.writes
                    ):
                        yield loc, row.start, row.end
    for loc in owners:
        if loc.end - loc.start >= 16 and (loc.end - loc.start < 32 or loc in leads):
            yield loc, loc.start, loc.end


def _complete(trial, out, room, previous, *, visible_only=False):
    """Spend spare bytes only. Never replace opened rows or renumber their handles."""
    rows = out["items"]
    left = room - result_size(out)
    if not rows or left < 128:
        return
    shown = previous + [(p, a, b) for p, a, b, _ in rows]
    allowed = {row[0] for row in rows}
    trial.seed_lines = {}
    with trial.q.batch_blobs():
        for loc, start, end in _supplements(trial, shown):
            if visible_only and loc.path not in allowed:
                continue
            trial.check_time()
            if end - start >= 200:
                continue
            target = Location(loc.path, loc.blob, "", start, end)
            gaps = list(directed._unread(target, shown))
            if not gaps:
                continue
            raw = trial._lines(target)
            # Fit a whole gap or skip it. A large match must not starve later hits.
            extra = []
            for a, b in gaps:
                text = trial._excerpt(raw, a, b)
                if text.get("encoding"):
                    break
                extra.append([loc.path, a, b, text["text"]])
            else:
                cost = sum(result_size(row) + 1 for row in extra)
                if cost <= left:
                    rows.extend(extra)
                    shown.extend(tuple(row[:3]) for row in extra)
                    left -= cost
                    if left < 64:
                        break


def _range_rows(s, requests):
    rows = []
    for request in requests:
        s.check_time()
        row = source_range(
            s, request["path"], request["start"], request["end"], allow_short=True
        )
        rows.append(row)
    return rows


def _ranges(s, out, requests, cap):
    """Resolve every address on this pin before publishing a budgeted prefix."""
    rows = _range_rows(s, requests)
    for i, row in enumerate(rows):
        if row[2] < requests[i]["end"]:
            out.setdefault("short_ranges", []).append([i, row[2]])
    if "short_ranges" in out:
        # The EOF status must fit even if the byte allowance also runs out.
        cap -= result_size("end_past_eof") + 1
    s.anchor = None
    for i, row in enumerate(rows):
        add_rows(s, out, [row], cap)
        if out["gaps"]:
            out.update(state="partial", next_range=i)
            break
    if not out["items"] and not out["gaps"]:
        out["already_opened"] = True
    if "short_ranges" in out:
        out["gaps"].append("end_past_eof")
        out["state"] = "partial"
    s.catalog.validate(s.rev)
    s.check_time()
    return out


def _offer_windows(s, trial, out, args):
    """Defer whole source windows only if one compact inspection can reopen all."""
    items = out["items"]
    if "initial_files" in args:
        # Keep the original ranking within each partition. Never merge
        # disjoint spans or use a basename as a source identity.
        paths = list(dict.fromkeys(row[0] for row in items))
        selected = set(paths[: args["initial_files"]])
        shown = [row for row in items if row[0] in selected]
        tail = [row for row in items if row[0] not in selected]
    else:
        count = args["initial_windows"]
        shown, tail = items[:count], items[count:]
    if not 1 <= len(tail) <= 16 or s.calls_left < 2:
        return
    locations = {}
    deferred = []
    for path, start, end, _ in tail:
        entry = s.q.entries.get(path)
        if not entry:
            return
        # Name the most specific overlapping discovery result. Coordinates are
        # authoritative and never grant a wider read than the original window.
        matches = (
            loc
            for loc in trial.locations.values()
            if loc.path == path and loc.start <= end and start <= loc.end
        )
        match = min(matches, key=lambda loc: loc.end - loc.start, default=None)
        name = match.name if match else ""
        loc = Location(path, entry.oid, name, start, end)
        ref = s._handle(loc)
        locations[ref] = loc
        deferred.append([path, start, end, name, ref])
    head = dict(
        out,
        items=shown,
        deferred=deferred,
        state="partial",
        gaps=[*out["gaps"], "deferred_source"],
    )
    # The second reply repeats the pin and includes compact column names.
    # Leave room for both ledgers and the inspect packing reserve.
    follow = dict(
        repo=s.rev.repo,
        sha=s.rev.sha,
        scope=s.scope,
        session=out["session"],
        operation="inspect",
        omitted=[],
        columns=["input", "start", "end", "text", "encoding"],
        items=[[i, a, b, t, "utf-8"] for i, (_, a, b, t) in enumerate(tail)],
    )
    if (
        result_size(head) >= result_size(out)
        or result_size(head) + result_size(follow) + 128 > s.remaining
    ):
        return
    s.locations.update(locations)
    out.update(head)
    return result_size(follow) + 128


def _finish_seed(s, trial, out, args, cap):
    """Keep the original preview and declarations reachable before adding context."""
    preview = "initial_windows" in args or "initial_files" in args
    head = dict(out) if preview else out
    reserve = _offer_windows(s, trial, head, args) if preview else None
    room = cap - (1024 if s.calls_left > 1 else 0)
    if args.get("declarations") == "python":
        room = min(room, s.remaining - (reserve or 0))
        _add_declarations(s, head, room)
        if trial.text_leads:
            deferred = [tuple(row[:3]) for row in head.get("deferred", ())]
            _complete(trial, head, room, s.read_spans + deferred, visible_only=preview)
        return head
    if not trial.text_leads or (preview and s.calls_left > 1 and not reserve):
        return head
    # Keep the original grouping when the longer tail cannot be reopened.
    _complete(trial, out, room, s.read_spans)
    if reserve and not _offer_windows(s, trial, out, args):
        return head
    return out


def _add_declarations(s, out, room):
    """Spend only spare bytes after the original reads and reopening reserve."""
    from .declarations import declarations

    remaining = min(512, room - result_size(out))
    if remaining <= 0:
        return
    added = []
    for row in declarations(s, out):
        cost = result_size(row) + 1
        if cost > remaining or any(
            p == row[0] and lo <= row[2] and row[1] <= hi for p, lo, hi in s.read_spans
        ):
            continue
        added.append(row)
        remaining -= cost
        if len(added) == 2:
            break
    # A single unseen separator invalidates a citation across two excerpts.
    # Preserve the original row indices and starting lines. Only spend room
    # left after the declarations, and never extend into a deferred window.
    items = out["items"]
    starts = {(p, a) for p, a, _, _ in items}
    for i, (path, first, last, text) in enumerate(items):
        if remaining < 2:
            break
        if (
            not path.endswith(".py")
            or last - first >= 199
            or (path, last + 2) not in starts
            or (path, last + 1) in starts
            or any(p == path and a <= last + 1 <= b for p, a, b in s.read_spans)
        ):
            continue
        s.check_time()
        gap = s.q.origin(path, last, python=False).lines[last]
        if gap.strip(b" \t\r") or len(gap) > remaining:
            continue
        row = [path, first, last + 1, text + "\n" + gap.decode("ascii")]
        cost = result_size(row) - result_size(items[i])
        if cost <= remaining:
            items[i] = row
            remaining -= cost
    out["items"].extend(added)


def answer(s, sid, args, server, *, initial):
    guard = require_publication.set(True)
    try:
        return _answer(s, sid, args, server, initial=initial)
    finally:
        require_publication.reset(guard)


def _answer(s, sid, args, server, *, initial):
    from .managed_links import exact_lookup, linked

    s.check_time()
    s.catalog.validate(s.rev)
    question = args["question"]
    cap = s.remaining - 72
    out = dict(
        repo=s.rev.repo,
        sha=s.rev.sha,
        scope=s.scope,
        session=sid,
        state="ready",
        items=[],
        gaps=[],
    )
    if "ranges" in args:
        return _ranges(s, out, args["ranges"], cap)
    relation = args.get("relation")
    source = None
    trial = None
    if not initial and not args.keys() & {"path", "symbols", "at"} and s.anchor:
        if not relation and words(question).intersection(
            {"test", "tests", "assertion", "assertions"}
        ):
            relation = "test"
        if relation:
            source = s.anchor
    if "at" in args:
        if args["at"] >= len(s.read_spans):
            raise ValueError("Select an opened excerpt by its zero-based index")
        path, first, last = s.read_spans[args["at"]]
        line = args.get("line", first)
        if not first <= line <= last:
            raise ValueError("Choose a line within the selected excerpt")
        source = path, line
    elif "path" in args:
        row = path_read(s, args, out)
        if row:
            add_rows(s, out, [row], cap)
            if (
                "short_read" in out
                and not out["items"]
                and "range_exceeds_budget" not in out["gaps"]
            ):
                out["already_opened"] = True
            source = row[0], row[1]
        else:
            out["gaps"].append("literal_absent_in_file")
    elif "symbols" in args:
        out["symbols"] = {}
        for sym in args["symbols"]:
            result = exact_lookup(s, sym, limit=4, offset=args.get("offset", 0))
            if result_size(out) + result_size(result) + result_size(sym) + 96 > cap:
                out["gaps"].append("symbols_exceed_budget")
                break
            out["symbols"][sym] = result
            out["gaps"].extend(result["gaps"])
            if result["status"] != "unique":
                out["gaps"].append("symbol_" + result["status"])
                continue
            hit = result["matches"][0]
            line, end = hit["start"], hit["end"]
            if end > line + 199:
                out["gaps"].append("definition_clipped")
            row = source_range(s, hit["path"], line, min(line + 199, end))
            add_rows(s, out, [row], cap)
            if len(args["symbols"]) == 1:
                source = hit["path"], line
    elif not source:
        if relation and not initial:
            raise ValueError(
                "Select the opened implementation with at, path or symbols"
            )
        trial = copy(s)
        trial.locations = {}
        trial.terms = {}
        trial.discovery_pages = {}
        trial.pages = set()
        if initial and cap >= 5600:
            # The seed already accounts for its own metadata and suggestions.
            # Repack unique source into the managed response independently.
            trial.remaining = s.remaining
            trial.text_leads = []
            page = directed.discover(trial, sid, True, question=question, read="seed")
        elif cap >= 1024:
            trial.read_spans = s.read_spans.copy()
            page = directed.discover(
                trial,
                sid,
                False,
                question=question,
                read="code",
                budget=min(cap - 160, 4096),
            )
        else:
            page = dict(items=[], partial=True)
        if page.get("encodings"):
            raise ValueError("Managed evidence requires UTF-8 source")
        if page.get("gap"):
            out["gaps"].append(page["gap"])
        if page.get("partial"):
            out["gaps"].append("partial_discovery")
        add_rows(s, out, source_windows(page["items"]), cap)
        if page.get("suggestions") and s.calls_left > 1:
            # Only publish handles for the addresses actually offered, never the
            # unpublished discovery page. The client can choose a targeted inspect.
            offers = [
                {key: row[key] for key in ("path", "match", "request")}
                for row in page["suggestions"]
            ]
            if result_size(out) + result_size(offers) + 24 <= cap:
                out["suggestions"] = offers
                for offer in offers:
                    ref = offer["request"]["ref"]
                    s.locations[ref] = trial.locations[ref]
                    s.terms[ref] = trial.terms.get(ref, set())
            else:
                out["gaps"].append("suggestions_exceed_budget")
        if page.get("items") and not out["items"] and not out["gaps"]:
            out["already_opened"] = True
        if relation:
            out["gaps"].append("select_implementation")
    if source:
        s.anchor = source
    elif "symbols" in args or "path" in args:
        s.anchor = None
    if relation and source:
        room = cap - result_size(out) - 128
        if room >= 1024:
            more = linked(
                s,
                *source,
                kind=relation,
                limit=4,
                max_bytes=min(room, 6144),
                offset=args.get("offset", 0) if "at" in args else 0,
            )
            for k in ("links", "leads", "truncated", "next_offset"):
                if more.get(k):
                    out[k] = more[k]
            out["gaps"].extend(more["gaps"])
            via = []
            for link in more["links"]:
                for path, first, last in link["via"]:
                    if last - first >= 200:
                        out["gaps"].append("binding_clipped")
                    else:
                        via.append(source_range(s, path, first, last))
            add_rows(s, out, more["items"] + via, cap)
        else:
            out["gaps"].append("links_exceed_budget")
    kinds = args.get("context", intent.providers(question))
    if kinds:
        room = min(3072, cap - result_size(out) - 160)
        if room >= 1024:
            view = copy(s)
            extra = server._context_page(
                view, question, kinds, room, time.monotonic(), None
            )
            if hasattr(view, "context_generation"):
                if (
                    getattr(s, "context_generation", view.context_generation)
                    != view.context_generation
                ):
                    extra = dict(gaps=["context:generation_changed"])
                else:
                    s.context_generation = view.context_generation
            out["context"] = extra
            out["gaps"].extend(out["context"].get("gaps", []))
        else:
            out["gaps"].append("context_exceeds_budget")
    if not (out["items"] or out.get("links") or out.get("context") or out.get("gaps")):
        if s.read_spans and source:
            out["already_opened"] = True
        else:
            out["gaps"].append("no_new_source")
    out["gaps"] = list(dict.fromkeys(out["gaps"]))
    if out["gaps"]:
        out["state"] = "partial"
    if initial and trial is not None:
        out = _finish_seed(s, trial, out, args, cap)
    # A miss can mean an incomplete module prefix. Never spend a source
    # window on a suggestion or silently resolve a different owner.
    for name, match in out.get("symbols", {}).items():
        if match["status"] == "absent" and "." in name:
            match["hint"] = (
                "Try the full dotted path from the repository root, including any "
                "src directory, or search the bare name and verify its owner."
            )
            if result_size(out) > cap:
                del match["hint"]
            break
    s.catalog.validate(s.rev)
    s.check_time()
    return out
