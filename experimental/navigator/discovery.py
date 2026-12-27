"""Bound the first page without discarding lower-ranked lexical matches."""

from collections import Counter, defaultdict
import os

from nexa_code.extract import words
from nexa_code.retrieval import is_test_path, linked_definitions, open_revision_index

PAGE = 8


def _target(catalog, row):
    raw, oid, _, name, start, end, _ = row
    definitions = catalog.by_path.get(os.fsdecode(raw), ())
    for loc in definitions:
        if (loc.blob, loc.name, loc.start, loc.end) != (oid, name, start, end):
            continue
        # For a class reference prefer a unique local initializer over its
        # entire class body. Never guess between duplicate definitions.
        if name[:1].isupper():
            constructors = [
                t
                for t in definitions
                if t.name == name + ".__init__" and start <= t.start <= t.end <= end
            ]
            if len(constructors) == 1:
                return constructors[0]
        return loc


def _neighbors(catalog, scope, anchors, terms):
    prefix = os.fsencode(scope + "/") if scope else b""
    votes = defaultdict(float)
    # Use existing committed links only. A high-fanout seed splits its
    # weight across its neighbors. Repeated references in one seed count once.
    with open_revision_index(catalog._rev, ranking=False) as (db, snapshot):
        for anchor, score, _ in anchors:
            seed = (os.fsencode(anchor.path), anchor.blob, "definition", anchor.name)
            rows = linked_definitions(db, (snapshot, len(prefix), prefix), [seed])
            targets = {
                loc
                for row in rows
                if ("test" in terms or not is_test_path(os.fsdecode(row[0])))
                and (loc := _target(catalog, row)) is not None
            }
            for loc in targets:
                votes[loc] += score / len(targets)
    return votes


def _strong_matches(anchors):
    # When tests dominate, keep two competing implementations and the
    # enclosing test for a highly ranked nested fixture.
    protected = set()
    if all(is_test_path(loc.path) for loc, *_ in anchors[:2]):
        protected.update([loc for loc, *_ in anchors if not is_test_path(loc.path)][:2])
        for child, *_ in anchors[:3]:
            protected.update(
                loc
                for loc, *_ in anchors
                if loc.path == child.path
                and loc.start <= child.start <= child.end <= loc.end
            )
    peak = anchors[0][1]
    return [
        loc
        for i, (loc, score, body) in enumerate(anchors)
        if i < 3
        or loc in protected
        or score >= peak * 0.72
        or (body >= 4 and not is_test_path(loc.path))
    ]


def _focused(page, anchors, terms, votes, acronym_matches):
    """Defer weak alternatives without changing the leading inspection seeds."""
    files = {loc.path for loc in page[:2]}
    counts = Counter(loc.path for loc in page)
    body_hits = {loc: body for loc, _, body in anchors}
    first_impl = next((loc for loc in page if not is_test_path(loc.path)), None)

    def encloses_seed(loc):
        return any(
            loc.path == child.path and loc.start < child.start <= child.end <= loc.end
            for child in page[:3]
        )

    def corroborated(loc):
        if is_test_path(loc.path):
            # Similar test names can occur in unrelated suites.
            return loc.path in files and (loc in votes or encloses_seed(loc))
        if loc == first_impl or loc in votes:
            return True
        named = len(set(words(loc.name)) & terms)
        body = body_hits.get(loc, 0)
        if named >= 2 or (body >= 2 and (loc.path in files or loc in acronym_matches)):
            return True
        # Long, isolated definitions often match several common body terms.
        # Look for a second signal before spending a read on them.
        return body >= 4 and (
            counts[loc.path] > 1 or named > 0 or loc.end - loc.start < 12
        )

    tail = [loc for loc in page[3:] if corroborated(loc)]
    # Inspect a nested candidate before its larger enclosing definition.
    tail.sort(key=encloses_seed)
    return page[:3] + tail


def first_page(catalog, scope, ranked, terms, *, acronym_matches=()):
    """Return ordered candidates and an optional preferred first-page size."""
    lexical = [loc for loc, *_ in ranked]
    if len(ranked) < PAGE or len(terms) < 2:
        return lexical, None
    anchors = ranked[:PAGE]
    page = _strong_matches(anchors)
    # With an all-test page, flow inspection can already seek implementation
    # statements. Avoid disabling that route by inserting a class or fixture.
    votes = {}
    if not all(is_test_path(loc.path) for loc, *_ in anchors):
        votes = _neighbors(catalog, scope, anchors, terms)
    if votes and len(page) < PAGE:
        scores = {loc: score for loc, score, _ in ranked}

        def support(loc):
            return votes[loc] + scores.get(loc, 0)

        linked = [
            x for x in votes if x not in page and support(x) >= anchors[0][1] * 0.7
        ]
        linked.sort(key=lambda x: (-support(x), x.path, x.start, x.end, x.name))
        # A short inspection budget may only fit the first few rows. Keep
        # both seeds and the first lexical implementation ahead of new links.
        index = 2
        if all(is_test_path(loc.path) for loc in page[:2]):
            index = next(
                (i + 1 for i, loc in enumerate(page) if not is_test_path(loc.path)), 2
            )
        page[index:index] = linked[: min(2, PAGE - len(page))]
    primary = _focused(page, anchors, terms, votes, acronym_matches)
    return list(dict.fromkeys(primary + page + lexical)), len(primary)
