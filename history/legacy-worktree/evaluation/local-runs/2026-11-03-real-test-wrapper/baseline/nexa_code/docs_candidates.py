"""Select a documentation passage using the question and its implementation candidate."""

import os
from pathlib import PurePosixPath
import re

from .pairing import tokens


def wants_document(question):
    return (
        re.search(
            r"\b(?:documentation|documented|documents|manual|guide|docs)\b",
            question,
            re.I,
        )
        is not None
    )


def document_candidate(question, rows, match, lookup):
    if len(rows) < 2:
        return None
    owner = next(iter(re.findall(r"(?<!\w)[A-Z][a-z]+[A-Z][a-zA-Z]*", question)), None)
    topic = tokens(question) - {
        "the",
        "and",
        "for",
        "that",
        "this",
        "find",
        "document",
        "documentation",
        "guide",
        "test",
        "guard",
    }
    impl = tokens(rows[1][6])
    test = tokens(rows[0][3])
    subject = ({owner.lower()} if owner else (topic & impl & test)) or (topic & impl)
    subject -= (
        {"invalid", "unknown", "error", "raise", "return", "input", "output"} if len(subject) > 1 else set()
    )
    if not subject:
        return None
    terms = " OR ".join(f'"{t}"' for t in sorted(subject)[:6] if t.isalnum())
    if not terms:
        return None
    docs = lookup(f"path : md AND body : ({terms}) AND ({match})")

    def phrases(text):
        words = [next(iter(tokens(word)), "") for word in re.findall(r"[^\W_]+", text)]
        return {(a, b) for a, b in zip(words, words[1:]) if a and b and a in topic and b in topic}

    requested = phrases(question)
    choices = []
    for rank, row in enumerate(docs):
        path = PurePosixPath(os.fsdecode(row[0]))
        if path.suffix.lower() != ".md" or set(x.lower() for x in path.parts) & {
            "history",
            "archive",
            "audits",
            "reports",
        }:
            continue
        for i, line in enumerate(row[6].splitlines(), row[4]):
            words = tokens(line)
            if not words & subject:
                continue
            surroundings = tokens(row[6])
            score = (
                3 * len(words & impl & topic)
                + 2 * len(words & impl)
                + len(words & topic)
                + 0.25 * len(surroundings & topic)
                + 3 * len(phrases(line) & requested)
                - rank * 0.04
            )
            if len(words & (impl | topic)) < 2:
                continue
            choices.append((score, rank, i, row, line))
    if not choices:
        return None
    _, _, n, row, line = max(choices, key=lambda x: (x[0], -x[1], -x[2]))
    return dict(path=os.fsdecode(row[0]), blob=row[1], start_line=n)
