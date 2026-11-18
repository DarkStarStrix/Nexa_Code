"""Return bounded source evidence from the same revision used to rank candidates."""

from __future__ import annotations

from collections import deque
import hashlib
import json
from io import BytesIO

from .docs_candidates import wants_document
from .repository import Revision
from .retrieval import rank_revision


def result_size(result):
    return len(json.dumps(result, separators=(",", ":")).encode())


def git_window(data, hit, anchor, bounds=None):
    lo = max(1, min(hit["start_line"] - 3, anchor))
    lo = max(lo, anchor - 8)
    if bounds and bounds[0] <= anchor <= bounds[1]:
        lo = max(bounds[0], min(lo, bounds[1] - 11))
    lines = deque(maxlen=12)
    end = 0
    for number, line in enumerate(BytesIO(data), 1):
        if number >= lo + 12:
            break
        lines.append(line)
        end = number
    lo = end - len(lines) + 1
    lines = list(lines)
    if not lo <= anchor < lo + len(lines):
        raise ValueError("Indexed line is absent from the Git blob")
    return lo, lines


def excerpt(hit, role, anchor, lo, lines):
    data = b"".join(lines)
    try:
        text, encoding = data.decode(), "utf-8"
    except UnicodeDecodeError:
        text, encoding = data.decode("iso-8859-1"), "iso-8859-1"
    return dict(
        path=hit["path"],
        blob=hit["blob"],
        role=role,
        anchor_line=anchor,
        start_line=lo,
        end_line=lo + len(lines) - 1,
        text=text,
        encoding=encoding,
    )


def verified_blob(read, entry):
    data = read(entry)
    digest = hashlib.new("sha1" if len(entry.oid) == 40 else "sha256")
    digest.update(f"blob {len(data)}\0".encode())
    digest.update(data)
    if digest.hexdigest() != entry.oid or b"\0" in data:
        raise ValueError("Invalid Git source blob")
    return data


def read_evidence(config, repo, sha, question, scope="", max_bytes=8192):
    return read_revision_evidence(Revision(config, repo, sha), question, scope, max_bytes)


