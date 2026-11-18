"""Search only published, policy-compatible snapshot members."""

import ast
from functools import lru_cache
from contextlib import closing, contextmanager
from heapq import nsmallest
from itertools import groupby
from operator import itemgetter
import math
import os
from pathlib import PurePosixPath
import re
import sqlite3

from .obligations import unsupported_action
from .block_candidates import duplicate_requested, selected_block
from .docs_candidates import document_candidate
from .observed_candidates import observation_candidates, literal_result_candidates
from .routes import independent_route, shortlist_route
from .assertions import constructor_diagnostic, refine_unlinked, select_assertion
from .receivers import (
    FAILURE_QUERY,
    branch_result,
    key_assertion,
    named_method_pair,
    receiver_assertion,
)
from .fixture_calls import fixture_pair
from .file_effect import file_effect_candidates
from .contract_candidates import contract_candidates
from .line_limit import line_limit_candidates
from .audit_candidates import checksum_candidates, stop_candidates
from .guards import best_evidence_pair
from .index import TOKENIZER, db_path, identity, missing
from .pairing import (
    tokens,
    Sources,
    best_pair,
    conversion_request,
    action_evidence,
    action_lines,
)
from .relevance_gate import relevant_evidence
from .behavior_relationships import behavior_relationship
from .direct_proofs import direct_behavior_proof
from .exception_witness import exception_witness
from .proof_integrity import fingerprint
from .state_witness import field_witness, file_witness
from .repository import Revision, valid_scope

MEMBERS = "JOIN members m ON m.variant=v.id AND m.snapshot=?"
SCOPE = "substr(v.path,1,length(?))=?"
STOP = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "to",
    "how",
    "which",
    "where",
    "what",
    "of",
    "at",
    "does",
    "is",
    "in",
    "it",
    "can",
    "its",
    "when",
    "on",
    "from",
    "are",
    "during",
}


@contextmanager
def snapshot(config, repo, sha, scope, limit):
    with revision_snapshot(Revision(config, repo, sha), scope, limit) as value:
        yield value


@contextmanager
def revision_snapshot(rev, scope, limit):
    config, repo, sha = rev.config, rev.repo, rev.sha
    valid_scope(scope)
    prefix = os.fsencode(scope + "/") if scope else b""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    path = db_path(config)
    if not path.exists():
        raise missing(repo, sha)
    try:
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            # Bound the read-only mapping to 512 MiB across index sizes.
            db.execute("PRAGMA mmap_size=536870912")
            db.execute("BEGIN")
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='snapshots'"
            ).fetchone()
        except Exception:
            db.close()
            raise
    except sqlite3.OperationalError as exc:
        raise sqlite3.OperationalError(
            f"Cannot open code index at {path}: {exc}. Check database and directory access, "
            "including SQLite WAL and shared-memory files."
        ) from exc
    with closing(db):
        if not exists:
            raise missing(repo, sha)
        row = db.execute(
            "SELECT id FROM snapshots WHERE (repo,root,sha,policy)=(?,?,?,?)",
            identity(rev),
        ).fetchone()
        if not row:
            raise missing(repo, sha)
        params = (row[0], prefix, prefix)
        failures = db.execute(
            f"""SELECT v.path FROM variants v {MEMBERS} JOIN blobs b ON b.key=v.key
                                 WHERE {SCOPE} AND b.state='parse_error' ORDER BY v.path""",
            params,
        )
        yield (
            db,
            params,
            {
                "repo": repo,
                "sha": rev.sha,
                "scope": scope,
                "parser_failures": [os.fsdecode(p) for (p,) in failures],
            },
        )


