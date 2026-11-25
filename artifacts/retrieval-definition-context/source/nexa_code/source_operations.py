"""Shared operation signals for indexing and committed-source verification."""

import ast
import re


# Synonyms guide discovery without establishing equivalent runtime semantics.
OPERATIONS = {
    "load": {
        "read",
        "reads",
        "reading",
        "load",
        "loads",
        "loaded",
        "loading",
        "restore",
        "restores",
        "restored",
        "restoring",
        "restoration",
        "resume",
        "resumes",
        "resumed",
        "resuming",
        "recover",
        "recovers",
        "recovered",
        "recovering",
        "recovery",
    },
    "save": {
        "save",
        "saves",
        "saved",
        "saving",
        "persist",
        "persists",
        "persisted",
        "persisting",
        "persistence",
        "write",
        "writes",
        "writing",
        "written",
        "serialize",
        "serializes",
        "serialized",
        "serialization",
        "serializing",
    },
    "release": {
        "release",
        "releases",
        "released",
        "releasing",
        "deallocate",
        "deallocation",
    },
    "allocate": {
        "allocate",
        "allocates",
        "allocated",
        "allocating",
        "allocation",
        "reserve",
        "reservation",
    },
    "validate": {
        "validate",
        "validates",
        "validated",
        "validating",
        "validation",
        "check",
        "checks",
        "checked",
        "verify",
        "verifies",
        "verification",
        "reject",
        "rejects",
        "rejected",
        "refuse",
        "refuses",
    },
    "publish": {"publish", "publishes", "published", "publishing", "publication"},
    "append": {"append", "appends", "appended", "appending"},
    "compute": {
        "compute",
        "computes",
        "computed",
        "computing",
        "calculate",
        "calculates",
        "calculation",
        "evaluate",
        "evaluates",
        "evaluation",
    },
    "delete": {
        "delete",
        "deletes",
        "deleted",
        "deleting",
        "remove",
        "removes",
        "removed",
        "removing",
        "unlink",
    },
    "clip": {"clip", "clips", "clipped", "clipping"},
    "oversample": {"oversample", "oversamples", "oversampled", "oversampling"},
    "expire": {"expire", "expires", "expired", "expiring", "expiration"},
    "mutate": {
        "set",
        "sets",
        "setting",
        "assign",
        "assigns",
        "assigned",
        "assigning",
        "mark",
        "marks",
        "marked",
        "marking",
        "clear",
        "clears",
        "cleared",
        "clearing",
    },
}
ALIASES = {word: operation for operation, words in OPERATIONS.items() for word in words}


_OPERATION_BOUNDARY = re.compile(r"([a-z])([A-Z])")
_OPERATION_TOKENS = re.compile(r"[a-z]+")


def operation_words(text):
    # Keep unstemmed variants and the operation-specific digit boundary.
    normalized = text if text.islower() else _OPERATION_BOUNDARY.sub(r"\1 \2", text).lower()
    return {ALIASES[w] for w in _OPERATION_TOKENS.findall(normalized) if w in ALIASES}


def contains_guarded_raise(node):
    pending = [node]
    while pending:
        child = pending.pop()
        if isinstance(child, ast.If):
            # This subtree includes every nested guard. A negative result
            # rules out all of them without another walk for each guard.
            if any(isinstance(item, ast.Raise) for item in ast.walk(child)):
                return True
        else:
            pending.extend(ast.iter_child_nodes(child))
    return False
