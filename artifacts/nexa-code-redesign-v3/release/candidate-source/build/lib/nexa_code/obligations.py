"""Conservative checks for explicit actions contradicted by selected candidates."""

import ast
import os
from pathlib import PurePosixPath
import re

from .pairing import dotted, tokens


def unsupported_action(sources, rows, question):
    evidence = tokens(" ".join(row[6] + " " + row[3] for row in rows[:2]))
    replacement = re.search(
        r"\baccept\w*\s+(?:a|an)\s+([a-z ]+?)\s+instead of\b", question, re.I
    )
    destination = re.search(
        r"\bsend\w*\b.*?\bto\s+(?:a|an)\s+([a-z ]+)[?.]?$", question, re.I
    )
    for requirement in (replacement, destination):
        if requirement:
            needed = tokens(requirement[1]) - {"the", "and"}
            if needed and not needed <= evidence:
                return "The selected passages do not establish the requested replacement or destination."
    requested = re.search(
        r"\b(queue|queues|send|sends|open|opens)\s+(?:a|an)\s+"
        r"([a-z]+(?:\s+[a-z]+){0,2}?)(?=\s+(?:when|for|after|before|to)\b|[?.]|$)",
        question,
        re.I,
    )
    if requested:
        action, subject = requested.groups()
        needed = tokens(subject)
        evidence = tokens(" ".join(row[6] + " " + row[3] for row in rows[:2]))
        if needed and not needed <= evidence:
            return "The selected passages do not establish the requested action and its object."
    follows = re.search(
        r"\b(?:follows?|traverses?)\s+(?:file\s+)?symlinks?\b", question, re.I
    )
    if not follows or re.search(
        r"\b(?:not|never|refuse\w*|reject\w*|prevent\w*)\b", question, re.I
    ):
        return None
    for row in rows[:2]:
        path = PurePosixPath(os.fsdecode(row[0]))
        if path.suffix != ".py" or path.name.startswith("test_"):
            continue
        src = sources.load(path)
        if not src:
            continue
        for node in ast.walk(src[2]):
            if not isinstance(node, ast.If) or not row[4] <= node.lineno <= row[5]:
                continue
            terms = (
                node.test.values
                if isinstance(node.test, ast.BoolOp)
                and isinstance(node.test.op, ast.Or)
                else [node.test]
            )
            if (
                any(
                    isinstance(term, ast.Call)
                    and dotted(term.func).endswith(".is_symlink")
                    for term in terms
                )
                and len(node.body) == 1
                and isinstance(node.body[0], ast.Continue)
            ):
                return "The candidate skips symlinks; it does not establish the requested traversal."
    return None
