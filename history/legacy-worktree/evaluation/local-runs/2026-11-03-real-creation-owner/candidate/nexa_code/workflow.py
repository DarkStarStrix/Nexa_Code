"""Combine an evidence search with at most one bounded static navigation step."""
import ast
import json
import re
from pathlib import PurePosixPath

from .docs_candidates import wants_document
from .evidence import read_revision_evidence
from .navigation import Query, follow_in_query
from .repository import Revision


def words(text):
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2}


def choose_followup(question, result):
    if (result["status"] != "unlinked_candidates" or result.get("assertion_match")
            or result.get("candidate_selection") == "traced"):
        return None
    choices = []
    question_words = words(question)
    for hit in result["excerpts"]:
        if not PurePosixPath(hit["path"]).name.startswith("test_"):
            continue
        overlap = words(hit["text"]) & question_words
        for line_number, text in enumerate(hit["text"].splitlines(), hit["start_line"]):
            try:
                statement = ast.parse(text.strip()).body[0]
            except (SyntaxError, IndexError):
                continue
            call = getattr(statement, "value", None)
            if not isinstance(call, ast.Call):
                continue
            name = ast.unparse(call.func)
            terms = words(name)
            if name.endswith("Mock") or "assert" in terms:
                continue
            score = len(terms & question_words)
            if not score and len(overlap) >= 3 and isinstance(call.func, ast.Attribute):
                score = 0.1
            if score:
                choices.append((score, hit["path"], line_number, name))
    if not choices:
        return None
    _, path, line, name = sorted(choices, key=lambda x: (-x[0], x[2], x[1]))[0]
    return dict(path=path, line=line, symbol=name, relation="implementation")


def evidence_workflow(config, repo, sha, question, scope="", max_bytes=8192):
    if type(max_bytes) is not int or not 2048 <= max_bytes <= 65536:
        raise ValueError("max_bytes must be an integer from 2048 to 65536")
    # Reserve space for the optional follow-up and wrapper metadata.
    revision = Revision(config, repo, sha)
    verified = {}
    supplements = [] if wants_document(question) else None
    first = read_revision_evidence(revision, question, scope, max_bytes // 2, verified, supplements)
    result = dict(repo=repo, sha=first["sha"], scope=scope, status=first["status"],
                  reason=first.get("reason", ""), excerpts=first["excerpts"],
                  first={k: v for k, v in first.items() if k != "excerpts"}, followup=None)
    anchor = choose_followup(question, first)
    if anchor:
        query = Query(config, repo, sha, scope, max_bytes // 2, revision=revision, verified=verified)
        follow = follow_in_query(query, **anchor)
        result["followup"] = {k: v for k, v in follow.items() if k != "excerpts"}
        if follow["status"] == "static_target":
            result["excerpts"] = first["excerpts"] + follow["excerpts"]
    if len(json.dumps(result, separators=(",", ":")).encode()) > max_bytes:
        result["followup"] = None
        result["excerpts"] = first["excerpts"]
    if len(json.dumps(result, separators=(",", ":")).encode()) > max_bytes:
        raise ValueError("Evidence and metadata exceed max_bytes")
    if supplements is not None and first["excerpts"]:
        status = "no_match"
        if supplements:
            with_doc = dict(result, excerpts=[*result["excerpts"], supplements[0]], documentation="candidate")
            if len(json.dumps(with_doc,separators=(",", ":")).encode()) <= max_bytes:
                return with_doc
            status = "omitted_for_budget"
        if len(json.dumps(dict(result,documentation=status),separators=(",", ":")).encode()) <= max_bytes:
            result["documentation"] = status
    return result
