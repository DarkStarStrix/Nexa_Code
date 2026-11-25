"""Plan independent source and proof clauses against one snapshot."""

import re

from ._version import __version__
from .evidence import result_size
from .extract import words
from .query_intent import intent, split_trailing_purpose


_DELIMITER = re.compile(
    r"`[^`]*`"
    r'|"[^"\\]*(?:\\.[^"\\]*)*"'
    r"|(?<!\w)'[^'\\]*(?:\\.[^'\\]*)*'"
    r"|(?P<split>;|\band\s+also\b)"
    r"|(?P<coordinated>(?:,\s*)?\band\b(?!\s+also\b))"
    r"|(?P<comma>,)",
    re.I,
)
_START = re.compile(
    r"\s*(?:also\s+)?(?:(?:show|find|locate|identify|explain|trace|cite|prove|"
    r"where|which|what|how|does|do|can|is|are)\b|in\s+`?[^\s,]+`?\s*,)",
    re.I,
)
_COORDINATED_START = re.compile(
    r"\s*(?:in\s+`?[\w./-]+\.py`?\s*,\s*)?"
    r"(?:show|find|locate|identify|cite|prove)\b",
    re.I,
)
_ANAPHOR = re.compile(r"\b(?:it|its|they|them|their|the same)\b", re.I)
_INDEPENDENT_QUESTION = re.compile(
    r"\s*(?:where|which|what|how)\s+"
    r"(?!(?:(?:is|are|does|do|will|can)\s+)?(?:it|they|its|their|that|this|these|those|the\s+same)\b)",
    re.I,
)

_DEPENDENT_COMMAND = re.compile(
    r"\s*(?:in\s+`?[^\s,]+`?\s*,\s*)?"
    r"(?:show|find|locate|identify|explain|trace|cite)\s+"
    r"(?:it\b|its\b|them\b|their\b|the\s+same\b)",
    re.I,
)


def compound_clauses(question):
    """Split only explicit, separately introduced clauses outside quoted text."""
    clauses = []
    start = 0
    for match in _DELIMITER.finditer(question):
        # A bare conjunction may introduce a linked consequence or an
        # independent instruction. Require a fresh command for the latter.
        starts_clause = (
            match["split"] and _START.match(question, match.end())
            or match["coordinated"]
            and _COORDINATED_START.match(question, match.end())
            and not _DEPENDENT_COMMAND.match(question, match.end())
            or (match["comma"] or match["coordinated"] and match[0].startswith(","))
            and _INDEPENDENT_QUESTION.match(question[start:match.start()])
            and _INDEPENDENT_QUESTION.match(question, match.end())
            and not _ANAPHOR.search(question, match.end())
        )
        if starts_clause:
            clauses.append(question[start : match.start()].strip())
            start = match.end()
    if not clauses:
        return ()
    clauses.append(question[start:].strip())
    return tuple(re.sub(r"^also\s+", "", clause, flags=re.I) for clause in clauses)


_SIDE_BY_SIDE = re.compile(r"\s*[, ]?\s+side[- ]by[- ]side[.?!]?\s*$", re.I)
_COMPARISON_COMMAND = re.compile(r"\s*(?:show|find|locate)\s+", re.I)
_EXACT_SUBJECT = re.compile(r"`([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)`")
_SUBJECT_WORDS = re.compile(r"[A-Za-z0-9_ -]{1,120}")


def comparison_subjects(question):
    """Recognize two explicit source operands, preserving noun roles."""
    if intent(question) != "source":
        return ()
    command, _ = split_trailing_purpose(question)
    marker = _SIDE_BY_SIDE.search(command)
    prefix = _COMPARISON_COMMAND.match(command)
    if not marker or not prefix:
        return ()
    operands = command[prefix.end():marker.start()]
    joins = [m for m in _DELIMITER.finditer(operands) if m["coordinated"]]
    if len(joins) != 1:
        return ()
    join, = joins
    subjects = tuple(re.sub(r"^(?:the|an?)\s+", "", item.strip(), flags=re.I)
                     for item in (operands[:join.start()], operands[join.end():]))
    return subjects if all(_EXACT_SUBJECT.fullmatch(s) or _SUBJECT_WORDS.fullmatch(s) for s in subjects) else ()


def comparison_clause(subject):
    if exact := _EXACT_SUBJECT.fullmatch(subject):
        return f"Show the definition named `{exact[1]}`."
    return f"Show {subject}."


