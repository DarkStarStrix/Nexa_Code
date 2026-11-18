"""Bounded retrieval routes. Every result is a candidate at the selected snapshot."""

import re
from .helper_candidates import helper_candidates, parameterized_candidates
from .owner_candidates import owner_guard_candidates
from .native_candidates import native_candidates, direct_rust_candidates
from .mutation_candidates import mutation_candidates, reported_diagnostics
from .pairing import tokens
from .receivers import receiver_assertion, FAILURE_QUERY
from .block_candidates import selected_block
from .state_candidates import state_candidates



def named_owner_matches(sources, query, rows):
    names = {name.lower().replace(" ", "_") for name in re.findall(
        r"\b[A-Z][a-zA-Z0-9]+(?: [A-Z][a-zA-Z0-9]+)+\b|\b[a-zA-Z][a-zA-Z0-9]*_[a-zA-Z0-9_]+\b", query)}
    owners = set()
    for name in names:
        if sources.db.execute("""SELECT 1 FROM variants v JOIN members m ON m.variant=v.id
            WHERE m.snapshot=? AND substr(v.path,1,length(?))=?
            AND instr('/' || lower(CAST(v.path AS TEXT)), '/' || ? || '/') > 0 LIMIT 1""",
            (*sources.params, name)).fetchone():
            owners.add(name)
    return not owners or any(owners & set(row[0].decode().lower().split('/')) for row in rows)


def independent_route(sources, query, match, lookup):
    direct = direct_rust_candidates(sources, query, match, lookup)
    if direct:
        return direct, "A literal Rust assertion and same-directory function guard are candidate evidence. Macro expansion, module resolution and execution are unverified."
    if re.search(r"\b(?:compare\w*|reference|parity)\b", query, re.I):
        tests = lookup(f'path : tests AND body : "getattr" AND ({match})', 6)
        candidate = parameterized_candidates(sources, tests, query)
        if candidate and named_owner_matches(sources, query, candidate):
            return candidate, "The parameterized test names candidate methods on its imported class. The selected method supplies a matching source operation; runtime dispatch is unverified."
    if "symlink" in tokens(query):
        tests = lookup(f'path : tests AND body : "symlink to" AND ({match})', 6)
        candidate = helper_candidates(sources, tests, tokens(query))
        if candidate:
            return candidate, "The selected test creates a symlink and checks a called method's result; a helper supplies the candidate exclusion. Runtime dispatch is unverified."
    rows = state_candidates(sources, query, match, lookup)
    if rows:
        return (
            rows,
            "The state assertion and a diagnostic in a package used by its test are candidates. Runtime causality is unverified.",
        )
    rows = (owner_guard_candidates(sources, query, lambda q: lookup(q, 6))
            if FAILURE_QUERY.search(query) or re.search(r"\b(?:never|without)\b", query, re.I) else None)
    if rows:
        return (
            rows,
            "A test of the named package calls an entry point that imports the candidate guard. Runtime dispatch is unverified.",
        )
    if re.search(
        r"\bempty\b|\b(?:zero|no)\s+(?:requested\s+)?(?:keys|entries|items|molecules|elements|rows)\b",
        query,
        re.I,
    ):
        tests = lookup(f'path : tests AND body : ("pytest raises" AND empty) AND ({match})', 5)
        found = receiver_assertion(sources, tests, tokens(query) | {"empty"})
        if found and "empty" in tokens(found[2]["message"]):
            return (
                list(found[:2]),
                "The test expects an empty-input diagnostic emitted by this candidate method. Dispatch is unverified.",
            )
    return None, None


def shortlist_route(sources, rows, query, match, lookup):
    topic = tokens(query)
    if FAILURE_QUERY.search(query):
        result = selected_block(sources, rows[:6], topic)
        if result:
            return result, "The leading test expects the candidate source diagnostic for the stated input. Runtime dispatch is unverified."
    if topic & {"rust", "native", "pyo3"}:
        result = native_candidates(sources, rows, topic, lambda q: lookup(q, 5))
        if result:
            return (
                result,
                "Candidate excerpts match a Python test, PyO3 registration and Rust helper. Runtime execution is unverified.",
            )
    result = helper_candidates(sources, rows[:1], topic)
    if result:
        return (
            result,
            "An imported helper contains a conditional exit matching a test operation. Runtime dispatch is unverified.",
        )
    result = mutation_candidates(sources, rows, query, match, lambda q: lookup(q, 8))
    if result:
        return (
            result,
            "The test changes a fixture before an expected exception. The candidate method emits a matching diagnostic; runtime causality is unverified.",
        )
    result = reported_diagnostics(sources, rows, query, match, lambda q: lookup(q, 8))
    if result:
        return (
            result,
            "A test checks a diagnostic emitted by its imported function. The excerpts are candidates.",
        )
    result = parameterized_candidates(sources, rows, query)
    if result:
        return (
            result,
            "The test names this method in its parameterized lookup. The observed runtime method is unverified.",
        )
    return None, None