def read_revision_evidence(revision, question, scope, max_bytes, verified=None, supplements=None):
    if type(max_bytes) is not int or not 1024 <= max_bytes <= 65536:
        raise ValueError("max_bytes must be an integer between 1024 and 65536")
    repo = revision.repo
    ranked = rank_revision(revision, question, scope, 8, evidence_only=True,
                           document=supplements is not None and wants_document(question))
    hits = ranked["matches"][:2]
    edge = hits[0].get("static_test_call") if len(hits) == 2 else None
    hop = edge.get("forwarded_guard") if edge else None
    if edge and (
        hits[1].get("static_test_call") != edge
        or [h["path"] for h in hits] != [edge["test_path"], hop["path"] if hop else edge["target_path"]]
    ):
        raise ValueError("Inconsistent indexed test-call evidence")
    result = dict(
        repo=repo,
        sha=revision.sha,
        scope=scope,
        parser_failure_count=len(ranked["parser_failures"]),
        excerpts=[],
        status="static_pair" if edge else "unlinked_candidates",
        link=edge,
    )
    if edge:
        result["reason"] = "The source links the test call to this definition. Its relevance to the requested behavior is unverified."
    if not hits:
        result.update(status="insufficient_evidence", reason=ranked.get("reason", "No ranked passage in scope."))
        if result_size(result) > max_bytes:
            raise ValueError("Result metadata exceeds max_bytes")
        return result
    assertion = ranked.get("assertion_match")
    if assertion:
        if [(h["path"], h["start_line"]) for h in hits] != [
            (assertion["test_path"], assertion["assertion_line"]), (assertion["target_path"], assertion["guard_line"])
        ]:
            raise ValueError("Inconsistent assertion citation")
        reason = ("The assertion reads a key constructed by a candidate method reachable from the test. Object identity is unverified."
                  if assertion.get("kind") == "dictionary_key" else
                  "The assertion and a reachable candidate guard share a diagnostic. Runtime dispatch is unverified.")
        if assertion.get("kind") == "constructor_diagnostic":
            reason = "A constructor test expects text matching a candidate raise in an imported package. Dispatch is unverified."
        if assertion.get("kind") == "fixture_method":
            reason = ("The assertion checks a " + assertion["observation"] +
                      ". The implementation line is ranked inside the candidate method; causality and execution are unverified.")
        result.update(assertion_match=assertion, reason=reason)
    elif call := ranked.get("fixture_call"):
        if [(h["path"], h["start_line"]) for h in hits] != [
            (call["test_path"], call["call_end_line"]), (call["target_path"], call["guard_line"])
        ]:
            raise ValueError("Inconsistent fixture call citation")
        result.update(fixture_call=call, reason="The test calls this candidate method. No related assertion was established.")
    elif not edge:
        if ranked.get("candidate_reason"):
            result["candidate_selection"] = "traced"
        result["reason"] = ranked.get("candidate_reason", "No unique static test-to-implementation link established for these candidates.")
    paths = {h["path"] for h in hits}
    doc = ranked.get("doc_hit")
    if doc:
        paths.add(doc["path"])
    if hop:
        paths.add(edge["target_path"])
    if any(scope and not p.startswith(scope + "/") for p in paths):
        raise ValueError("Indexed path is outside the selected scope")
    entries = {e.path: e for e in revision.entries(*sorted(paths)) if e.path in paths}
    if hop and (hits[1]["blob"] != hop["blob"] or hits[1]["start_line"] != hop["guard_line"]):
        raise ValueError("Inconsistent forwarded guard citation")
    if hop and (edge["target_path"] not in entries or entries[edge["target_path"]].oid != hop["wrapper_blob"]):
        raise ValueError("Forwarding wrapper disagrees with the eligible Git tree")
    windows = []
    with revision.reader() as read:
        last_oid = None
        if hop:
            wrapper = entries[edge["target_path"]]
            data = verified_blob(read, wrapper)
            last_oid = wrapper.oid
            git_window(data, {"start_line": hop["wrapper_call_line"]}, hop["wrapper_call_line"])
        for i, hit in enumerate(hits):
            entry = entries.get(hit["path"])
            if entry is None or entry.oid != hit["blob"]:
                raise ValueError("Index and eligible Git tree entry disagree")
            if entry.oid != last_oid:
                data = verified_blob(read, entry)
                last_oid = entry.oid
            if verified is not None:
                verified[entry.path] = (entry, data)
            role = ("test", "implementation")[i] if edge else "candidate"
            anchor = edge["call_line"] if edge and i == 0 else hit["start_line"]
            bounds = ((edge["test_definition_line"], edge["test_definition_end"])
                      if edge and i == 0 and "test_definition_line" in edge else None)
            lo, lines = git_window(data, hit, anchor, bounds)
            windows.append((hit, role, anchor, lo, lines))
        if doc:
            entry = entries.get(doc["path"])
            if entry is None or entry.oid != doc["blob"]:
                raise ValueError("Documentation candidate disagrees with the eligible Git tree")
            raw = verified_blob(read,entry)
            line = doc["start_line"]
            start, chunk = git_window(raw,doc,line)
            supplements.append(excerpt(doc,"documentation",line,start,chunk))
    # Keep both anchors together. Narrow context before dropping an entire role.
    for radius in (12, 4, 2, 1, 0):
        result["excerpts"] = []
        for hit, role, anchor, lo, lines in windows:
            begin = max(lo, anchor - radius)
            end = min(lo + len(lines), anchor + radius + 1)
            selected = lines[begin - lo : end - lo]
            if sum(map(len, selected)) > max_bytes:
                break
            result["excerpts"].append(excerpt(hit, role, anchor, begin, selected))
        else:
            if result_size(result) <= max_bytes:
                return result
    result.pop("assertion_match", None)
    result.pop("fixture_call", None)
    result.update(
        excerpts=[],
        status="budget_exceeded",
        link=None,
        reason="Required whole lines and citations do not fit max_bytes.",
    )
    if result_size(result) > max_bytes:
        raise ValueError("Result metadata exceeds max_bytes")
    return result
