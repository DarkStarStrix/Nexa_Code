"""Agent-directed reads. Internal discovery never grants an external file path."""

from nexa_code.evidence import result_size
from nexa_code.index import identity
from nexa_code.retrieval import is_test_path
from experimental.flow_reads import window_request
from nexa_code.extract import module_name

from .global_search import _pool, caller_sites
from .search import Location, words


def _reply(s, sid, mode):
    return dict(
        repo=s.rev.repo,
        sha=s.rev.sha,
        scope=s.scope,
        session=sid,
        operation="discover",
        read=mode,
        columns=["path", "start", "end", "text"],
        items=[],
    )


def _seed(s, sid, question):
    """Fit the established two-stage windows before projecting the actual reply."""
    if s.remaining < 5360 or s.reserve_bytes:
        raise ValueError("Seed requires at least 5360 bytes and no separate reserve")
    original = s.remaining
    # The initial call owns a new unpublished session. Nested planning is local.
    s.calls_left += 1
    page = s.run(
        "discover",
        question=question,
        compact=True,
        addresses_only=True,
        budget=2800,
        limit=8,
        session_id=sid,
    )
    out = _reply(s, sid, "seed")
    win = window_request(page)
    if win:
        win.pop("session")
        win["expand"] = "suggest"
        r = s.run("inspect", session_id=sid, **win)
        for i, a, b, t, enc in r["items"]:
            _append(out, page["items"][i][0], a, b, t, enc)
        for item in r.get("expansion", {}).get("items", []):
            _append(
                out,
                item["path"],
                item["start"],
                item["end"],
                item["text"],
                item.get("encoding"),
            )
        if r.get("suggestions"):
            out["suggestions"] = r["suggestions"]
        if r.get("omitted"):
            out["partial"] = True
    else:
        s.calls_left -= 1
    size = result_size(out)
    if size > original:
        raise ValueError("Seed exceeds session budget")
    s.remaining = original - size
    s.read_spans = [tuple(x[:3]) for x in out["items"]]
    return out


def _append(out, path, a, b, text, enc):
    if enc and enc != "utf-8":
        out.setdefault("encodings", {})[str(len(out["items"]))] = enc
    out["items"].append([path, a, b, text])


def _unread(loc, spans):
    start = loc.start
    for path, a, b in sorted(spans):
        if path != loc.path or b < start or loc.end < a:
            continue
        if a > start:
            yield start, a - 1
        start = b + 1
    if start <= loc.end:
        yield start, loc.end


def _search(s, mode, terms, symbols, source):
    """Separate test and implementation pools. A call name is only a lexical lead."""
    symbol = symbols[0] if symbols else ""
    leaf = symbol.split(".")[-1]
    tests = mode == "test"
    prefix = s.scope + "/" if s.scope else ""
    pool = _pool(s.catalog, s.scope, terms | words(symbol))
    ranked = {r.node: r.score for r in pool if r.test == tests}
    if symbol:
        if tests:
            # Read the target posting, not the whole reverse-call inventory.
            sites = caller_sites(s.catalog, s.scope, [leaf]).get(leaf, ())
            for path, caller in sorted(sites):
                if is_test_path(path):
                    for node in s.catalog.by_path.get(path, ()):
                        if node.name == caller:
                            ranked[node] = ranked.get(node, 0) + 30
        else:
            matches = {}
            for node in s.catalog.nodes:
                if (
                    node.name.rsplit(".", 1)[-1] != leaf
                    or not node.path.startswith(prefix)
                    or is_test_path(node.path)
                ):
                    continue
                full = module_name(node.path) + "." + node.name
                if full == symbol or full.endswith("." + symbol):
                    matches[node] = ranked.get(node, 0) + 30
            ranked = matches

    def rank(loc):
        local = source and source[0] == loc.path
        return (
            -ranked[loc] - (6 if local else 0),
            loc.path,
            loc.start,
            loc.end,
            loc.name,
        )

    return sorted(ranked, key=rank)[:48]


def _adjacent(s, source, mode):
    path, a, b = source
    start, end = (max(1, a - 24), a - 1) if mode == "before" else (b + 1, b + 24)
    # The path comes exclusively from an earlier verified read at this pin.
    s.q.locate(path)
    entry = s.q.entries[path]
    lines = s.q._read_verified_entry(entry).split(b"\n")
    end = min(end, len(lines) - int(not lines[-1]))
    if start <= end:
        yield Location(path, entry.oid, "", start, end)


