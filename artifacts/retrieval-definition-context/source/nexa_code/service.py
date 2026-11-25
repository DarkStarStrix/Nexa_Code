"""One-call retrieval with explicit snapshot identity and conservative evidence gates."""

import ast
from functools import partial
import re
from pathlib import PurePosixPath

from ._version import __version__
from .compound_request import comparison_clause, comparison_subjects, compound_clauses, compose
from .diagnostic_catalog import diagnostic_evidence
from .document_proof import documentation_excerpt, split_document_request
from .evidence import read_revision_evidence, result_size
from .index import MissingIndex, build_index
from .navigation import Query
from .query_intent import intent, unresolved_subject
from .repository import Revision, valid_scope
from .retrieval import limit_to_file, request_index, resolve_source_file
from .sequence_comparison import sequence_comparison
from .source_search import request as source_requirements, source_search, symbol_anchored_source


FILE_SCOPE = re.compile(r"\s*in\s+`?(?P<path>[A-Za-z0-9_./-]+\.py)`?\s*,\s*", re.I)
FILE_SYMBOL = re.compile(r"for\s+`?(?P<name>[A-Za-z_]\w*(?:\.\w+)*)`?\s*,\s*", re.I)


_FILE_PATH = r"(?P<quote>`?)(?P<path>[A-Za-z0-9_./-]+\.py)(?P=quote)"
_FILE_LOCATION = (
    re.compile(r"(?:\s*[.?!;,]\s*|\s+)limit\s+(?:inspection|search)\s+to\s+"
               + _FILE_PATH + r"[.?!]?\s*$", re.I),
    re.compile(r"\s*(?:,\s*)?\b(?:in|within)\s+" + _FILE_PATH
               + r"(?=\s+(?:that|which|where)\b|[.?!]?\s*$)", re.I),
)
_FILE_APPENDIX = re.compile(r":\s+" + _FILE_PATH + r"[.?!]?\s*$", re.I)
_FILE_REFERENCE = re.compile(r"\b(?:in|within)\s+" + _FILE_PATH + r"(?=[\s.?!;,]|$)", re.I)
_SOURCE_LITERAL = re.compile(r"\b(?:[A-Z][A-Z0-9]+_)+[A-Z][A-Z0-9]+\b")


def source_file_request(question):
    """Extract an explicit source-location clause and retain its search text."""
    if prefix := FILE_SCOPE.match(question):
        return prefix["path"], question[prefix.end():]
    for pattern in _FILE_LOCATION:
        if match := pattern.search(question):
            return match["path"], " ".join(part for part in (
                question[:match.start()].strip(), question[match.end():].strip(),
            ) if part)
    if appendix := _FILE_APPENDIX.search(question):
        # Some structural predicates need the location text as part of the request.
        return appendix["path"], question
    return None


def resolve_file_request(revision, scope, question, filename):
    names = {filename, *(entry["path"] for entry in _FILE_REFERENCE.finditer(question))}
    paths = {resolve_source_file(revision, scope, name) for name in names}
    return paths.pop() if len(paths) == 1 else None


def proof_location_matches(revision, scope, clause, proof):
    requirement = source_file_request(clause)
    if not requirement:
        return _FILE_REFERENCE.search(clause) is None
    filename, remaining = requirement
    path = resolve_file_request(revision, scope, clause, filename)
    if not path or path not in {proof.get("test_path"), proof.get("target_path")}:
        return False
    # The strict compiler already binds a named test. It does not bind a
    # location-prefixed name on the implementation side.
    if FILE_SYMBOL.match(remaining):
        return (FILE_SCOPE.match(clause) is not None and path == proof.get("test_path")
                and PurePosixPath(path).name.startswith("test_"))
    return True


def scoped_abstention(revision, scope, reason):
    return dict(
        repo=revision.repo, sha=revision.sha, scope=scope, status="insufficient_evidence",
        excerpts=[], link=None, server_version=__version__, source_mode="committed_snapshot",
        retrieval_route="source_search_v3", reason=reason,
    )