def find_symbol(config, repo, sha, name, scope="", limit=25):
    if not isinstance(name, str) or not name or len(name) > 4096:
        raise ValueError("Provide a Python definition name")
    with snapshot(config, repo, sha, scope, limit) as (db, params, result):
        rows = db.execute(
            f"""SELECT v.path,v.oid,v.module,s.name,s.start,s.end FROM variants v {MEMBERS}
            JOIN spans s ON s.key=v.key WHERE {SCOPE} AND s.kind='definition'
            AND (s.name=? OR substr(s.name,-length(?)-1)='.'||? OR trim(v.module||'.'||s.name,'.')=?)
            ORDER BY v.path,s.start LIMIT ?""",
            (*params, name, name, name, name, limit + 1),
        ).fetchall()
        hits = []
        for path, oid, module, local, start, end in rows[:limit]:
            qualified = ".".join(filter(None, (module, local)))
            hits.append(
                {
                    "path": os.fsdecode(path),
                    "blob": oid,
                    "qualified_name": qualified,
                    "enclosing_scope": qualified.rpartition(".")[0],
                    "start_line": start,
                    "end_line": end,
                }
            )
        return dict(result, matches=hits, truncated=len(rows) > limit)


def import_targets(db, params, path, body):
    """Only report module paths present inside the selected snapshot and scope."""
    try:
        statement = ast.parse(body.strip()).body[0]
    except (SyntaxError, IndexError):
        return []
    if isinstance(statement, ast.Import):
        names = [alias.name for alias in statement.names]
    elif isinstance(statement, ast.ImportFrom):
        parent = list(path.parent.parts)
        if statement.level > len(parent):
            return []
        base = parent[: len(parent) - statement.level + 1] if statement.level else []
        if statement.module:
            base.append(statement.module)
        module = ".".join(base)
        names = [module] + [
            ".".join(filter(None, (module, alias.name))) for alias in statement.names
        ]
    else:
        return []
    targets = set()
    for name in filter(None, names):
        rows = db.execute(
            f"""SELECT v.path FROM variants v {MEMBERS} WHERE {SCOPE} AND v.module=?""",
            (*params, name),
        )
        targets.update(os.fsdecode(path) for (path,) in rows)
    return sorted(targets)


def selective_match(db, terms, original):
    return lexical_plan(db, terms, original)[0]


def lexical_plan(db, terms, original):
    """Choose lexical terms and retain the corpus statistics for the definition pass."""
    if not 3 <= len(terms) <= 64:
        return original, 0, set()
    db.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS temp.term_frequency USING fts5vocab(main, ranked, row)"
    )
    count = db.execute("SELECT count(*) FROM ranked_docsize").fetchone()[0]
    # Obtain the same Porter token identities FTS5 uses for MATCH. Looking up
    # the unstemmed spelling misses common postings such as "recorded" → "record".
    db.execute(
        f"CREATE VIRTUAL TABLE IF NOT EXISTS temp.query_words USING fts5(word, tokenize='{TOKENIZER}')"
    )
    db.execute("DELETE FROM temp.query_words")
    db.executemany(
        "INSERT INTO temp.query_words(rowid,word) VALUES(?,?)", enumerate(terms, 1)
    )
    db.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS temp.query_tokens USING fts5vocab(query_words, instance)"
    )
    # Stems pool distinct spellings. Require twice the posting share before
    # discarding that broader signal from the shortlist.
    common = {
        terms[rowid - 1]
        for (rowid,) in db.execute(
            """SELECT q.doc FROM temp.query_tokens q LEFT JOIN temp.term_frequency f ON f.term=q.term
               JOIN temp.query_words w ON w.rowid=q.doc
               GROUP BY q.doc HAVING min(coalesce(f.doc,0) *
                   CASE WHEN q.term=w.word THEN 16 ELSE 8 END) > ?""",
            (count,),
        )
    }
    selective = [term for term in terms if term not in common]
    if not common or not selective:
        return original, count, set()
    return " OR ".join(f'"{term}"' for term in selective), count, common


def is_test_path(path):
    path = os.fsdecode(path)
    return "/tests/" in "/" + path or path.rsplit("/", 1)[-1].startswith("test_")