def comparison_binding(subject, excerpts):
    """Require a unique committed symbol independently identifying the operand."""
    exact = _EXACT_SUBJECT.fullmatch(subject)
    terms = set(words(subject))
    hits = set()
    for item in excerpts:
        symbol = item.get("symbol")
        if not symbol or item["role"] not in {"implementation", "definition"}:
            continue
        if exact:
            match = symbol == exact[1] or symbol.endswith("." + exact[1])
        else:
            match = bool(terms & set(words(symbol))) and terms <= set(words(symbol + " " + item["path"]))
        if match:
            hits.add((item["path"], item["blob"], symbol))
    return next(iter(hits)) if len(hits) == 1 else None


def excerpt_span(excerpt):
    return tuple(
        excerpt[name] for name in ("path", "blob", "start_line", "end_line", "text")
    )


def compose(
    retrieve, proof_location_matches, revision, question, clauses, scope, max_bytes, *, comparison=(),
):
    """Emit evidence only after all independent clauses pass their own gates."""
    identity = dict(
        repo=revision.repo,
        sha=revision.sha,
        scope=scope,
        server_version=__version__,
        source_mode="committed_snapshot",
    )
    intents = [intent(clause) for clause in clauses]
    proof_count = intents.count("proof")
    requires_proof = intent(question) == "proof" or proof_count > 0
    route = "strict_relationship" if requires_proof else "compound_source"

    def empty(status, reason):
        return dict(
            **identity,
            retrieval_route=route,
            status=status,
            reason=reason,
            excerpts=[],
            link=None,
        )

    if len(clauses) > 3 or not all(clauses):
        return empty(
            "insufficient_evidence",
            "A compound request requires two or three explicit clauses.",
        )
    if proof_count > 1 or (requires_proof and not proof_count):
        return empty(
            "insufficient_evidence",
            "A compound request must independently express at most one proof clause.",
        )

    proof = None
    excerpts = {}
    comparison_bindings = set()
    for ordinal, (clause, clause_intent) in enumerate(
        zip(clauses, intents, strict=True), 1
    ):
        if ordinal > 1 and _DEPENDENT_COMMAND.match(clause):
            return empty(
                "insufficient_evidence",
                f"Clause {ordinal} does not name its own subject.",
            )
        result = retrieve(revision, clause, scope, max_bytes)
        if result["status"] == "budget_exceeded":
            return empty(
                "budget_exceeded",
                f"Required evidence for clause {ordinal} exceeds max_bytes.",
            )
        if not result["excerpts"] or any(
            result.get(key) != value for key, value in identity.items()
        ):
            return empty(
                "insufficient_evidence", f"No eligible evidence for clause {ordinal}."
            )
        if clause_intent == "proof":
            witness = result.get("behavior_proof")
            if (
                result["status"] != "supported_relationship"
                or not witness
                or not proof_location_matches(revision, scope, clause, witness)
            ):
                return empty(
                    "insufficient_evidence", f"No verified proof for clause {ordinal}."
                )
            proof = result
            continue
        if (
            result["status"] not in {"source_evidence", "definition"}
            or result.get("behavior_proof")
            or result.get("test_relationship_verified")
            or result.get("runtime_verified")
        ):
            return empty(
                "insufficient_evidence", f"No eligible source for clause {ordinal}."
            )
        if comparison:
            binding = comparison_binding(comparison[ordinal - 1], result["excerpts"])
            if binding is None or binding in comparison_bindings:
                return empty("insufficient_evidence",
                             f"No distinct committed definition identifies comparison side {ordinal}.")
            comparison_bindings.add(binding)
        for excerpt in result["excerpts"]:
            key = (excerpt["role"], excerpt_span(excerpt))
            excerpts.setdefault(key, excerpt)

    if proof:
        cited = list(proof["excerpts"])
        proof_keys = {excerpt_span(hit) for hit in cited}
        for hit in excerpts.values():
            if excerpt_span(hit) not in proof_keys:
                cited.append(
                    {**hit, "role": "source_context", "source_role": hit["role"]}
                )
        result = dict(
            proof,
            reason=" ".join(
                filter(
                    None,
                    (
                        proof.get("reason"),
                        "Source-context passages answer independent clauses.",
                    ),
                )
            ),
            excerpts=cited,
            proof_excerpt_count=len(proof["excerpts"]),
        )
    else:
        result = dict(
            **identity,
            retrieval_route=route,
            status="source_evidence",
            link=None,
            reason="Committed source for each explicit request clause.",
            runtime_verified=False,
            test_relationship_verified=False,
            coverage_complete=False,
            excerpts=list(excerpts.values()),
        )
    if result_size(result) <= max_bytes:
        return result
    return empty(
        "budget_exceeded", "Combined evidence for all clauses exceeds max_bytes."
    )