def scoped_result(revision, question, scope, max_bytes, search_intent, named_test, path, *, symbols=()):
    """Require named constants in the cited source, not in comments or adjacent code."""
    with limit_to_file(revision, path):
        result = source_search(revision, question, scope, max_bytes, search_intent=search_intent,
                               named_test=named_test, symbol_hints=symbols)
    if not result["excerpts"] or not _SOURCE_LITERAL.search(question):
        return result
    _, _, _, names = source_requirements(question)
    literals = {name for name in names if _SOURCE_LITERAL.fullmatch(name)}
    if not literals:
        return result
    source = Query(revision.config, revision.repo, revision.sha, scope, max_bytes, revision=revision).load(path)
    ranges = [(e["start_line"], e["end_line"]) for e in result["excerpts"]
              if source and e["path"] == path and e["blob"] == source.entry.oid]
    observed = set()
    if source and source.tree:
        standalone = {node.value for node in ast.walk(source.tree) if isinstance(node, ast.Expr)}
        for node in ast.walk(source.tree):
            if not any(lo <= getattr(node, "lineno", 0) <= hi for lo, hi in ranges):
                continue
            if isinstance(node, ast.Name):
                observed.add(node.id)
            elif isinstance(node, ast.Attribute):
                observed.add(node.attr)
            elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
                  and node not in standalone):
                observed.add(node.value)
    if literals <= observed:
        return result
    return scoped_abstention(revision, scope, "The cited code does not reference every requested constant.")


_PYTHON_SYMBOL = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")


def retrieve(config, question, repo=None, sha=None, scope="", max_bytes=8192, *, symbols=None):
    if not isinstance(question, str) or not question.strip() or len(question) > 4096:
        raise ValueError("question must contain 1 to 4096 characters")
    if type(max_bytes) is not int or not 1024 <= max_bytes <= 65536:
        raise ValueError("max_bytes must be an integer between 1024 and 65536")
    valid_scope(scope)
    if symbols is not None and (
        not isinstance(symbols, (list, tuple)) or not 1 <= len(symbols) <= 4
        or not all(isinstance(name, str) and len(name) <= 256 and _PYTHON_SYMBOL.fullmatch(name)
                   for name in symbols)
        or len(set(symbols)) != len(symbols)
    ):
        raise ValueError("symbols must contain one to four distinct Python definition names")
    anchored = bool(symbols) and not split_document_request(question) and any(
        intent(part) == "source" for part in (compound_clauses(question) or (question,))
    )
    if repo is None:
        repo = config.default_repo
        if repo is None and len(config.sources) == 1:
            repo = config.sources[0].name
        if repo is None:
            raise ValueError(
                "Select repo or configure default_repo; no unique repository is selected"
            )
    if not isinstance(repo, str) or not repo:
        raise ValueError("repo must be a registered repository name")
    revision = Revision.at_head(config, repo) if sha is None else Revision(config, repo, sha)
    if not anchored and unresolved_subject(question):
        return dict(
            repo=repo, sha=revision.sha, scope=scope, server_version=__version__,
            source_mode="committed_snapshot", retrieval_route="clarification",
            status="insufficient_evidence", excerpts=[], link=None,
            reason="The intended subject is unresolved. Specify its owner, file, or which alternative you mean.",
        )
    if config.diagnostic_catalog is not None and intent(question) == "proof":
        diagnostic = diagnostic_evidence(revision, question, scope, max_bytes)
        if diagnostic is not None:
            route = "reviewed_proof_catalog" if diagnostic["status"] == "supported_relationship" else "diagnostic_catalog"
            diagnostic.update(server_version=__version__, retrieval_route=route,
                              source_mode="committed_snapshot")
            if result_size(diagnostic) <= max_bytes:
                return diagnostic
    try:
        with request_index(revision):
            return retrieve_from_index(revision, question, scope, max_bytes, symbols=symbols if anchored else None)
    except MissingIndex:
        build_index(config, repo, revision.sha)
    with request_index(revision):
        return retrieve_from_index(revision, question, scope, max_bytes, symbols=symbols if anchored else None)


def documented_proof(revision, scope, proof_question, literal, max_bytes):
    proof = retrieve_from_index(revision, proof_question, scope, max_bytes)
    if proof["status"] != "supported_relationship":
        return proof
    doc = documentation_excerpt(revision, scope, literal, max_bytes)
    if doc is not None:
        result = {**proof, "excerpts": [*proof["excerpts"], doc]}
        if result_size(result) <= max_bytes:
            return result
    return dict(
        repo=revision.repo, sha=revision.sha, scope=scope, excerpts=[], link=None,
        server_version=__version__, retrieval_route="strict_relationship",
        source_mode="committed_snapshot",
        status="budget_exceeded" if doc is not None else "insufficient_evidence",
        reason=("The complete proof and documentation exceed max_bytes." if doc is not None
                else "No unique committed documentation line contains the requested literal."),
    )