def ranked_candidates(
    db,
    params,
    match,
    limit,
    kind=None,
    *,
    with_rank=False,
    role=None,
    unique_symbols=False,
):
    # The FTS rank cursor yields score order. Finish the last tie group to keep
    # the legacy path/line/span ordering even when that group crosses the limit.
    sql = f"""SELECT v.path,v.oid,s.kind,s.name,s.start,s.end,s.body,s.id,ranked.rank
        FROM ranked JOIN variants v ON v.id=ranked.variant {MEMBERS}
        JOIN spans s ON s.id=ranked.span WHERE {SCOPE} AND ranked MATCH ?
        AND ranked.rank MATCH 'bm25(2,6,2,1)'"""
    args = (*params, match)
    if role is not None:
        if role not in {"implementation", "test"}:
            raise ValueError("Unknown source role")
        # Filter before the bounded rank cursor. Production source requests
        # must not spend their entire budget on test/doc/data fragments that
        # the source verifier would subsequently discard.
        path = "CAST(v.path AS TEXT)"
        db.create_function("nexa_is_test", 1, is_test_path, deterministic=True)
        sql += f" AND {path} GLOB '*.py' AND s.name != '' AND nexa_is_test(v.path)=?"
        args += (int(role == "test"),)
    prefix = params[1]
    if (
        prefix
        and re.fullmatch(rb"[A-Za-z0-9_./-]+", prefix)
        and re.search(rb"[A-Za-z0-9]", prefix)
    ):
        # Sparse postings make a row-ID interval scan unrelated variants.
        # Dense scopes are cheaper as ranges than as large FTS IN lists.
        phrase = f'path : "{prefix.decode("ascii")}"'
        first, last, sample_count = db.execute(
            """SELECT
               (SELECT rowid FROM ranked WHERE ranked MATCH ? ORDER BY rowid LIMIT 1),
               (SELECT rowid FROM ranked WHERE ranked MATCH ? ORDER BY rowid DESC LIMIT 1),
               (SELECT count(*) FROM (SELECT rowid FROM ranked WHERE ranked MATCH ? LIMIT 129))""",
            (phrase, phrase, phrase),
        ).fetchone()
        if first is None:
            return []
        if sample_count <= 128 and last - first + 1 >= 8 * sample_count:
            sql += (
                " AND ranked.rowid IN (SELECT rowid FROM ranked WHERE ranked MATCH ?)"
            )
            args += (phrase,)
        else:
            sql += " AND ranked.rowid BETWEEN ? AND ?"
            args += (first, last)
    if kind:
        sql += " AND s.kind=?"
        args += (kind,)
    rows = []
    seen = set()
    with closing(db.execute(sql + " ORDER BY ranked.rank", args)) as cursor:
        for _, ties in groupby(cursor, itemgetter(-1)):
            batch = (
                sorted(ties, key=itemgetter(0, 4, 7))
                if unique_symbols
                else nsmallest(limit - len(rows), ties, key=itemgetter(0, 4, 7))
            )
            for row in batch:
                key = (row[0], row[3])
                if unique_symbols and key in seen:
                    continue
                seen.add(key)
                fields = row[:7]
                if with_rank:
                    fields += (row[-1],)
                rows.append(fields)
                if len(rows) == limit:
                    break
            if len(rows) == limit:
                break
    return rows


def strong_definitions(db, params, phrases, common, max_score):
    other = "body : (" + " OR ".join(p for p in phrases if p != common) + ")"
    rows = ranked_candidates(db, params, other, 32, "definition", with_rank=True)
    if len(rows) < 32 or -rows[-1][-1] <= max_score + 1e-9:
        return None

    # FTS5 sums phrase scores. The retained scores are identical only if no
    # definition gets a contribution from both parts of the query.
    overlap = db.execute(
        """SELECT 1 FROM ranked JOIN spans s ON s.id=ranked.span
        WHERE ranked MATCH ? AND s.kind='definition' LIMIT 1""",
        (other + " AND body : " + common,),
    ).fetchone()
    if overlap:
        return None
    return [row[:-1] for row in rows]


