"""Conservative relevance checks for evidence answers.

Git verification establishes snapshot identity. This module checks whether a
small set of cited spans actually matches the operation and evidence roles
requested by the question before the answer is published.
"""

import re
from pathlib import PurePosixPath

from .pairing import tokens


_PROSE = {
    "a", "an", "and", "are", "before", "can", "code", "does", "during", "find",
    "for", "from", "how", "in", "is", "it", "its", "of", "on", "or", "the", "to",
    "what", "when", "where", "which", "with", "show", "tell", "that", "this", "then",
    "test", "tests", "regression", "implementation", "implemented", "codebase", "source",
}

_OPERATIONS = {
    "acquire", "allocate", "apply", "dispatch", "launch", "load", "publish", "release",
    "replace", "restore", "save", "split", "store", "validate", "write",
}


def _row_text(row):
    return " ".join(
        (
            str(PurePosixPath(row[0].decode() if isinstance(row[0], bytes) else row[0])),
            row[3] or "",
            row[6] or "",
        )
    )


def _asks_for_test(question):
    return bool(
        re.search(
            r"\b(?:which|what)\s+(?:test|regression)|\bregression\s+test\b|and\s+the\s+test\b",
            question,
            re.I,
        )
    )


def relevant_evidence(rows, question, *, pair=None, assertion=None):
    """Return whether the cited rows satisfy a conservative evidence contract."""
    if not rows:
        return False
    topic = tokens(question) - _PROSE
    if not topic:
        return False
    source_rows = [row for row in rows if row[2] in {"text", "definition"}]
    if not source_rows:
        return False
    test = next(
        (row for row in source_rows if "tests" in PurePosixPath(row[0].decode() if isinstance(row[0], bytes) else row[0]).parts),
        None,
    )
    implementation_candidates = [
        row for row in source_rows
        if "tests" not in PurePosixPath(row[0].decode() if isinstance(row[0], bytes) else row[0]).parts
        and row[2] != "import"
    ]
    if pair:
        implementation = pair[1]
    elif implementation_candidates:
        implementation = max(
            implementation_candidates,
            key=lambda row: (
                len(tokens(_row_text(row)) & topic),
                row[2] == "definition",
                -row[4],
            ),
        )
    else:
        implementation = None
    if implementation is None:
        return False
    implementation_terms = tokens(_row_text(implementation))
    if re.search(r"\bclass\b.*\bdefined\b", question, re.I):
        named = re.findall(r"\b[A-Z][A-Za-z0-9_]+\b", question)
        symbol = implementation[3] or ""
        if named and not any(name == symbol.rsplit(".", 1)[-1] for name in named):
            return False
    operation_terms = {
        operation for operation in _OPERATIONS if operation in topic
    }
    operation_terms.update(
        operation
        for operation in ("release", "publish", "validate", "restore")
        if any(term.startswith(operation) for term in topic)
    )
    if operation_terms and not operation_terms & implementation_terms:
        return False
    subject_terms = topic - operation_terms
    minimum_subject_overlap = 1 if operation_terms else 2
    if "checkpoint" in topic and "checkpoint" in implementation_terms:
        minimum_subject_overlap = 1
    if len(implementation_terms & subject_terms) < minimum_subject_overlap:
        return False
    if {"serialization", "serialize", "bytes", "prior", "old"} & topic:
        test_terms = tokens(_row_text(test)) if test else set()
        if "serialization" in topic and not ({"save", "serialize"} & implementation_terms):
            return False
        if len((implementation_terms | test_terms) & {"serialization", "serialize", "bytes", "prior", "old", "checkpoint"}) < 2:
            return False
    if _asks_for_test(question):
        if test is None:
            return False
        if pair is None and assertion is None:
            return False
        test_terms = tokens(_row_text(test))
        if len(test_terms & topic) < 2:
            return False
        rows[:] = [test, implementation]
    else:
        rows[:] = [implementation]
    return True