def retrieve_from_index(revision, question, scope, max_bytes, *, symbols=None):
    if (document := split_document_request(question)) and intent(document[0]) == "proof":
        return documented_proof(revision, scope, *document, max_bytes)
    if clauses := compound_clauses(question):
        if prefix := FILE_SCOPE.match(clauses[0]):
            # The leading scope governs clauses that provide no file of their own.
            clauses = (clauses[0], *(clause if source_file_request(clause) else
                       f"In `{prefix['path']}`, {clause}" for clause in clauses[1:]))
        retrieve_clause = partial(retrieve_from_index, symbols=symbols) if symbols else retrieve_from_index
        return compose(retrieve_clause, proof_location_matches, revision, question, clauses, scope, max_bytes)
    file_scope = FILE_SCOPE.match(question)
    if comparison := comparison_subjects(question[file_scope.end():] if file_scope else question):
        if not file_scope and (partition := sequence_comparison(revision, comparison, scope, max_bytes)):
            return partition
        clauses = tuple(
            (f"In `{file_scope['path']}`, " if file_scope else "") + comparison_clause(subject)
            for subject in comparison
        )
        return compose(retrieve_from_index, proof_location_matches, revision, question, clauses,
                       scope, max_bytes, comparison=comparison)
    repo = revision.repo
    # Test-source navigation never grants a behavioral relationship claim.
    search_intent = intent(question)
    if search_intent == "proof":
        proof_test = None
        if file_scope and PurePosixPath(file_scope["path"]).name.startswith("test_"):
            path = resolve_source_file(revision, scope, file_scope["path"])
            question = question[file_scope.end():]
            name = None
            if symbol := FILE_SYMBOL.match(question):
                name = symbol["name"]
                question = question[symbol.end():]
            proof_test = path, name
        result = read_revision_evidence(
            revision, question, scope, max_bytes, proof_only=True, proof_test=proof_test,
        )
        if result.get("excerpts") and result.get("status") != "supported_relationship":
            result = dict(
                repo=repo,
                sha=revision.sha,
                scope=scope,
                status="insufficient_evidence",
                excerpts=[],
                link=None,
                reason="Source candidates do not establish the requested test/implementation proof.",
            )
        result.update(
            server_version=__version__,
            retrieval_route="strict_relationship",
            source_mode="committed_snapshot",
        )
        if result_size(result) > max_bytes:
            result = dict(
                repo=repo,
                sha=revision.sha,
                scope=scope,
                status="budget_exceeded",
                excerpts=[],
                link=None,
                server_version=__version__,
                retrieval_route="strict_relationship",
                source_mode="committed_snapshot",
                reason="Required evidence and metadata do not fit max_bytes.",
            )
        return result
    # Explicit definition navigation retains the exact path. Behavioral
    # questions pass symbol hints to the ordinary source verifier.
    exact_definition = bool(symbols) and search_intent == "source" and re.match(
        r"\s*(?:show|find|locate)\s+(?:me\s+)?(?:the\s+)?(?:definitions?|implementations?)\s+(?:of|for)\b",
        question, re.I,
    )
    if exact_definition and not source_file_request(question):
        return symbol_anchored_source(revision, question, symbols, scope, max_bytes)
    if search_intent in {"source", "test_source"} and (target := source_file_request(question)):
        filename, remaining = target
        if path := resolve_file_request(revision, scope, question, filename):
            question = remaining
            named_test = None
            if symbol := FILE_SYMBOL.match(question):
                name = symbol["name"]
                question = f"In `{name}`, " + question[symbol.end():]
                if search_intent == "test_source" and name.rsplit(".", 1)[-1].startswith("test_"):
                    named_test = name
            if exact_definition:
                with limit_to_file(revision, path):
                    return symbol_anchored_source(revision, question, symbols, scope, max_bytes)
            return scoped_result(revision, question, scope, max_bytes, search_intent, named_test, path,
                                 symbols=(symbols or ()) if search_intent == "source" else ())
        return scoped_abstention(revision, scope, "The requested file is absent or ambiguous in the selected scope.")
    return source_search(revision, question, scope, max_bytes,
                         symbol_hints=(symbols or ()) if search_intent == "source" else ())
