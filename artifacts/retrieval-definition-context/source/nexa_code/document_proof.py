"""Resolve an independently requested documentation literal in committed source."""

import os
import re
from pathlib import PurePosixPath

from .evidence import excerpt
from .navigation import Query
from .retrieval import MEMBERS, SCOPE, revision_snapshot


_DOCUMENT_CLAUSE = re.compile(
    r'\s*(?:also\s+)?(?:show|cite|find|include)\s+(?:the\s+)?'
    r'(?:documentation|doc|guide)\s+containing\s+"([^"\r\n]{3,240})"[.?!]?\s*',
    re.I,
)


def split_document_request(question):
    """Read two explicit independent clauses without inferring pronoun bindings."""
    parts = question.split(";")
    if len(parts) != 2:
        return None
    matches = [(index, _DOCUMENT_CLAUSE.fullmatch(part)) for index, part in enumerate(parts)]
    selected = [(index, match[1]) for index, match in matches if match]
    if len(selected) != 1:
        return None
    index, literal = selected[0]
    if not parts[1 - index].strip() or not any(char.isalnum() for char in literal):
        return None
    return parts[1 - index].strip(), literal


def documentation_excerpt(revision, scope, literal, max_bytes):
    """Return one exact line from a unique Git-verified Markdown occurrence."""
    focus = 'body : "' + literal.replace('"', '""') + '"'
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = db.execute(
            f"""SELECT DISTINCT v.path, v.oid
                FROM ranked JOIN variants v ON v.id=ranked.variant {MEMBERS}
                JOIN spans s ON s.id=ranked.span
                WHERE {SCOPE} AND CAST(v.path AS TEXT) GLOB '*.md'
                AND s.kind='text' AND ranked MATCH ? LIMIT 17""",
            (*params, focus),
        ).fetchall()
    if len(rows) > 16:
        return None
    request = Query(revision.config, revision.repo, revision.sha, scope, max_bytes, revision=revision)
    needle = literal.encode("utf-8")
    match = None
    for raw_path, oid in rows:
        path = os.fsdecode(raw_path)
        if set(part.lower() for part in PurePosixPath(path).parts[:-1]) & {
            "history", "archive", "audits", "reports",
        }:
            continue
        source = request.load(path)
        if source is None or source.entry.oid != oid:
            return None
        for lineno, line in enumerate(source.lines, 1):
            if needle in line:
                if match is not None:
                    return None
                data = line + (b"\n" if lineno < len(source.lines) else b"")
                hit = {"path": path, "blob": source.entry.oid}
                match = excerpt(hit, "documentation", lineno, lineno, [data])
    return match
