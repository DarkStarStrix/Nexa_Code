"""Secondary candidate discovery over a pinned catalog, independent of the first page."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import zip_longest
import math
import os
import re

from nexa_code.index import CALL_SITES_TABLE
from nexa_code.retrieval import is_test_path, open_revision_index

from .corroboration import corroborated
from .discovery import _neighbors
from .search import Location, QUESTION_FILLER, words

# Avoid treating language about verification as the subsystem being queried.
_ROLE = {"test", "tested", "assertion", "regression"}
_FILLER = _ROLE | set(
    "check trace verify verifie show happen handle through should both then there under still into using each".split()
)


def _forms(word):
    yield word
    if word.endswith("ie"):
        yield word[:-2] + "y"
    for suffix in ("ed", "ing", "ion", "ation", "ment", "er", "ly", "ity"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            root = word[: -len(suffix)]
            yield root
            yield root + "e"
            if root[-1] == root[-2]:
                yield root[:-1]
            break


@dataclass(frozen=True)
class Candidate:
    node: Location
    score: float
    topics: int
    named: bool
    test: bool


def _pool(catalog, scope, terms):
    """Score one vote per concept. Measure rarity in the selected scope."""
    prefix = scope + "/" if scope else ""
    forms = {w: tuple(_forms(w)) for w in sorted(terms - _FILLER)[:40]}
    keys = {t for group in forms.values() for t in group}
    if len(forms) < 2:
        return []
    postings = catalog.prepared.terms(keys) if catalog.prepared else catalog.postings
    # Module-only matches give every sibling the same weight. Keep them
    # separate from body or identifier hits.
    by_topic = {}
    for word, group in forms.items():
        found = {}
        for alias in group:
            for i, field in postings.get(alias, ()):
                if prefix and not catalog.nodes[i].path.startswith(prefix):
                    continue
                if field == 1.1:
                    continue
                found[i] = max(found.get(i, 0), field)
        if found:
            by_topic[word] = found
    if not by_topic:
        return []
    total = max(map(len, by_topic.values()))
    scores = defaultdict(float)
    hits = defaultdict(int)
    named = set()
    # One bit per topic keeps overlap checks cheap even for high-frequency postings.
    for bit, found in enumerate(by_topic.values()):
        weight = 1 + math.log((1 + total) / (1 + len(found)))
        for i, field in found.items():
            scores[i] += weight * (1.35 if field > 1.4 else 1)
            hits[i] |= 1 << bit
            if field > 1.4:
                named.add(i)
    pool = []
    for i, score in scores.items():
        if hits[i].bit_count() < 2:
            continue
        node = catalog.nodes[i]
        leaf = node.name.rsplit(".", 1)[-1]
        test = is_test_path(node.path)
        if not node.path.endswith(".py") or (test and not leaf.startswith("test")):
            continue
        size = node.end - node.start + 1
        pool.append(
            Candidate(
                node,
                score / (1 + 0.12 * math.log1p(size / 20)),
                hits[i],
                i in named,
                test,
            )
        )
    pool.sort(key=lambda c: (-c.score, c.node.path, c.node.start, c.node.name))
    return pool


def _edges(catalog, scope, implementations):
    """Use the target index to look up callers, including methods and tests."""
    names = sorted({p.node.name.rsplit(".", 1)[-1] for p in implementations})
    return caller_sites(catalog, scope, names)


def caller_sites(catalog, scope, names):
    """Return bounded lexical caller sets for target names inside this snapshot."""
    if not names:
        return {}
    prefix = os.fsencode(scope + "/") if scope else b""
    result = defaultdict(set)
    with open_revision_index(catalog._rev, ranking=False) as (db, snapshot):
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (CALL_SITES_TABLE,),
        ).fetchone():
            return {}
        rows = db.execute(
            f"""SELECT c.target,v.path,c.caller
          FROM {CALL_SITES_TABLE} c CROSS JOIN variants v ON v.key=c.key
          CROSS JOIN members m ON m.variant=v.id
          WHERE m.snapshot=? AND c.target IN ({",".join("?" for _ in names)})""",
            (snapshot, *names),
        )
        for name, path, source in rows:
            if path.startswith(prefix) and len(result[name]) < 129:
                result[name].add((os.fsdecode(path), source))
    # Ignore high fan-out names rather than picking the first page of callers.
    return {k: v for k, v in result.items() if len(v) <= 128}


def _rank(catalog, scope, terms, primary):
    """Search by role globally. Independently score callers and callees, then join."""
    if not primary or not catalog:
        return (), ()
    tests = bool(terms & _ROLE)
    terms = terms - QUESTION_FILLER
    pool = _pool(catalog, scope, terms)
    implementations = [x for x in pool if not x.test]
    checks = [x for x in pool if x.test]
    existing = set(primary)
    targets = implementations[:32]
    edges = _edges(catalog, scope, targets)
    by_caller = {(x.node.path, x.node.name): x for x in pool}
    strengths = {}
    for b in targets:
        leaf = b.node.name.rsplit(".", 1)[-1]
        sources = edges.get(leaf, ())
        for key in sorted(sources):
            a = by_caller.get(key)
            if not a or a == b or a.test != tests:
                continue
            if not a.topics & b.topics or (a.topics | b.topics).bit_count() < 4:
                continue
            for item, other in ((a, b), (b, a)):
                if other.node not in existing:
                    continue
                gain = other.score / (1 + math.log1p(len(sources)))
                if gain > strengths.get(item, (0, None))[0]:
                    strengths[item] = (gain, other.node)
    winners = {}
    queues = []
    for role in [implementations, checks] if tests else [implementations]:
        if not role:
            continue
        ranked = sorted(
            role, key=lambda x: x.score + strengths.get(x, (0, None))[0], reverse=True
        )
        queues.append([x.node for x in ranked[:12]])
        winner = ranked[0]
        if winner.node in existing or winner.topics.bit_count() < 3:
            continue
        gain, other = strengths.get(winner, (0, None))
        if gain or winner.named:
            winners[winner.node] = other
    seeds = list(
        dict.fromkeys(list(primary) + [x for role in queues for x in role[:3]])
    )
    neighbors = _neighbors(
        catalog,
        scope,
        [(x, 1, 0) for x in seeds],
        terms | ({"test"} if tests else set()),
    )
    # A graph-only nominee must match its full operation name in the question.
    names = set().union(*(words(n.name.split(".")[-1]) for n in primary))
    vocabulary = {t for w in terms - _FILLER for t in _forms(w)}
    for node in sorted(neighbors, key=lambda n: (n.path, n.start, n.end, n.name)):
        if node in existing or is_test_path(node.path):
            continue
        leaf = words(node.name.split(".")[-1]) - _FILLER
        if len(leaf) >= 2 and leaf <= vocabulary and leaf - names:
            winners.setdefault(node, None)

    def priority(node):
        return (
            -len(words(node.name) & vocabulary),
            -neighbors[node],
            node.path,
            node.start,
            node.name,
        )

    queues.append(sorted(neighbors, key=priority))
    queue = dict.fromkeys(
        [*winners, *(n for row in zip_longest(*queues) for n in row if n)]
    )
    return tuple(winners.items())[:3], tuple(n for n in queue if n not in existing)[:32]


def _variants(terms):
    """Also consider noun-to-verb forms, without altering the first ranking."""
    roots = {r for word in terms for r in _forms(word)}
    for w in terms:
        if w.endswith("ation") and len(w) >= 9:
            stem = w[:-5]
            roots.update((stem, stem + "e"))
            if stem[-1] == stem[-2]:
                roots.add(stem[:-1])
    return roots


class Discovery:
    """Compute the secondary search once, only if the client asks for more."""

    def __init__(self, primary, terms, question):
        self.question = question
        self.seeks_tests = bool(terms & _ROLE)
        self.primary = tuple(primary)
        self.terms = terms
        self.result = None

    def ranked(self, session):
        if self.result is None:
            session.check_time()
            self.result = _rank(
                session.catalog, session.scope, self.terms, self.primary
            )
        return self.result

    def module_matches(self, nodes):
        """Recognize compound filenames even when one term is abbreviated or inflected."""
        initials = {
            "".join(part[0].lower() for part in group)
            for phrase in re.findall(
                r"\b[A-Z][a-z]+(?: +[A-Z][a-z]+){1,4}\b", self.question
            )
            for parts in [phrase.split()]
            for group in [parts, *zip(parts, parts[1:])]
        }
        terms = self.terms - _FILLER - QUESTION_FILLER
        roots = _variants(terms)
        found = set()
        for path in dict.fromkeys(n.path for n in nodes):
            parts = words(os.path.splitext(os.path.basename(path))[0]) - _FILLER
            # Require an independent exact match alongside the weaker alias.
            if parts & terms and any(
                w in initials or roots.intersection(_forms(w)) for w in parts - terms
            ):
                found.add(path)
        return found

    def resume(self, session, matches, preferred, offset, limit):
        _, queue = self.ranked(session)
        # Preserve the front of the original page even if it was byte-clipped.
        # Alternate the independent search with the original deferred stream
        # so a large group of new neighbors cannot starve the old results.
        ordered = {
            (loc.path, loc.start, loc.end): (loc, kind)
            for loc, kind in matches[:preferred]
        }
        secondary = ((node, "definition") for node in queue)
        for pair in zip_longest(secondary, matches[preferred:]):
            for item in pair:
                if item is not None:
                    loc, kind = item
                    ordered.setdefault((loc.path, loc.start, loc.end), (loc, kind))
        # Move corroborated modules ahead of the interleaved tail only.
        # Sort the fixed shortlist, never the offset-dependent extension.
        promoted = self.module_matches(loc for loc, _ in ordered.values())
        if promoted:
            head = list(ordered.items())[:preferred]
            tail = list(ordered.items())[preferred:]
            ordered = dict(
                head + sorted(tail, key=lambda pair: pair[1][0].path not in promoted)
            )
        if len(ordered) <= offset + limit:
            # Do not cap further navigation at the original lexical shortlist.
            tail = session.catalog.match(
                session.rev,
                session.scope,
                self.terms - QUESTION_FILLER,
                offset + limit + 1,
            )
            for loc in tail:
                ordered.setdefault((loc.path, loc.start, loc.end), (loc, "definition"))
        return list(ordered.values())


def _unresolved(origins, rows, loc, other, variants, present):
    """Open a new role or a named gap. Leave competing guesses for pagination."""
    if is_test_path(loc.path):
        return not any(is_test_path(node.path) for _, node in origins)
    # Require corroboration before following a spelling already seen in source.
    if other is not None and any(node == other for _, node in origins):
        leaf = re.escape(loc.name.rsplit(".", 1)[-1])
        call = re.compile(rf"\b{leaf}\s*\(")
        if sum(bool(call.search(row[3])) for row in rows) >= 2:
            return True
    return bool((words(loc.name) & variants) - present)


def windows(session, origins, rows, extra, *, recover=False):
    """Materialize a compact excerpt from each independent discovery lead."""
    if not origins:
        return
    discovery = session.global_candidates.get(origins[0][0])
    if not discovery or any(
        session.global_candidates.get(r) is not discovery for r, _ in origins
    ):
        return
    if len(origins) < 3:
        return
    plan, queue = discovery.ranked(session)
    if not plan and not recover:
        return
    present = words(" ".join(row[3] for row in rows))
    terms = discovery.terms - _FILLER - QUESTION_FILLER
    variants = {v for t in terms for v in _forms(t)}
    for loc, other in plan:
        session.check_time()
        if any(
            x["path"] == loc.path and x["start"] <= loc.end and x["end"] >= loc.start
            for x in extra["items"]
        ):
            continue
        for x in extra["items"]:
            present.update(words(x["text"]))
        if not _unresolved(origins, rows, loc, other, variants, present):
            continue
        index = next((i for i, (_, x) in enumerate(origins) if x == other), 0)
        lines = session._lines(loc)
        test = is_test_path(loc.path)
        target = other.name.rsplit(".", 1)[-1] if other else None
        hits = []
        for n in range(loc.start, min(loc.start + 384, loc.end + 1)):
            text = lines[n - 1][:512].decode("utf-8", "replace").strip()
            found = words(text) & variants
            effect = text.startswith(
                ("raise ", "return ", "assert ", "self.assert", "with pytest.raises")
            )
            if target and target + "(" in text:
                found.add(target + "(")
            hits.append((found, effect))
        width = min(12, len(hits))

        def score(i):
            window = hits[i : i + width]
            tokens = set().union(*(h for h, _ in window))
            return (
                len(tokens),
                sum(e for _, e in window),
                sum(len(h) for h, _ in window),
            )

        offset = max(range(len(hits) - width + 1), key=score)
        if test and not any(effect for _, effect in hits[offset : offset + width]):
            continue
        start = loc.start + offset
        yield (
            index,
            "global_test" if test else "global_implementation",
            None,
            "",
            loc,
            start,
            start + width - 1,
        )

    if not recover:
        return
    yield from corroborated(
        session,
        discovery,
        origins,
        rows,
        extra,
        _variants(terms),
        queue,
        discovery.seeks_tests,
    )