def _find(s, out, source, literal, n, budget):
    path, a, b = source
    s.q.locate(path)
    entry = s.q.entries[path]
    raw = s.q._read_verified_entry(entry).split(b"\n")
    spans = list(s.read_spans)
    loc = Location(path, entry.oid, "", 1, len(raw) - int(not raw[-1]))
    # Nearby occurrences have priority. Never bridge an interval already read.
    needle = literal.encode()
    matches = [i for i, line in enumerate(raw, 1) if needle in line]
    for center in sorted(matches, key=lambda i: (min(abs(i - a), abs(i - b)), i)):
        s.check_time()
        if len(out["items"]) >= n:
            break
        for lo, hi in _unread(loc, spans):
            if lo <= center <= hi:
                _fit(
                    s,
                    out,
                    loc,
                    raw,
                    spans,
                    center,
                    max(lo, center - 4),
                    min(hi, center + 6),
                    budget,
                )
                break


def _read(s, out, mode, terms, symbols, source, n, budget):
    adjacent = mode in ("before", "after")
    locations = (
        _adjacent(s, source, mode)
        if adjacent
        else _search(s, mode, terms, symbols, source)
    )
    spans = list(s.read_spans)
    for loc in locations:
        s.check_time()
        ranges = list(_unread(loc, spans))
        if not ranges:
            continue
        raw = s._lines(loc)
        if mode == "before":
            lo, hi = ranges[-1]
            center = hi
        elif mode == "after":
            lo, hi = ranges[0]
            center = lo
        else:

            def score(i):
                line = raw[i - 1].decode("utf-8", "replace")
                exact = bool(symbols and symbols[0].split(".")[-1] in line)
                return (len(terms & words(line)) + 2 * exact, -i)

            _, center, lo, hi = max(
                (score(i), i, left, h)
                for left, h in ranges
                for i in range(left, min(h, left + 511) + 1)
            )
        a = max(lo, min(center - 10, hi - 23))
        b = min(hi, a + 23)
        _fit(s, out, loc, raw, spans, center, a, b, budget)
        if len(out["items"]) >= n:
            break


def _fit(s, out, loc, raw, spans, center, a, b, budget):
    while a <= b:
        text = s._excerpt(raw, a, b)
        if not text["text"].strip():
            break
        _append(out, loc.path, a, b, text["text"], text.get("encoding"))
        if result_size(out) <= budget:
            spans.append((loc.path, a, b))
            break
        out["items"].pop()
        out.get("encodings", {}).pop(str(len(out["items"])), None)
        if b - center > center - a:
            b -= 1
        else:
            a += 1


def discover(
    s,
    sid,
    initial,
    *,
    question,
    read,
    at=None,
    literal=None,
    symbols=(),
    budget=None,
    limit=1,
    **unknown,
):
    if unknown or type(limit) is not int or not 1 <= limit <= 3 or len(symbols) > 1:
        raise ValueError(
            "Expected one directed query, at most one symbol and 1–3 reads"
        )
    if read == "find":
        if (
            at is None
            or symbols
            or not isinstance(literal, str)
            or not literal.strip()
            or len(literal) > 256
            or len(literal.splitlines()) != 1
            or "\n" in literal
            or "\r" in literal
        ):
            raise ValueError("Find requires at and one nonempty literal line")
    elif literal is not None:
        raise ValueError("A literal requires find")
    if initial:
        if (
            read != "seed"
            or at is not None
            or symbols
            or budget is not None
            or limit != 1
        ):
            raise ValueError("Start directed navigation with seed and max_bytes")
        s.read_spans = []
        s.seed_lines = {}
        try:
            with s.q.batch_blobs():
                return _seed(s, sid, question)
        finally:
            s.seed_lines = None
    if s.read_spans is None or read not in ("before", "after", "test", "code", "find"):
        raise ValueError("Continue a seed session with before, after, test or code")
    if at is not None and (type(at) is not int or not 0 <= at < len(s.read_spans)):
        raise ValueError("Select a previously returned excerpt")
    if read in ("before", "after") and (at is None or symbols or limit != 1):
        raise ValueError("Adjacent reads need one preceding excerpt index")
    budget = s.remaining if budget is None else budget
    if type(budget) is not int or not 256 <= budget <= s.remaining or not s.calls_left:
        raise ValueError("Investigation limit reached")
    s.check_time()
    if identity(s.rev) != s.key:
        raise ValueError("Changed policy")
    s.catalog.validate(s.rev)
    out = _reply(s, sid, read)
    source = s.read_spans[at] if at is not None else None
    with s.q.batch_blobs():
        if read == "find":
            _find(s, out, source, literal, limit, budget)
        else:
            _read(s, out, read, words(question), symbols, source, limit, budget)
    if not out["items"]:
        out["gap"] = "no_unread_match_fits"
    size = result_size(out)
    if size > budget:
        raise ValueError("No space for response metadata")
    s.catalog.validate(s.rev)
    s.check_time()
    s.read_spans.extend(tuple(x[:3]) for x in out["items"])
    s.remaining -= size
    s.calls_left -= 1
    return out
