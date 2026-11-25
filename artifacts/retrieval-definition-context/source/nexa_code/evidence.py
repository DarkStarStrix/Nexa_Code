"""Return bounded source evidence from the same revision used to rank candidates."""

from __future__ import annotations

from collections import deque
import json
import re
from io import BytesIO
from itertools import islice

from .docs_candidates import wants_document
from .repository import Revision, blob_matches, valid_scope
from .retrieval import rank_revision
from .proof_integrity import verify as verify_proof


def result_size(result):
    return len(json.dumps(result, separators=(",", ":")).encode())


def git_window(data, hit, anchor):
    if "required_span" in hit:
        start, end = hit["required_span"]
        if not 1 <= start <= anchor <= end:
            raise ValueError("Invalid required proof span")
        lines = list(islice(BytesIO(data), start - 1, end))
        if len(lines) != end - start + 1:
            raise ValueError("Required proof span is absent from the Git blob")
        return start, lines
    lo = max(1, min(hit["start_line"] - 3, anchor))
    lo = max(lo, anchor - 8)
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
    if not blob_matches(entry, data) or b"\0" in data:
        raise ValueError("Invalid Git source blob")
    return data


def read_evidence(config, repo, sha, question, scope="", max_bytes=8192):
    return read_revision_evidence(
        Revision(config, repo, sha), question, scope, max_bytes
    )


def literal_evidence(revision, question, scope, max_bytes):
    """Exact scoped literal navigation, never a behavioral relationship proof."""
    valid_scope(scope)
    result = dict(
        repo=revision.repo,
        sha=revision.sha,
        scope=scope,
        parser_failure_count=0,
        excerpts=[],
        link=None,
        status="insufficient_evidence",
        reason="No eligible exact literal in scope.",
    )
    scanned = 0
    with revision.reader() as read:
        for entry in revision.entries(scope):
            if scanned == 128:
                result["truncated"] = True
                break
            scanned += 1
            data = verified_blob(read, entry)
            for number, line in enumerate(data.splitlines(keepends=True), 1):
                if question.encode("utf-8") not in line:
                    continue
                hit = dict(path=entry.path, blob=entry.oid)
                passage = excerpt(hit, "candidate", number, number, [line])
                result.update(
                    status="unlinked_candidates",
                    reason="Exact literal source navigation; no test or behavioral claim.",
                    excerpts=[passage],
                )
                if result_size(result) > max_bytes:
                    result.update(
                        status="budget_exceeded",
                        excerpts=[],
                        reason="Required encoded whole line does not fit max_bytes.",
                    )
                return result
    return result


