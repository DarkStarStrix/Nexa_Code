"""Plan missing Python passages from the graph of a single pinned discovery.

Edges are local lexical hypotheses. They do not certify a runtime binding.
"""

from collections import defaultdict

from nexa_code.retrieval import is_test_path

from .search import words
from .structural import Choice


def _graph(facts):
    """Index both directions. A reverse edge holds no call sites of its own."""
    names = defaultdict(list)
    for loc in facts:
        names[loc.name.rsplit(".", 1)[-1]].append(loc)
    graph = defaultdict(dict)
    for loc, rows in facts.items():
        for row in rows:
            for name in row.calls:
                targets = names.get(name, ())
                if len(targets) != 1 or targets[0] == loc:
                    continue
                other = targets[0]
                graph[loc].setdefault(other, []).append(row)
                graph[other].setdefault(loc, [])
    return graph


def _visible(row, seen):
    return all(i in seen for i in range(row.start, row.end + 1))


def _routes(facts, covered, terms, tests, origins, queue):
    """A common topic alone cannot open a new implementation."""
    graph = _graph(facts)
    sources = {loc: i for i, loc in enumerate(origins)}
    # On a test query the global search interleaves role leaders. Do not
    # substitute a weaker test when the leader has already been read.
    witness = next((n for n in queue[:2] if is_test_path(n.path)), None)
    has_test = any(is_test_path(n.path) for n in origins)
    for loc, rows in facts.items():
        seen = covered.get(loc.path, {})
        if not rows or _visible(loc, seen):
            continue
        anchors = sorted(graph[loc].keys() & sources.keys(), key=sources.get)
        source = sources.get(loc, sources[anchors[0]] if anchors else 0)
        topics = (terms & words(loc.name)).union(
            *(terms.intersection(row.terms) for row in rows)
        )
        if is_test_path(loc.path):
            if (
                tests
                and loc == witness
                and loc.name.split(".")[-1].startswith("test")
                and (not has_test or len(anchors) >= 2 or len(topics) >= 4)
            ):
                yield loc, source, "test_candidate", []
            continue

        direct = [
            a
            for a in anchors
            if any(_visible(r, covered.get(a.path, {})) for r in graph[a][loc])
        ]
        local = [a for a in direct if a.path == loc.path]
        if loc in sources:
            if len(topics) >= 2 and (
                any(is_test_path(a.path) for a in direct) or (local and source == 0)
            ):
                yield loc, source, "called_continuation", []
            continue

        # A call shared by two inspected functions can have very little
        # lexical overlap with the question (e.g. a conversion helper).
        if len(local) >= 2 and loc.end - loc.start < 16 and topics:
            yield loc, sources[local[0]], "shared_callee", []
            continue
        if loc not in queue[:4]:
            continue
        sites = [r for a in anchors for r in graph[loc][a]]
        between = any(
            a != b and graph[a][loc] and graph[loc][b] for a in anchors for b in anchors
        )
        if between and len(topics) >= 3:
            yield loc, source, "call_bridge", sites
        elif direct and sources[direct[0]] < 2 and len(topics) >= 5:
            yield loc, sources[direct[0]], "ranked_callee", []


def _window(loc, rows, seen, terms, sites):
    """Rank contiguous unread passages. Never score through an already read gap."""
    hits = [(r, terms.intersection(r.terms)) for r in rows if r.end not in seen]
    options = []
    for row, group in hits:
        if not group and row not in sites:
            continue
        start = max(loc.start, row.start - 6)
        end = min(loc.end, start + 25)
        if loc.end - loc.start < 32:
            start, end = loc.start, loc.end
        if row.end > end:
            continue
        start = max((i + 1 for i in range(start, row.end) if i in seen), default=start)
        end = min((i - 1 for i in range(row.end, end + 1) if i in seen), default=end)
        inside = [t for s, t in hits if start <= s.start and s.end <= end]
        score = len(set().union(*inside)) + sum(
            start <= s.start and s.end <= end for s in sites
        )
        options.append((score, -row.end, start, end))
    if options:
        score, neg_point, start, end = max(options)
        return start, end, -neg_point, score
    if loc.end - loc.start < 32 and not any(
        i in seen for i in range(loc.start, loc.end + 1)
    ):
        return loc.start, loc.end, loc.start, 0


def plan_passages(facts, covered, terms, tests, origins, queue):
    """Choose intervals after comparing paths. Offer a shorter fit on overflow."""
    choices = []
    for loc, source, kind, sites in _routes(
        facts, covered, terms, tests, origins, queue
    ):
        window = _window(loc, facts[loc], covered.get(loc.path, {}), terms, sites)
        if window:
            start, end, point, score = window
            if kind == "called_continuation" and (not score or end - start < 4):
                continue
            choices.append((Choice(loc, start, end, source, kind, score), point))
    for x, point in sorted(
        choices, key=lambda p: (-p[0].strength, p[0].source, p[0].loc.path, p[0].start)
    ):
        yield x
        if x.end - x.start > 10:
            yield Choice(
                x.loc,
                max(x.start, point - 3),
                min(x.end, point + 6),
                x.source,
                x.link,
                x.strength,
            )
