"""Candidate discovery from a published snapshot. No answer planner or proof claims."""

from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
import json
import math
import os
import re

from .references import References
from .discovery import first_page
from .projection import restore, prepared_for, path_for
from nexa_code.extract import module_name, words as extract_words
from nexa_code.index import SOURCE_FACTS_TABLE, db_path, identity
from nexa_code.retrieval import (
    STOP,
    find_symbols_at,
    is_test_path,
    ranked_candidates,
    revision_snapshot,
    open_revision_index,
)


@dataclass(frozen=True, slots=True)
class Location:
    path: str
    blob: str
    name: str
    start: int
    end: int
    definition: tuple[int, int] | None = None


def words(text):
    return set(extract_words(re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", text))) - STOP


QUESTION_FILLER = frozenset(
    "if that then this with for after before be by do has will an".split()
)


def generation(rev):
    """Invalidate on database replacement or writes, including WAL-only commits."""
    path = db_path(rev.config)

    def stamp(p):
        try:
            stat = os.stat(p)
        except FileNotFoundError:
            return None
        if stat.st_size:
            return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    return stamp(path), stamp(str(path) + "-wal")


def publication(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


class Catalog:
    """Pilot projection of existing definition facts, reusable for one revision."""

    def __init__(self, rev, *, prepared=True, require_prepared=False):
        self.key = identity(rev)
        self._rev = rev
        self.generation = generation(rev)
        self._references = None
        self.postings = defaultdict(list)
        self.nodes = []
        self.by_path = defaultdict(list)
        self.penalty = []
        self.modules = defaultdict(list)
        self.modules_only = {}
        self.path = path_for(rev)
        self.publication = publication(self.path)
        self.prepared = restore(self) if prepared else None
        if self.prepared:
            self.validate(rev)
            return
        if require_prepared:
            raise ValueError("Prepare a matching navigation catalog before priming")
        with open_revision_index(rev, ranking=False) as (db, snapshot):
            rows = db.execute(
                f"""
                SELECT v.path,v.oid,v.module,s.name,s.start,s.end,f.facts
                FROM members m JOIN variants v ON v.id=m.variant
                JOIN spans s ON s.key=v.key AND s.kind='definition'
                LEFT JOIN {SOURCE_FACTS_TABLE} f ON f.key=v.key AND f.name=s.name
                WHERE m.snapshot=? ORDER BY v.path,s.start,s.end,s.name
            """,
                (snapshot,),
            )
            for raw, oid, module, name, start, end, facts in rows:
                path = os.fsdecode(raw)
                fields = dict.fromkeys(json.loads(facts)[0], 1) if facts else {}
                for term in words(module):
                    fields[term] = 1.4 if term in fields else 1.1
                owner, _, leaf = name.rpartition(".")
                fields.update(dict.fromkeys(words(owner), 1.62))
                fields.update(dict.fromkeys(words(leaf), 1.95))
                i = len(self.nodes)
                for term, weight in fields.items():
                    self.postings[term].append((i, weight))
                self.add(path, oid, name, start, end)
            for raw, oid, module, a, b in db.execute(
                """
                SELECT v.path,v.oid,v.module,s.start,s.end FROM members m JOIN variants v ON v.id=m.variant
                JOIN spans s ON s.key=v.key AND s.start=1 AND s.kind='text'
                WHERE m.snapshot=? AND CAST(v.path AS TEXT) GLOB '*.py'
                AND NOT EXISTS (SELECT 1 FROM spans h WHERE h.key=v.key AND h.kind='definition')
                ORDER BY v.path""",
                (snapshot,),
            ):
                self.add_module(os.fsdecode(raw), oid, a, b)
        self.validate(rev)

    def add_module(self, path, oid, a, b):
        self.modules[module_name(path)].append(path)
        self.modules_only[path] = Location(path, oid, "<module>", a, b)

    def add(self, path, oid, name, start, end):
        node = Location(path, oid, name, start, end)
        self.nodes.append(node)
        if not self.by_path[path]:
            self.modules[module_name(path)].append(path)
        self.by_path[path].append(node)
        size = end - start
        self.penalty.append(1 + 0.15 * math.log1p(size / 20) + max(0, size - 70) / 220)

    def current(self, rev):
        if self.key != identity(rev) or self.publication != publication(self.path):
            return False
        now = generation(rev)
        if now == self.generation:
            return True
        # A different checkout may have committed to this database. Only
        # reuse a prepared catalog after rechecking the exact pinned inputs.
        if not self.prepared:
            return False
        with open_revision_index(rev, ranking=False) as (db, snapshot):
            latest = prepared_for(rev, db, snapshot)
        if not latest or latest.key != self.prepared.key or generation(rev) != now:
            return False
        self.generation = now
        return True

    def validate(self, rev):
        if not self.current(rev):
            raise ValueError("Snapshot or index changed. Start a fresh discovery.")

    @cached_property
    def implementation_files(self):
        """Index module basenames for test pairing within this catalog only."""
        paths = defaultdict(list)
        for path in self.by_path:
            if path.endswith(".py") and not is_test_path(path):
                paths[path.rsplit("/", 1)[-1][:-3]].append(path)
        return dict(paths)

    @property
    def references(self):
        if self._references is None:
            self.validate(self._rev)
            with revision_snapshot(self._rev, "", 1, include_failures=False) as (
                db,
                params,
                _,
            ):
                refs = References(db, params[0], self.nodes)
            self.validate(self._rev)
            self._references = refs
        return self._references

    def match(self, rev, scope, terms, limit):
        return [loc for loc, _, _ in self.ranked(rev, scope, terms, limit)]

    def ranked(self, rev, scope, terms, limit, *, preserve=(), matched=None):
        if self.key != identity(rev):
            raise ValueError("Wrong catalog for this repository, commit or policy")
        prefix = scope + "/" if scope else ""
        scores = defaultdict(float)
        overlap = defaultdict(int)
        postings = self.prepared.terms(terms) if self.prepared else self.postings
        for term in sorted(terms):
            rows = postings.get(term, ())
            weight = (
                min(6, 1 + math.log((1 + len(self.nodes)) / (1 + len(rows)))) ** 0.65
            )
            preserve_term = term in preserve
            for i, field in rows:
                if self.nodes[i].path.startswith(prefix):
                    scores[i] += weight * field
                    if preserve_term and matched is not None:
                        matched.add(self.nodes[i])
                    if field == 1:
                        overlap[i] += 1

        def rank(i):
            test = is_test_path(self.nodes[i].path)
            return (
                -scores[i]
                / self.penalty[i]
                * (0.6 if test and "test" not in terms else 1)
            )

        # Keep the node index as the stable tiebreaker without allocating a
        # GC-tracked (score, index) tuple for every matching definition.
        ordered = sorted(scores)
        ordered.sort(key=rank)
        return [(self.nodes[i], -rank(i), overlap[i]) for i in ordered[:limit]]


def _requirement_pins(rev, scope, question, limit):
    """Locate literal pip pins in the scoped snapshot, ahead of Python lookalikes."""
    # Treat punctuation as package separators, never as FTS operators.
    tokens = re.findall(r"[a-z0-9]+(?:[._-]+[a-z0-9]+)*", question.lower())
    requested = {
        token
        for token in tokens
        if token.startswith("requirements") and token.endswith(".lock")
    }
    common = set(
        "a an and are dependency for in is lock of package pin pinned requirements requirements.lock the version what where which".split()
    )
    names = {
        re.sub(r"[-_.]+", "-", token)
        for token in tokens
        if token not in common | requested
    }
    if not names or len(names) > 4 or any(len(name) > 128 for name in names):
        return []
    phrases = " OR ".join('"' + name.replace("-", " ") + '"' for name in sorted(names))
    query = f'path : "requirements" AND body : ({phrases})'
    pins = []
    with revision_snapshot(rev, scope, limit, include_failures=False) as (
        db,
        params,
        _,
    ):
        rows = ranked_candidates(db, params, query, limit, kind="text")
    for raw, oid, kind, _, start, _, body in rows:
        path = os.fsdecode(raw)
        filename = os.path.basename(path).lower()
        if requested and filename not in requested:
            continue
        if not re.fullmatch(r"requirements(?:[-_.][a-z0-9_.-]+)?\.lock", filename):
            continue
        for line, content in enumerate(body.split("\n"), start):
            match = re.match(
                r"\s*([\w.-]+)(?:\[[^\]]+\])?\s*==\s*[a-zA-Z0-9!+._-]+(?=\s|;|$)",
                content,
            )
            if match and re.sub(r"[-_.]+", "-", match[1].lower()) in names:
                pins.append((Location(path, oid, "", line, line), kind))
    pins.sort(
        key=lambda item: (
            os.path.basename(item[0].path) != "requirements.lock",
            item[0].path,
            item[0].start,
        )
    )
    return pins[:limit]


def search(rev, scope, question, symbols, limit, catalog=None, text=False):
    matches, _ = candidates(
        rev, scope, question, symbols, limit, catalog, text, focus=False
    )
    return matches


def candidates(
    rev, scope, question, symbols, limit, catalog, text, *, focus, text_leads=None
):
    """Keep the primary ranking stable and optionally retain independent text matches."""
    if not isinstance(question, str) or not question.strip() or len(question) > 4096:
        raise ValueError("Expected a nonempty question of at most 4096 characters")
    if (
        not isinstance(symbols, (tuple, list))
        or len(symbols) > 4
        or any(not isinstance(s, str) or not 1 <= len(s) <= 256 for s in symbols)
    ):
        raise ValueError("Expected at most four symbol names")
    terms = words(question) - QUESTION_FILLER
    hits = {}
    for matches in find_symbols_at(rev, symbols, scope, limit).values():
        for row in matches["matches"]:
            loc = Location(
                row["path"],
                row["blob"],
                row["qualified_name"],
                row["start_line"],
                row["end_line"],
            )
            hits[loc.path, loc.start, loc.end] = (loc, "symbol")
    if catalog and catalog.key != identity(rev):
        raise ValueError("Catalog does not match pinned snapshot")
    if (
        not symbols
        and not text
        and not re.match(r"\s*(?:how|why|when|can|does|who)\b", question, re.I)
        and {"requirement", "lock"} <= terms
        and terms & {"version", "pin", "pinned"}
    ):
        pins = _requirement_pins(rev, scope, question, limit)
        if pins:
            return pins, limit
    preferred = limit
    if catalog and not text:
        if focus and not symbols:
            # Keep an acronym intact as well as its camel-case parts.
            acronyms = {w.lower() for w in re.findall(r"\b[a-z]+[A-Z]{2,}\b", question)}
            terms = terms | acronyms
            matches = set()
            ranked = catalog.ranked(
                rev, scope, terms, limit, preserve=acronyms, matched=matches
            )
            locations, preferred = first_page(
                catalog, scope, ranked, terms, acronym_matches=matches
            )
        else:
            locations = catalog.match(rev, scope, terms, limit)
        for loc in locations:
            hits.setdefault((loc.path, loc.start, loc.end), (loc, "definition"))
    fallback = text or not catalog or len(hits) < limit
    if terms and (fallback or text_leads is not None):
        # FTS retains unsplit identifiers even if Python parsing failed.
        literal = {
            s.lower()
            for s in re.findall(r"[a-zA-Z0-9]+", question)
            if not s.islower() and not s.isupper() and not s.istitle()
        }
        query = " OR ".join(f'"{w}"' for w in sorted(terms | literal)[:48])
        with revision_snapshot(rev, scope, limit, include_failures=False) as (
            db,
            params,
            _,
        ):
            rows = ranked_candidates(
                db, params, query, limit if fallback else 8, include_body=False
            )
        for raw, oid, kind, name, start, end, _ in rows:
            loc = Location(os.fsdecode(raw), oid, name, start, end)
            if text_leads is not None and len(text_leads) < 8:
                text_leads.append(loc)
            if fallback:
                hits.setdefault((loc.path, start, end), (loc, kind))
    return list(hits.values()), preferred or limit