def read_revision_evidence(
    revision, question, scope, max_bytes, verified=None, supplements=None, *, proof_only=False, proof_test=None
):
    if type(max_bytes) is not int or not 1024 <= max_bytes <= 65536:
        raise ValueError("max_bytes must be an integer between 1024 and 65536")
    if (
        not proof_only
        and isinstance(question, str)
        and scope
        and re.fullmatch(r"[A-Za-z_]\w*", question.strip())
    ):
        return literal_evidence(revision, question.strip(), scope, max_bytes)
    repo = revision.repo
    ranked = rank_revision(
        revision,
        question,
        scope,
        8,
        evidence_only=True,
        document=supplements is not None and wants_document(question),
        proof_only=proof_only,
        proof_test=proof_test,
    )
    proof = ranked.get("behavior_proof")
    wrapper_proof = proof is not None and proof["kind"] in {"caught_exception_state", "preempted_call", "identity_filter"}
    return_proof = proof is not None and proof["kind"] == "decorated_successful_return"
    hits = ranked["matches"][:5 if return_proof else 3 if wrapper_proof else 2]
    exact_definition = (
        len(hits) == 1 and hits[0].get("evidence") == "exact class definition"
    )
    edge = hits[0].get("static_test_call") if len(hits) == 2 else None
    hop = edge.get("forwarded_guard") if edge else None
    # Call edges and matched assertion text establish navigation, but do not
    # establish that the assertion proves the behavior asked about. Keep this
    # publication boundary conservative until a behavior proof is available.
    asks_for_test = re.search(
        r"\b(?:test|tests|regression|assertion|assertions)\b", question, re.I
    )
    relationship = edge or ranked.get("assertion_match") or ranked.get("fixture_call")
    if hits and (asks_for_test or relationship) and not proof:
        result = dict(
            repo=repo,
            sha=revision.sha,
            scope=scope,
            parser_failure_count=len(ranked["parser_failures"]),
            excerpts=[],
            status="insufficient_evidence",
            link=None,
            reason="Candidates were found, but the requested behavior is not proven by a test assertion linked to the implementation.",
        )
        if result_size(result) > max_bytes:
            raise ValueError("Result metadata exceeds max_bytes")
        return result
    if edge and (
        hits[1].get("static_test_call") != edge
        or [h["path"] for h in hits]
        != [edge["test_path"], hop["path"] if hop else edge["target_path"]]
    ):
        raise ValueError("Inconsistent indexed test-call evidence")
    result = dict(
        repo=repo,
        sha=revision.sha,
        scope=scope,
        parser_failure_count=len(ranked["parser_failures"]),
        excerpts=[],
        status="supported_relationship"
        if proof
        else "definition"
        if exact_definition
        else "static_pair"
        if edge
        else "unlinked_candidates",
        link=edge,
    )
    if proof:
        expected = [
            (proof["test_path"], proof["assertion_line"]),
            (proof["target_path"], proof["guard_line"]),
        ]
        if return_proof:
            expected.extend((proof["target_path"], line)
                            for line in proof["additional_implementation_lines"])
            expected.append((proof["test_path"], proof["import_line"]))
        if wrapper_proof:
            wrapper_line = proof["state_line"] if proof["kind"] == "caught_exception_state" else proof["wrapper_line"]
            expected.insert(1, (proof["wrapper_path"], wrapper_line))
        if [(hit["path"], hit["start_line"]) for hit in hits] != expected:
            raise ValueError("Inconsistent behavior proof citations")
        result["behavior_proof"] = proof
        result["reason"] = proof.get("explanation") or (
            "The test asserts unchanged bytes from the same saved checkpoint after serialization fails; "
            "the resolved writer serializes into a temporary file before replacing the destination."
            if proof["kind"] == "checkpoint_byte_preservation"
            else "The test calls the resolved launcher, asserts exit code 2 and reads its guard diagnostic from stderr."
        )
    if edge and not proof:
        result["reason"] = (
            "The source links the test call to this definition. Its relevance to the requested behavior is unverified."
        )
    if not hits:
        result.update(
            status="insufficient_evidence",
            reason=ranked.get("reason", "No ranked passage in scope."),
        )
        if result_size(result) > max_bytes:
            raise ValueError("Result metadata exceeds max_bytes")
        return result
    assertion = ranked.get("assertion_match")
    if assertion:
        if [(h["path"], h["start_line"]) for h in hits] != [
            (assertion["test_path"], assertion["assertion_line"]),
            (assertion["target_path"], assertion["guard_line"]),
        ]:
            raise ValueError("Inconsistent assertion citation")
        result["assertion_match"] = assertion
        if not proof:
            reason = (
                "The assertion reads a key constructed by a candidate method reachable from the test. Object identity is unverified."
                if assertion.get("kind") == "dictionary_key"
                else "The assertion and a reachable candidate guard share a diagnostic. Runtime dispatch is unverified."
            )
            if assertion.get("kind") == "constructor_diagnostic":
                reason = "A constructor test expects text matching a candidate raise in an imported package. Dispatch is unverified."
            if assertion.get("kind") == "fixture_method":
                reason = (
                    "The assertion checks a "
                    + assertion["observation"]
                    + ". The implementation line is ranked inside the candidate method; causality and execution are unverified."
                )
            result["reason"] = reason
    elif call := ranked.get("fixture_call"):
        if [(h["path"], h["start_line"]) for h in hits] != [
            (call["test_path"], call["call_end_line"]),
            (call["target_path"], call["guard_line"]),
        ]:
            raise ValueError("Inconsistent fixture call citation")
        result.update(
            fixture_call=call,
            reason="The test calls this candidate method. No related assertion was established.",
        )
    elif proof:
        pass
    elif exact_definition:
        result["reason"] = (
            "The exact class definition is present in the selected snapshot and scope."
        )
    elif not edge:
        if ranked.get("candidate_reason"):
            result["candidate_selection"] = "traced"
        result["reason"] = ranked.get(
            "candidate_reason",
            "No unique static test-to-implementation link established for these candidates.",
        )
    if ranked.get("contradiction"):
        result["status"] = "contradiction"
    paths = {h["path"] for h in hits}
    doc = ranked.get("doc_hit")
    if doc:
        paths.add(doc["path"])
    if hop:
        paths.add(edge["target_path"])
    if any(scope and not p.startswith(scope + "/") for p in paths):
        raise ValueError("Indexed path is outside the selected scope")
    windows = []
    # Start the blob reader while Git resolves the candidate tree entries.
    # Every read still requires the authoritative path and object ID.
    with revision.reader() as read:
        retained = (
            verify_proof(revision, read, ranked.get("proof_verification"), scope,
                         verified_blob, retain=paths)
            if proof else {}
        )
        entries = {path: entry for path, (entry, _) in retained.items()}
        unresolved = paths - entries.keys()
        if unresolved:
            entries.update((entry.path, entry)
                           for entry in revision.entries(*sorted(unresolved))
                           if entry.path in unresolved)

        def citation_data(entry):
            stored = retained.get(entry.path)
            return stored[1] if stored is not None else verified_blob(read, entry)

        if hop and (
            hits[1]["blob"] != hop["blob"] or hits[1]["start_line"] != hop["guard_line"]
        ):
            raise ValueError("Inconsistent forwarded guard citation")
        if hop and (
            edge["target_path"] not in entries
            or entries[edge["target_path"]].oid != hop["wrapper_blob"]
        ):
            raise ValueError("Forwarding wrapper disagrees with the eligible Git tree")
        last_oid = None
        if hop:
            wrapper = entries[edge["target_path"]]
            data = citation_data(wrapper)
            last_oid = wrapper.oid
            git_window(
                data, {"start_line": hop["wrapper_call_line"]}, hop["wrapper_call_line"]
            )
        for i, hit in enumerate(hits):
            entry = entries.get(hit["path"])
            if entry is None or entry.oid != hit["blob"]:
                raise ValueError("Index and eligible Git tree entry disagree")
            if entry.oid != last_oid:
                data = citation_data(entry)
                last_oid = entry.oid
            if verified is not None:
                verified[entry.path] = (entry, data)
            role = (
                ("test" if i == 0 or (return_proof and i == len(hits) - 1) else "implementation")
                if proof
                else "implementation"
                if exact_definition
                else ("test", "implementation")[i]
                if edge
                else "candidate"
            )
            anchor = edge["call_line"] if edge and i == 0 else hit["start_line"]
            lo, lines = git_window(data, hit, anchor)
            windows.append((hit, role, anchor, lo, lines))
        if doc:
            entry = entries.get(doc["path"])
            if entry is None or entry.oid != doc["blob"]:
                raise ValueError(
                    "Documentation candidate disagrees with the eligible Git tree"
                )
            raw = citation_data(entry)
            line = doc["start_line"]
            start, chunk = git_window(raw, doc, line)
            supplements.append(excerpt(doc, "documentation", line, start, chunk))
    # Keep both anchors together. Narrow context before dropping an entire role.
    for radius in (12, 4, 2, 1, 0):
        result["excerpts"] = []
        for hit, role, anchor, lo, lines in windows:
            if "required_span" in hit:
                begin, end = lo, lo + len(lines)
            else:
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
    result.pop("behavior_proof", None)
    result.update(
        excerpts=[],
        status="budget_exceeded",
        link=None,
        reason="Required whole lines and citations do not fit max_bytes.",
    )
    if result_size(result) > max_bytes:
        raise ValueError("Result metadata exceeds max_bytes")
    return result