def ranked_definitions(db, params, terms, count, common_terms):
    phrases = [f'"{keyword} {term}"' for term in terms for keyword in ("def", "class")]
    full = "body : (" + " OR ".join(phrases) + ")"
    if common_terms:
        minimum = max(256, count // 16)
        # Use the lexical prefilter only to identify possible expensive phrases.
        # Dropping a definition phrase requires a separate score bound and a check for overlap.
        candidates = (
            f'"{kw} {term}"'
            for term in terms
            if term in common_terms
            for kw in ("def", "class")
        )
        for phrase in candidates:
            # This small physical sample selects a query plan only. A missed
            # cluster uses the exhaustive ranking. Never use it to bound IDF.
            sampled = db.execute(
                """SELECT rowid FROM ranked WHERE ranked MATCH ? AND rowid BETWEEN ? AND ?
                   LIMIT 1 OFFSET 3""",
                ("body : " + phrase, count // 2, count // 2 + 255),
            ).fetchone()
            if not sampled:
                continue
            common = db.execute(
                "SELECT rowid FROM ranked WHERE ranked MATCH ? LIMIT 1 OFFSET ?",
                ("body : " + phrase, minimum - 1),
            ).fetchone()
            if common:
                # Standard FTS5 BM25: the contribution of one phrase is bounded
                # by (k1+1)*IDF. A lower bound on document frequency bounds IDF above.
                idf = max(1e-6, math.log((count - minimum + 0.5) / (minimum + 0.5)))
                strong = strong_definitions(db, params, phrases, phrase, 2.2 * idf)
                if strong is not None:
                    return strong
                break
    return ranked_candidates(db, params, full, 32, "definition")


def lexical_pool(db, params, match, terms, limit):
    budget = max(48, limit * 4) + 1
    shortlist, count, common_terms = (
        lexical_plan(db, terms, match) if not params[1] else (match, 0, set())
    )
    rows = ranked_candidates(db, params, shortlist, budget)
    if shortlist != match and len(rows) < budget:
        rows = ranked_candidates(db, params, match, budget)
    return rows, count, common_terms


def rank_passages(db, params, match, terms, limit, primary=None):
    rows, count, common_terms = (
        primary
        if primary is not None
        else lexical_pool(db, params, match, terms, limit)
    )
    # Exact method names are useful even when the surrounding code uses different vocabulary.
    named = ranked_definitions(db, params, terms, count, common_terms)
    exact = [row for row in named if row[3].rsplit(".", 1)[-1].lower() in terms]
    methods = {row[3].rsplit(".", 1)[-1].lower() for row in exact if "." in row[3]}
    related = []
    if methods:
        calls = " OR ".join(f'"{word}"' for word in sorted(methods))
        test_match = f"(path : tests OR path : test OR name : test) AND body : ({calls}) AND ({match})"
        related = ranked_candidates(db, params, test_match, 32, "text")

    def mentions_method(row):
        return any(
            re.search(r"\." + re.escape(method) + r"\s*\(", row[6], re.I)
            for method in methods
        )

    linked = {row for row in related if mentions_method(row)}
    exact = set(exact)
    rows = list(dict.fromkeys([*rows, *sorted(exact), *related]))

    # Prioritize executable passages covering several question terms.
    # Keep original BM25 order as the tie breaker.
    prefixes = [term[: max(4, len(term) - 2)] for term in terms]
    lengths = {len(prefix) for prefix in prefixes}

    def relevance(row):
        path, _, kind, name, start, end, body = row
        path = os.fsdecode(path)
        words = set(re.findall(r"[^\W_]+", (body + " " + name).lower()))
        available = {word[:size] for word in words for size in lengths}
        overlap = sum(prefix in available for prefix in prefixes)
        return (
            overlap
            + (5 if end - start < 8 else 1) * (row in exact)
            + 4 * (row in linked)
            + (kind == "text")
            - 2 * (kind == "text" and '"""' in body)
            + (
                PurePosixPath(path).suffix
                in {".py", ".pyi", ".rs", ".js", ".ts", ".go", ".java", ".cpp"}
            )
        )

    rows.sort(key=lambda row: -relevance(row))
    return rows, linked


def retrieve_context(config, repo, sha, query, scope="", limit=10):
    return rank_revision(Revision(config, repo, sha), query, scope, limit)


def supports_scoped_question(rows, terms, query, hints):
    ignored = {
        "use",
        "should",
        "need",
        "one",
        "has",
        "for",
        "get",
        "find",
        "implementation",
        "test",
        "checks",
        "check",
    }
    subject = [
        w for w in terms if w not in ignored and not w.endswith("ly") and tokens(w)
    ][:4]
    asks_actor = re.match(r"which\s+([a-z]+)\s+", query.lower())
    for row in rows[:2]:
        source = row[6] + " " + row[3] + " " + os.fsdecode(row[0])
        content = tokens(source)
        if hints and not hints.issubset(set(re.findall(r"[^\W_]+", source.lower()))):
            continue
        if (
            asks_actor
            and asks_actor[1] in subject
            and not tokens(asks_actor[1]) & content
        ):
            continue
        if row[2] == "definition" and row[3].rsplit(".", 1)[-1].lower() in terms:
            return True
        if sum(bool(tokens(w) & content) for w in subject) >= min(2, len(subject)):
            return True
    return False


def rank_revision(
    revision, query, scope, limit, *, evidence_only=False, document=False
):
    if not isinstance(query, str) or len(query) > 4096:
        raise ValueError("Provide a question of at most 4096 characters")
    words = list(dict.fromkeys(re.findall(r"[^\W_]+", query.lower())))
    terms = [w for w in words if w not in STOP] or words
    if not terms:
        raise ValueError("Question contains no searchable terms")
    match = " OR ".join(f'"{term}"' for term in terms)
    with revision_snapshot(revision, scope, limit) as (db, params, result):
        # An exact class location is a symbol query, so avoid prose ranking.
        named_class = re.search(
            r"\bclass\s+([A-Za-z_]\w*)\b|\b([A-Z]\w*)\s+class\b", query
        )
        if (
            evidence_only
            and named_class
            and re.search(r"\b(?:defined|definition|located)\b", query, re.I)
        ):
            name = next(value for value in named_class.groups() if value)
            definitions = db.execute(
                f"""SELECT v.path,v.oid,s.name,s.start,s.end,s.body FROM variants v {MEMBERS}
                    JOIN spans s ON s.key=v.key WHERE {SCOPE} AND s.kind='definition'
                    AND s.name=? ORDER BY v.path,s.start LIMIT 3""",
                (*params, name),
            ).fetchall()
            definitions = [
                row
                for row in definitions
                if re.match(r"\s*class\s+" + re.escape(name) + r"\b", row[5])
            ]
            hits = [
                dict(
                    path=os.fsdecode(path),
                    blob=oid,
                    symbol=symbol,
                    start_line=start,
                    end_line=end,
                    evidence="exact class definition",
                    preview=body[:600],
                )
                for path, oid, symbol, start, end, body in definitions
            ]
            return dict(
                result,
                matches=hits if len(hits) == 1 else [],
                truncated=False,
                reason="Exact class definition."
                if len(hits) == 1
                else "Class definition is absent or ambiguous in scope.",
            )
        pair = None
        assertion = None
        route_reason = None
        units = conversion_request(query)
        explicit = re.search(
            r"\b(?:silently|automatically)\s+([a-z]+)\b", query.lower()
        )
        early = None
        sources = Sources(db, params)
        if evidence_only:
            proven = behavior_relationship(
                sources,
                query,
                lambda focus, count: ranked_candidates(db, params, focus, count),
            )
            if proven is None:
                proven = direct_behavior_proof(
                    sources,
                    query,
                    lambda focus, count: ranked_candidates(db, params, focus, count),
                )
            if proven is None:
                proven = exception_witness(
                    sources,
                    query,
                    lambda focus, count: ranked_candidates(db, params, focus, count),
                )
            if proven is None:
                proven = field_witness(
                    sources,
                    query,
                    lambda focus, count: ranked_candidates(db, params, focus, count),
                )
            if proven is None:
                proven = file_witness(
                    sources,
                    query,
                    lambda focus, count: ranked_candidates(db, params, focus, count),
                )
            if proven:
                return dict(result, **fingerprint(sources, proven))
        destination = re.search(
            r"\bregister\w* .*?\bin ([A-Z][A-Za-z0-9]{2,40})\?\s*$", query
        )
        if evidence_only and scope and destination:
            anchor = db.execute(
                f"""SELECT 1 FROM ranked JOIN variants v ON v.id=ranked.variant {MEMBERS}
                    WHERE {SCOPE} AND ranked MATCH ? LIMIT 1""",
                (*params, f'"{destination[1].lower()}"'),
            ).fetchone()
            if anchor is None:
                return dict(
                    result,
                    matches=[],
                    truncated=False,
                    status="insufficient_evidence",
                    reason="No indexed passage anchors the named registration destination in scope.",
                )
        contract = (
            contract_candidates(sources, query)
            if evidence_only and not (scope or units or explicit or document)
            else None
        )
        if contract:
            rows, reason, contradiction = contract
            hits = [
                dict(
                    path=os.fsdecode(path),
                    blob=oid,
                    symbol=name,
                    start_line=start,
                    end_line=end,
                    evidence="traced contract",
                    preview=body[:600],
                )
                for path, oid, _, name, start, end, body in rows
            ]
            return dict(
                result,
                matches=hits,
                truncated=False,
                status="candidates",
                candidate_reason=reason,
                contradiction=contradiction,
            )
        if evidence_only and scope and (units or explicit):
            # For a small scope, inspect the eligible Python inventory before
            # searching. This uses the same AST predicate as action_evidence.
            paths = db.execute(
                f"""SELECT v.path FROM variants v {MEMBERS}
                    WHERE {SCOPE} AND substr(v.path,-3)=? LIMIT 25""",
                (*params, b".py"),
            ).fetchall()
            if len(paths) < 25 and not any(
                action_lines(
                    sources,
                    PurePosixPath(os.fsdecode(path)),
                    units,
                    explicit[1] if explicit else None,
                )
                for (path,) in paths
            ):
                return dict(
                    result,
                    matches=[],
                    truncated=False,
                    status="insufficient_evidence",
                    reason="No candidate passage shows an explicit call supporting the requested action.",
                )
        route_ok = evidence_only and limit >= 2 and not (scope or units or explicit)

        @lru_cache(maxsize=12)
        def lookup(q, n):
            return ranked_candidates(db, params, q, n, "text")

        primary = None
        if route_ok:
            question = tokens(query) | tokens(query.lower())
            early = file_effect_candidates(sources, query, lookup)
            if early:
                route_reason = "The test checks the filename used by the imported function’s write at the supplied directory."
            if not early:
                early = line_limit_candidates(sources, query, lookup)
                if early:
                    route_reason = "The test supplies a line at the limit checked by the imported parser."
            if not early:
                early = stop_candidates(sources, query, lookup)
                if early:
                    route_reason = "The test checks broker ownership after the stop error, and the candidate branch skips allocation release."
            if not early:
                early = checksum_candidates(sources, query, lookup)
                if early:
                    route_reason = "The test makes checksum verification return a nonzero code, which the upload branch treats as an error."
            if not early and duplicate_requested(question):
                candidates = lookup(
                    f'path : tests AND body : "duplicate" AND ({match})', 6
                )
                early = selected_block(sources, candidates, question)
                if early:
                    route_reason = "The exception block and a candidate raise match the duplicate-input question. Runtime behavior is unverified."
            if not early and FAILURE_QUERY.search(query):
                candidates = lookup(
                    f'path : tests AND body : "pytest raises" AND ({match})', 6
                )
                early = selected_block(sources, candidates, question, requested=query)
                if early:
                    route_reason = "A candidate test expects an exception raised by the referenced function. Runtime behavior is unverified."
            if not early:
                early, route_reason = independent_route(sources, query, match, lookup)
            if not early and re.search(
                r"\b(?:replac\w*|return\w*|redact\w*|marker|message|string)\b",
                query,
                re.I,
            ):
                tests = lookup(f"path : tests AND body : assert AND ({match})", 6)
                early = literal_result_candidates(sources, tests, question)
                if early:
                    route_reason = "The test expects a string containing a return value from the imported function or its regex callback. Runtime behavior is unverified."
            if not early:
                primary = lexical_pool(db, params, match, terms, limit)
                early, route_reason = shortlist_route(
                    sources, primary[0], query, match, lookup
                )
                if not early:
                    early, assertion = observation_candidates(
                        sources, primary[0], tokens(query), lambda q: lookup(q, 9)
                    )
                    if early:
                        route_reason = "The test assertion and a source expression are candidates based on an observed call or returned value. Runtime causality is unverified."
        if early:
            rows, linked = early, set()
        else:
            rows, linked = rank_passages(db, params, match, terms, limit, primary)
        if units or explicit:
            rows = list(
                dict.fromkeys(
                    hit
                    for row in rows
                    if (
                        hit := action_evidence(
                            sources, row, units, explicit[1] if explicit else None
                        )
                    )
                )
            )
            if not rows:
                return dict(
                    result,
                    matches=[],
                    truncated=False,
                    status="insufficient_evidence",
                    reason="No candidate passage shows an explicit call supporting the requested action.",
                )
        elif limit >= 2 and not early:
            hints = {word.lower() for word in re.findall(r"\b[A-Z]{2,}\b", query)}
            seeds = rows[:12]
            if hints:
                exact_hint = " OR ".join(f'"{term}"' for term in sorted(hints))
                seed_match = (
                    f"(path : test OR path : tests) AND ({exact_hint}) AND ({match})"
                )
                extra = ranked_candidates(db, params, seed_match, 6, "text")
                seeds = list(dict.fromkeys([*seeds[:6], *extra, *seeds[6:]]))
            routed = None
            if route_ok:
                routed, route_reason = shortlist_route(
                    sources, rows, query, match, lookup
                )
            if route_ok and not routed:
                routed, assertion = observation_candidates(
                    sources, rows, tokens(query), lambda q: lookup(q, 9)
                )
                if routed:
                    route_reason = "The test assertion and a source expression are candidates based on an observed call or returned value. Runtime causality is unverified."
            if routed:
                rows = [*routed, *rows]
            elif evidence_only:
                pair = best_evidence_pair(sources, seeds, terms, hints)
                if not pair or (
                    "forwarded_guard" not in pair[2]
                    and not pair[2].get("diagnostic_match")
                ):
                    block = None
                    if route_ok and (
                        FAILURE_QUERY.search(query) or duplicate_requested(question)
                    ):
                        block = selected_block(sources, rows, question)
                    if block:
                        rows = list(block)
                        pair = None
                        routed = block
                        route_reason = "The selected exception block and a raise in the called source are candidates. Runtime behavior is unverified."
                    else:
                        matched = select_assertion(
                            sources, pair, rows, tokens(query), hints
                        )
                        topic = tokens(" ".join(terms))
                        if not matched and pair and FAILURE_QUERY.search(query):
                            matched = constructor_diagnostic(
                                sources,
                                pair,
                                topic,
                                lambda q: ranked_candidates(db, params, q, 9, "text"),
                            )
                        if not matched and FAILURE_QUERY.search(query):
                            matched = receiver_assertion(sources, rows, topic, pair)
                        if not matched:
                            matched = key_assertion(sources, rows, topic)
                        if not matched:
                            matched = fixture_pair(sources, rows, query, pair)
                        if matched:
                            test, guard, assertion = matched
                            rows = [test, guard]
                            pair = None
                        elif (
                            not pair
                            or pair[2]["expression"].split(".")[-1] not in terms
                        ):
                            pair = (
                                named_method_pair(sources, rows, topic, hints) or pair
                            )
            else:
                pair = best_pair(db, params, seeds, terms, hints)
            if pair:
                if evidence_only:
                    pair = branch_result(sources, pair, tokens(query))
                test, impl, edge = pair
                # Prefer a ranked passage that includes the resolved evidence line.
                impl = next(
                    (
                        row
                        for row in rows[:2]
                        if row[0] == impl[0]
                        and row[2] == "text"
                        and "forwarded_guard" not in edge
                        and edge["definition_line"]
                        <= row[4]
                        <= impl[4]
                        <= row[5]
                        <= edge["definition_end"]
                    ),
                    impl,
                )
                pair = (test, impl, edge)
                rows = list(dict.fromkeys([test, impl, *rows]))
        if (
            evidence_only
            and not (pair or assertion or units or explicit or scope)
            and limit >= 2
            and not early
            and not routed
        ):
            rows = refine_unlinked(sources, rows, tokens(query))
        if evidence_only and scope and not (pair or assertion or units or explicit):
            if not supports_scoped_question(rows, terms, query, hints):
                rows = []
                result["reason"] = (
                    "No shortlisted passage sufficiently supports the requested subject in this scope."
                )
        if evidence_only and rows:
            unsupported = unsupported_action(sources, rows, query)
            if unsupported:
                rows, pair, assertion, route_reason = [], None, None, None
                result["reason"] = unsupported
        # Some candidate routes return tuples. The gate reorders a mutable list.
        if evidence_only and rows and not isinstance(rows, list):
            rows = list(rows)
        if (
            evidence_only
            and rows
            and not relevant_evidence(rows, query, pair=pair, assertion=assertion)
        ):
            rows, pair, assertion, route_reason = [], None, None, None
            result["reason"] = (
                "No cited implementation and test satisfy the requested operation and subject. "
                "The query was left unanswered."
            )
        if assertion:
            key = (
                "fixture_call"
                if assertion.get("kind") == "fixture_call"
                else "assertion_match"
            )
            result[key] = assertion
        if route_reason:
            result["candidate_reason"] = route_reason
        if document and rows:
            doc = document_candidate(
                query,
                rows,
                match,
                lambda q: ranked_candidates(db, params, q, 16, "text"),
            )
            if doc:
                result["doc_hit"] = doc
        hits = []
        for row in rows[: 2 if evidence_only else limit]:
            path, oid, kind, name, start, end, body = row
            rel = PurePosixPath(os.fsdecode(path))
            evidence = {
                "definition": "parsed definition",
                "import": "parsed import statement",
                "text": "text or path match",
            }[kind]
            if row in linked:
                evidence += "; textual call matching a method name"
            if "tests" in rel.parts or rel.name.startswith("test_"):
                evidence += "; candidate test by filename"
            hits.append(
                {
                    "path": str(rel),
                    "blob": oid,
                    "start_line": start,
                    "end_line": end,
                    "symbol": name,
                    "evidence": evidence,
                    "preview": body[:600],
                }
            )
            if pair and row in pair[:2]:
                hits[-1]["static_test_call"] = pair[2]
            if kind == "import" and not evidence_only:
                hits[-1]["candidate_module_paths"] = import_targets(
                    db, params, rel, body
                )
        return dict(
            result,
            matches=hits,
            truncated=len(rows) > limit,
            status="candidates" if hits else "no_matches",
        )
