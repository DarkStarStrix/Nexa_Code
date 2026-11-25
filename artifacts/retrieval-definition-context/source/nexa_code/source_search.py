"""General local source retrieval: lexical discovery, AST context, operation filtering.

This is a source search result, never a behavioral or test proof. No repository
paths, question templates, payload keys or application-specific state layouts
participate in selection. Evidence always comes from policy-eligible Git blobs.
"""

import ast
import copy
import json
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
from functools import lru_cache
from heapq import nsmallest
from itertools import permutations, product, zip_longest
import os
from pathlib import PurePosixPath
import re

from ._version import __version__
from .callback_source import callback_group, callback_request, operator_callback_group, operator_callback_request
from .conversion_source import (
    SERIALIZATION_DESCRIPTORS, conversion_request, mapping_serialization_request, receiver_text_method,
    receiver_text_request, returns_conversion, returns_serialized_mapping,
)
from .selector_source import selector_request, shared_selector
from .owner_effects import owner_validation_group, owner_validation_request
from .sequence_comparison import batch_remainder_request, batch_remainder_span
from .staged_requirements import complete_owner_group, potential_witnesses
from .source_behavior import (
    asks_missing_key_response, missing_key_response, satisfies_source_obligations, source_obligations,
)
from .requirement_plan import compile_plan, score_plan
from .branch_witness import branch_request, guarded_collection_write, input_contrast_group, input_contrast_request
from .collection_witness import cardinality_request, collection_cardinality, statements
from .configuration_guard import configuration_guard_group, configuration_guard_request
from .scope_guard import scope_guard_group, scope_guard_request
from .response_stages import response_stages_group, response_stages_request
from .blob_validation import blob_validation_group, blob_validation_request
from .sql_policy_source import bound_sql_policy, sqlite_policy_request
from .grid_evidence import bound_grid_count, grid_count_request
from .evidence import result_size
from .exception_source import exception_outcome, exception_subject, same_outcome
from .extract import code_text, direct_definitions, module_name, source_links, statement_feature, window_statements, words
from .index import SOURCE_FACTS_TABLE
from .native_candidates import native_candidates
from .obligations import (
    receiver_field,
    appends_json_lines, bounded_field_validator, buffers_decoded_records, callable_threshold_request, compares_set_members, descriptor_sync_scope,
    existing_key_replacement, independent_prefix_request, member_set_comparison, physical_jsonl_lines_request,
    post_copy_digest_request, reports_physical_jsonl_lines,
    rejects_dangling_reference, rejects_independent_prefix, rejects_numeric_bound, rejects_owned_field,
    producer_requirements, returned_constructor_method_inputs, returns_constructed_type,
    satisfies_source_actions, satisfies_source_data, source_action_requirements, source_data_requirements,
    streams_file_digest, syncs_file_and_parent, unbuffered_json_lines_request, validator_bound_request, verifies_copied_digest, verifies_signature, writes_existing_key,
)
from .elapsed_option import elapsed_option_group, elapsed_option_request
from .guarded_removal import guarded_removal, liveness_removal_request
from .flow_context import directional_group, directional_request
from .literal_context import helper_initializers
from .partition_source import partition_group, partition_request
from .registry_origin import registry_origin_group, registry_origin_request
from .type_context import type_context_group, type_context_request
from .prepared_source import PreparedQuery as Query
from .return_context import (
    returned_value_group, returned_value_request, scoped_return_group, scoped_return_request,
)
from .state_comparison import (
    state_comparison_request, state_comparison_source, state_reset_group, state_reset_request,
)
from .test_source_scenarios import (
    equal_size_mismatch_group, equal_size_mismatch_request, failed_trial_group, failed_trial_request,
    prefix_scenario_group, prefix_scenario_request,
    repeats_counted_action, scenario_group, scenario_request, stated_test_count,
)
from .keyed_comparison import keyed_comparison_group, keyed_comparison_request
from .navigation import FUNCTION, Stop, factory_delegate, target_for_call
from .pairing import Sources, bindings, dotted, local_nodes
from .retrieval import (
    MEMBERS, SCOPE, call_candidate_paths, find_symbol_at, find_symbols_at, is_test_path, linked_definitions, python_source_predicate,
    ranked_candidates, requested_file, revision_snapshot, selective_match,
)
from .receivers import assigned_value, replaced_method, replaced_methods
from .reference_source import (
    calendar_reset_group, calendar_reset_request, constructor_validation_group, cursor_transition_group, cursor_transition_request,
    cursor_iterator_group, cursor_iterator_request, daily_deduplication_group, daily_deduplication_request,
    diagnostic_representation_group, diagnostic_representation_request,
    eligibility_schema_group, eligibility_schema_request, enum_consumer_group, environment_dispatch_group,
    existing_source_priority, field_origin_group, field_origin_request, fresh_identity_request, json_codec_group, literal_fallback, preserves_copy_identity,
    record_projection_group,
    record_projection_request, registered_counter_group, registered_counter_request, source_priority_request,
    local_helper_group, local_instance_method, named_call_site, ordered_update, required_key_predicate, returns_for_single_input,
    progress_group, progress_request, returns_missing_field_default, state_field_change, state_field_conflict,
    state_groups, type_uses,
)
from .source_operations import ALIASES, OPERATIONS, contains_guarded_raise, operation_words
from .query_intent import (
    identifiers as query_identifiers,
    operation_prose,
    strong_identifier,
    intent,
    structural_operations,
    symbol_clause,
    split_trailing_purpose,
)

STOP = set(
    "alongside together source including locate test tests assertion assertions both a an the and or of to in on at by for from with without as is are was were be been being do does did how what where which why when if then than rather instead it its this that these those me you your our their can could would should will into through during before after code codebase repository repo function functions routine routines operation operations method methods class classes defined definition definitions located find show tell explain describe work works happens get gets set sets used uses use using requested required only".split()
)
STOP.update(("whose", "belong", "belongs"))
# Descriptive syntax is retained in source, but not treated as a topic identifier.
DESCRIPTORS = {
    "missing",
    "incompatible",
    "compatible",
    "corrupt",
    "invalid",
    "unavailable",
    "unsupported",
    "failure",
    "error",
    "atomic",
    "atomically",
    "state",
    "states",
    "file",
    "files",
    "content",
    "contents",
    "current",
    "saved",
    "same",
    "different",
    "derive",
    "derives",
    "derive",
    "applied",
    "apply",
    "applies",
    "handled",
    "handling",
    "implementation",
    "dictionary",
    "directory",
    "path",
    "value",
    "values",
}


# Apply the same morphology to query grammar and query text. Otherwise a
# discarded word such as 'including' leaves its generated 'includ' variant as
# a nonexistent mandatory subject in small repositories.
STOP = {token for word in STOP for token in words(word)}
DESCRIPTORS = {token for word in DESCRIPTORS for token in words(word)}


def persistence_subtypes(tokens):
    return {
        "restore" if token.startswith(("restor", "resum", "recover")) else "save"
        for token in tokens
        if token.startswith(("restor", "resum", "recover", "sav", "persist", "serializ"))
    }


@lru_cache(maxsize=4096)
def title_component_features(component):
    return frozenset(words(component)), frozenset(operation_words(component))


@lru_cache(maxsize=16384)
def title_name_features(name):
    # Dots are token boundaries. Reuse repeated owner and member names
    # without changing the full title's tokens or the leaf's operation set.
    *owners, leaf = name.split(".")
    terms, operations = title_component_features(leaf)
    if owners:
        terms = terms.union(*(title_component_features(owner)[0] for owner in owners))
    return terms, operations


@lru_cache(maxsize=4096)
def title_path_features(raw_path):
    path = os.fsdecode(raw_path)
    return frozenset(words(path)), bool({"scripts", "projects", "examples", "benchmarks"}.intersection(path.split("/")))


_REQUEST_PREAMBLE = re.compile(r"^\s*(?:i|we)\s+(?:need|want|would like)\s+", re.I)
_EXCLUSION = re.compile(r"\b(?:rather than|instead of|but not|not|without|excluding)\b", re.I)

_LEADING_PREMISE = re.compile(
    r"^\s*(?:on|under|if|when|unless|with)\b[^,;?!\r\n]+,\s*"
    r"(?=(?:what|where|which|why|how|can|could|does|do|will|would|is|are|show|find|locate|trace|cite)\b)",
    re.I,
)


def split_operation_exclusions(question):
    """Keep negation inside a leading premise separate from the requested actions."""
    premise = _LEADING_PREMISE.match(question)
    start = premise.end() if premise and _EXCLUSION.search(premise[0]) else 0
    exclusion = _EXCLUSION.search(question, start)
    if exclusion is None:
        return question, "", start
    return question[:exclusion.start()], question[exclusion.end():], start


def request(question):
    question = _REQUEST_PREAMBLE.sub("", question, count=1)
    positive, negative, premise_end = split_operation_exclusions(question)
    operations = operation_words(operation_prose(positive[premise_end:]))
    excluded = operation_words(operation_prose(negative))
    topics = set(words(positive)) - STOP - DESCRIPTORS - set(ALIASES) - set(OPERATIONS)
    # Canonicalize operation inflections after tokenization as well.
    topics = {w for w in topics if not operation_words(w)}
    identifiers = query_identifiers(positive)
    return operations - excluded, excluded, topics, identifiers


def clause_operations(clause):
    prose = operation_prose(clause)
    operations = operation_words(prose)
    # Bind the action noun to an explicit subject without broadening the
    # global candidate pool for prose-only test discovery.
    if re.search(r"\bcomputations?\b", prose, re.I):
        operations.add("compute")
    return operations


_CLAUSE_QUOTE = r'(?P<literal>`[^`]*`|"[^"]*")'
_REFERENTIAL = re.compile(r"\breferential\s+integrity\b", re.I)
_REFERENTIAL_TERMS = {"referential", "integrity"}
_CLAUSE_JOIN = r';|\b(?:as well as|along with|alongside|plus|and|also)\b'
_PARALLEL_JOIN = re.compile(rf"{_CLAUSE_QUOTE}|(?P<join>{_CLAUSE_JOIN})", re.I)
_PARALLEL_LIST_JOIN = re.compile(rf"{_CLAUSE_QUOTE}|(?P<join>,(?:\s+and\b)?|{_CLAUSE_JOIN})", re.I)
_CONSTRUCTION = re.compile(r"\b(?:creat(?:e[sd]?|ing)|construct(?:s|ed|ing)?|builds?|returns?)\b", re.I)


def source_parts(question, *, include_commas=False):
    requested, _ = split_trailing_purpose(question)
    parts = []
    start = 0
    separator = _PARALLEL_LIST_JOIN if include_commas else _PARALLEL_JOIN
    for match in separator.finditer(requested):
        if match["join"]:
            parts.append(requested[start:match.start()])
            start = match.end()
    parts.append(requested[start:])
    return parts


def source_clauses(question, *, include_commas=False, parts=None):
    """Separate parallel request language from the evidence it can require."""
    if parts is None:
        parts = source_parts(question, include_commas=include_commas)
    if len(parts) < 2:
        return []
    clauses = []
    for part in parts:
        _, _, topics, identifiers = request(part)
        ops = clause_operations(part)
        if _REFERENTIAL.search(operation_prose(part)):
            ops.update(("validate", "referential_integrity"))
            topics -= _REFERENTIAL_TERMS
        explicit = {name for name in identifiers if strong_identifier(name, part)}
        subjects = {word for name in explicit for word in words(name)}
        topics -= subjects | {"computation", "computations"}
        clauses.append((ops, topics, explicit))
    return clauses



_INDEPENDENT_JOIN = re.compile(rf"{_CLAUSE_QUOTE}|(?P<join>,?\s+and\s+(?=(?:where|what|which|how)\s+))", re.I)
_BRANCH_CONTRAST = re.compile(
    r"\b(?:distinguish(?:es|ing)?|differentiates?|separates?)\s+"
    r"[`\"]?(?P<case>[\w.-]+)[`\"]?\s+from\s+(?:the\s+)?(?:other\b|(?:all\s+)?alternatives\b)", re.I,
)
_DIRECT_REJECTION = re.compile(r"\b(?:reject(?:s|ed|ing)?|refus(?:e[sd]?|ing))\b", re.I)


@dataclass(frozen=True)
class IndependentRequirement:
    topics: frozenset[str]
    operations: frozenset[str]
    rejection: bool
    branch_case: str | None


def independent_requirements(question):
    """Plan independent requests whose evidence can be judged locally."""
    starts = [m for m in _INDEPENDENT_JOIN.finditer(question) if m['join']]
    if not 1 <= len(starts) <= 3:
        return ()
    parts = []
    first = 0
    for join in starts:
        parts.append(question[first:join.start()])
        first = join.end()
    parts.append(question[first:])
    requirements = []
    for part in parts:
        contrast = _BRANCH_CONTRAST.search(part)
        if contrast:
            topics = request(part[:contrast.start()])[2]
            if not topics:
                return ()
            requirements.append(IndependentRequirement(frozenset(topics), frozenset(), False,
                                                       contrast['case'].lower()))
            continue
        ops, _, topics, names = request(part)
        if names or not topics or not ops:
            return ()
        rejection = 'validate' in ops and bool(_DIRECT_REJECTION.search(part))
        if rejection:
            # Retain a condition that was classified as an operation or descriptor.
            topics = set(words(_DIRECT_REJECTION.sub('', part))) - STOP
            ops = {'validate'}
            if not topics:
                return ()
        requirements.append(IndependentRequirement(frozenset(topics), frozenset(ops), rejection, None))
    return tuple(requirements) if any(r.branch_case for r in requirements) else ()


def branch_witness(node, case):
    """Recognize two distinct returned outcomes around a literal comparison."""
    for i, stmt in enumerate(node.body):
        if isinstance(stmt, (ast.Return, ast.Raise)):
            break
        if not isinstance(stmt, ast.If) or not isinstance(test := stmt.test, ast.Compare):
            continue
        if (len(test.ops) != 1 or not isinstance(test.ops[0], (ast.Eq, ast.NotEq))
                or not isinstance(test.left, (ast.Name, ast.Attribute))
                or not isinstance(label := test.comparators[0], ast.Constant)
                or not isinstance(label.value, str) or label.value.lower() != case):
            continue
        alternative = stmt.orelse or node.body[i + 1:]
        if (isinstance(stmt.body[0], ast.Return) and alternative and isinstance(alternative[0], ast.Return)
                and ast.dump(stmt.body[0]) != ast.dump(alternative[0])):
            return True
    return False


def requirement_witness(source, node, name, requirement):
    """Match the subject and operation within one committed definition."""
    named = title_name_features(name)[0]
    if requirement.branch_case is not None:
        return requirement.topics <= named and branch_witness(node, requirement.branch_case)
    if requirement.rejection:
        for stmt in node.body:
            if isinstance(stmt, (ast.Return, ast.Raise)):
                break
            if not (isinstance(stmt, ast.If) and not isinstance(stmt.test, ast.Constant)
                    and isinstance(stmt.body[0], ast.Raise)):
                continue
            predicate = set(syntax_terms(stmt.test))
            if (isinstance(test := stmt.test, ast.UnaryOp) and isinstance(test.op, ast.Not)
                    and isinstance(test.operand, (ast.Name, ast.Attribute))):
                predicate.update(prefix + term for term in words(dotted(test.operand).rsplit('.', 1)[-1])
                                 for prefix in ('un', 'in'))
            if requirement.topics & predicate and requirement.topics <= named | predicate:
                return True
        return False
    clause = (requirement.operations, requirement.topics, set())
    return bool(executable_clause_coverage((clause,), source, node, name, operation_words(node.name)))


def independent_source(query, requirements, fields):
    """Discover and verify each requirement against the same committed snapshot."""
    pools = []
    with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
        for requirement in requirements:
            column = "name" if requirement.branch_case is not None else "{name body}"
            terms = " AND ".join(f'"{term}"' for term in sorted(requirement.topics))
            pools.append(ranked_candidates(db, params, f"{column} : ({terms})", 16,
                                           role="implementation", unique_symbols=True, include_body=False))
    query.locate(*(os.fsdecode(row[0]) for rows in pools for row in rows))
    choices = [dict() for _ in requirements]
    for i, rows in enumerate(pools):
        for path, blob, _, name, first, last, _ in rows:
            source = query.load(os.fsdecode(path))
            if not source or source.tree is None or source.entry.oid != blob:
                continue
            defs = definitions(source.tree)
            node = defs.get(name)
            if not isinstance(node, FUNCTION) or not first <= node.end_lineno or not node.lineno <= last:
                continue
            owner_name, _, _ = name.rpartition('.')
            owner = defs.get(owner_name) if owner_name else source.tree
            if (not isinstance(owner, (ast.Module, ast.ClassDef)) or node not in owner.body
                    or node.name not in bindings(owner, source.path)[1]
                    or (owner_name and (owner not in source.tree.body or owner.name not in bindings(source.tree, source.path)[1]
                                       or replaced_method(source.tree, node.name, float('inf'), owner_name)))):
                continue
            if requirement_witness(source, node, name, requirements[i]):
                choices[i][path, name] = (name, source, node)
    all_clauses = set(range(1, len(requirements) + 1))
    unresolved = all_clauses.copy()
    cited = set()

    def finish(missing):
        reason = ('Committed implementation context for the requested clauses.' if cited
                  else 'No unique committed clause matches.')
        if missing:
            reason += ' Unresolved clause numbers: ' + ', '.join(map(str, sorted(missing))) + '.'
        return query.finish('source_evidence' if cited else 'insufficient_evidence', reason, **fields)

    for i, matches in enumerate(choices, 1):
        if len(matches) != 1:
            continue
        key, group = next(iter(matches.items()))
        if key not in cited:
            add_bound_source(query, group, 'implementation', include_decorators=True)
            cited.add(key)
            # A later missing clause must still fit in the response metadata.
            if finish(all_clauses)['status'] == 'budget_exceeded':
                cited.remove(key)
                query.excerpts.pop()
                continue
        unresolved.remove(i)
    if not cited and any(len(matches) == 1 for matches in choices):
        return query.finish('budget_exceeded', 'Verified clause context exceeded the response limit.', **fields)
    return finish(unresolved)


_OPERATION_MODIFIER = re.compile(
    r'\b(?:saved|stored|persisted|serialized|verified|verification|validation)\s+(?!(?:of|against|for)\b)(?=[\w-]+)', re.I,
)


def prose_requirement(part):
    prose = _OPERATION_MODIFIER.sub('', part)
    ops, _, terms, _ = request(prose)
    return ops, terms


def publishes_written_path(node):
    """Recognize a direct rename of the path that received the data."""
    written = set()
    for stmt in node.body:
        if isinstance(stmt, (ast.Return, ast.Raise)):
            break
        if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
            continue
        fn = stmt.value.func
        if not isinstance(fn, ast.Attribute) or not (path := dotted(fn.value)):
            continue
        if fn.attr in {"write_text", "write_bytes"}:
            written.add(path)
        if fn.attr in {"replace", "rename"} and path in written and len(stmt.value.args) == 1:
            return True
    return False


def requirement_scores(requirements, title, executable, body, observed, declared):
    """Score each requested part from the committed definition, without path-only matches."""
    result = {}
    for index, (ops, terms) in enumerate(requirements):
        if not ops <= observed:
            continue
        if any(op in ops and opposite in declared and op not in declared
               for op, opposite in (('load', 'save'), ('save', 'load'))):
            continue
        matches = terms & (title | body)
        if len(matches) >= min(2, len(terms)) and matches:
            result[index] = len(matches) + 3 * len(terms & title) + 2 * len(terms & executable)
    return result


def clause_posting_rows(db, params, plan, known):
    """Nominate verified candidates from bounded same-span term conjunctions."""
    lanes = []
    for _, terms in plan:
        anchors = sorted(terms & known, key=lambda term: (-len(term), term))[:6]
        if len(anchors) < 2:
            continue
        # A pair must occur in the same indexed definition or source span.
        # OR combines pairs so absent modifiers cannot veto a known pair.
        pairs = (
            f'("{left}" AND "{right}")'
            for i, left in enumerate(anchors) for right in anchors[i + 1:]
        )
        match = "{name doc body} : (" + " OR ".join(pairs) + ")"
        lanes.append(ranked_candidates(db, params, match, 4, role="implementation",
                                       unique_symbols=True, include_body=False))
    return merge_discovery(*lanes)[:12]


def append_requirement_evidence(query, result, limit):
    """Add independently matched definitions without displacing selected evidence."""
    if result.get("status") not in {"source_evidence", "insufficient_evidence"} or not query.requirement_evidence:
        return result
    if result.get("search_intent") != "source" or result.get("link"):
        return result
    if result["status"] == "insufficient_evidence" and result.get("reason") != "No eligible source function matches the requested subject and operation.":
        return result
    structural_only = query.requirement_count > 1 and len(getattr(query, "collection_requirements", ())) == query.requirement_count
    original = [] if structural_only else result["excerpts"]
    retained = {(h["path"], h.get("symbol")) for h in original}
    additions = []
    for index in range(query.requirement_count):
        candidates = [(scores[index], key, source, node) for key, (scores, source, node) in query.requirement_evidence.items()
                      if index in scores]
        candidates.sort(key=lambda item: (-item[0], item[1]))
        if not candidates or candidates[0][0] < 4:
            continue
        score, key, source, node = candidates[0]
        if len(candidates) > 1 and score < candidates[1][0] + 2:
            continue
        if key in retained:
            continue
        if len(original) + len(additions) >= 6:
            break
        name = key[1]
        first = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
        hit = source.cite(first, "implementation", node.end_lineno)
        hit.update(anchor_line=node.lineno, symbol=name, context_truncated=False)
        trial = dict(result, status="source_evidence", excerpts=[*original, *additions, hit],
                     reason="Committed source passages, including independently matched request parts.")
        if result_size(trial) <= limit:
            additions.append(hit)
            retained.add(key)
    if additions:
        reason = "Committed source passages, including independently matched request parts."
        if structural_only:
            covered = set().union(*(query.requirement_evidence[key][0] for key in retained))
            missing = [str(i + 1) for i in range(query.requirement_count) if i not in covered]
            if missing:
                reason = "Committed source verified for some parts. Unresolved request parts: " + ", ".join(missing) + "."
        return dict(result, status="source_evidence", excerpts=[*original, *additions], reason=reason)
    return result


def context_call_direction(anchor, source, neighbors):
    """Resolve direct calls between a cited anchor and eligible graph neighbors."""
    def targets(src, name):
        return {(binding, target) for _, kind, binding, target in source_links(src.tree, only=name)
                if kind == "call"}

    def references(calls, caller_path, callee):
        path, name = callee
        return (path == caller_path and ("", name) in calls
                or ("absolute", module_name(path) + "." + name) in calls)

    calls = targets(source, anchor[1])
    directions = {}
    for key, neighbor_source in neighbors.items():
        if references(calls, anchor[0], key):
            directions[key] = "called_by_anchor"
        elif references(targets(neighbor_source, key[1]), key[0], anchor):
            directions[key] = "calls_anchor"
    return directions


_DUPLICATE_GUARD_TERMS = {"duplicate", "guard"}
_OWNER_COMPARISON_MARKERS = {"separate", "independent", "distinct"}


def duplicate_guard_subjects(clauses):
    """Bind parallel requests for duplicate guards to distinct owners."""
    if not 2 <= len(clauses) <= 4:
        return ()
    if any(ops or names or not _DUPLICATE_GUARD_TERMS <= terms for ops, terms, names in clauses):
        return ()
    subjects = tuple(terms - _DUPLICATE_GUARD_TERMS - _OWNER_COMPARISON_MARKERS
                     for _, terms, _ in clauses)
    if any(not subject or any(subject <= other for j, other in enumerate(subjects) if j != i)
           for i, subject in enumerate(subjects)):
        return ()
    return subjects


def duplicate_insertion_container(node):
    """Require a membership rejection before writing that key to that container."""
    for guard, write in zip(node.body, node.body[1:]):
        if (not isinstance(guard, ast.If) or guard.orelse
                or not isinstance(guard.body[0], ast.Raise)
                or not isinstance(test := guard.test, ast.Compare)
                or len(test.ops) != 1 or not isinstance(test.ops[0], ast.In)
                or not isinstance(write, ast.Assign)):
            continue
        if any(isinstance(target, ast.Subscript)
               and ast.dump(target.value) == ast.dump(test.comparators[0])
               and ast.dump(target.slice) == ast.dump(test.left) for target in write.targets):
            return test.comparators[0]
    return None


def guards_duplicate_insertion(node):
    return duplicate_insertion_container(node) is not None


def guarded_owner_range(source, owner, guard):
    """Bound surrounding context to methods using the guarded storage."""
    return keyed_owner_range(source, owner, guard, duplicate_insertion_container(guard))


def keyed_owner_range(source, owner, guard, container):
    parameters = guard.args.posonlyargs + guard.args.args
    if (not parameters or not isinstance(container, ast.Attribute)
            or dotted(container.value) != parameters[0].arg
            or parameters[0].arg not in bindings(guard, source.path)[1]):
        return None
    start = min([owner.lineno, *(d.lineno for d in owner.decorator_list)])
    if owner.end_lineno - start > 32:
        return None
    for member in owner.body:
        if (isinstance(member, ast.Expr) and isinstance(member.value, ast.Constant)
                and isinstance(member.value.value, str)):
            continue
        if not isinstance(member, FUNCTION) or member.decorator_list:
            return None
        args = member.args.posonlyargs + member.args.args
        if not args or args[0].arg not in bindings(member, source.path)[1]:
            return None
        if container.attr not in receiver_fields(member):
            return None
    return start, owner.end_lineno



_KEYED_MUTATION = re.compile(
    r"\b(?P<operation>register|insert|add|put|set)\s+(?:an?\s+|the\s+)?"
    r"(?:existing|duplicate|already[- ](?:registered|present))\s+(?:name|key|entry)\s+"
    r"(?:in|into|within)\s+(?:the\s+)?(?P<owner>[^,;?.]+),\s*"
    r"(?P<outcome>[^;?.]+)[?.]?\s*$", re.I,
)
_KEY_COLLISION = re.compile(r"\b(?:reject\w*|replac\w*|overwrit\w*|rais\w*|error)\b", re.I)


def keyed_mutation_request(question):
    """Bind an operation and its collision behavior to a named registry scope."""
    match = _KEYED_MUTATION.search(question)
    if not match or not _KEY_COLLISION.search(match["outcome"]):
        return None
    scope = set(words(match["owner"])) - STOP
    roles = scope & {"registry", "catalog", "map", "table", "store"}
    return (match["operation"].lower(), scope, roles) if roles and scope - roles else None


def keyed_write_storage(source, owner, method):
    params = method.args.posonlyargs + method.args.args
    if len(params) < 3 or method.decorator_list:
        return None
    receiver, key, value = (arg.arg for arg in params[:3])
    if not {receiver, key, value} <= bindings(method, source.path)[1]:
        return None
    body = method.body[int(ast.get_docstring(method) is not None):]
    if len(body) == 2:
        guarded = duplicate_insertion_container(method)
        if guarded is None:
            return None
    elif len(body) != 1:
        return None
    write = body[-1]
    if (not isinstance(write, ast.Assign) or len(write.targets) != 1
            or not isinstance(target := write.targets[0], ast.Subscript)
            or dotted(target.slice) != key or dotted(write.value) != value):
        return None
    field = receiver_field(target.value, receiver)
    if not field:
        return None
    initializer = next((node for node in owner.body if isinstance(node, ast.FunctionDef)
                        and node.name == "__init__" and not node.decorator_list), None)
    if not initializer or not (args := initializer.args.posonlyargs + initializer.args.args):
        return None
    _, members, class_names = bindings(owner, source.path)
    if (initializer.name not in members or args[0].arg not in bindings(initializer, source.path)[1]
            or class_names & {field, "__getattribute__", "__getattr__", "__setattr__"}):
        return None
    if sum(
        isinstance(item, ast.Attribute) and isinstance(item.ctx, (ast.Store, ast.Del))
        and receiver_field(item, arguments[0].arg) == field
        for member in owner.body if isinstance(member, FUNCTION)
        if (arguments := member.args.posonlyargs + member.args.args)
        for item in local_nodes(member)
    ) != 1:
        return None
    bindings_for_field = [
        stmt for stmt in initializer.body
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
            and receiver_field(stmt.targets[0], args[0].arg) == field)
        or (isinstance(stmt, ast.AnnAssign) and receiver_field(stmt.target, args[0].arg) == field)
    ]
    if len(bindings_for_field) != 1:
        return None
    initial = bindings_for_field[0].value
    if not isinstance(initial, ast.Dict):
        if (not isinstance(initial, ast.Call) or dotted(initial.func) != "dict"
                or "dict" in bindings(source.tree, source.path)[2] | bindings(initializer, source.path)[2]):
            return None
    return target.value


def scoped_keyed_mutation(query, plan):
    operation, scope_terms, roles = plan
    hits = find_symbol_at(query.rev, operation, scope=query.scope, limit=48)
    if hits["truncated"]:
        return None
    candidates = [
        (hit, set(words(hit["qualified_name"])))
        for hit in hits["matches"] if not is_test_path(os.fsencode(hit["path"]))
    ]
    seen_terms = set().union(*(terms for _, terms in candidates))
    # Historical descriptors may help when the index names them. They are not
    # required words inside the implementation when a concrete scope binds it.
    required = scope_terms - ({"legacy", "old", "original", "modern", "new"} - seen_terms)
    if not required - roles:
        return None
    matches = [hit for hit, terms in candidates if required <= terms]
    if len(matches) != 1 or not (entry := indexed_callable(query, matches[0])):
        return None
    name, source, method = entry
    owner = definitions(source.tree).get(name.rpartition(".")[0])
    if (not isinstance(owner, ast.ClassDef) or owner not in source.tree.body or method not in owner.body
            or owner.bases or owner.keywords or owner.decorator_list
            or owner.name not in bindings(source.tree, source.path)[1]
            or method.name not in bindings(owner, source.path)[1]
            or replaced_method(source.tree, method.name, float("inf"), owner.name)):
        return None
    storage = keyed_write_storage(source, owner, method)
    return (name, source, owner, method, storage) if storage is not None else None

def select_duplicate_guards(query, ranked, subjects, fields):
    """Select one verified method per owner obligation, in request order."""
    choices = [[] for _ in subjects]
    for (path, name), (_, source, node, _, _) in ranked:
        if is_test_path(os.fsencode(path)) or not isinstance(node, FUNCTION):
            continue
        owner_name = name.rpartition(".")[0]
        owner = definitions(source.tree).get(owner_name)
        if not isinstance(owner, ast.ClassDef) or node not in owner.body:
            continue
        owner_terms = title_name_features(owner_name)[0] | set(words(ast.get_docstring(owner) or ""))
        matching = [i for i, subject in enumerate(subjects) if subject <= owner_terms]
        if len(matching) == 1 and guards_duplicate_insertion(node):
            choices[matching[0]].append((name, source, node, owner))

    labels = [" ".join(sorted(subject)) for subject in subjects]
    unresolved_reason = "Duplicate guard context remains unresolved for "
    budget_reason = " Some verified context exceeded the response budget."
    # Reserve enough room for the missing owners to be reported even when an
    # earlier guard consumes most of the available space.
    reserve = unresolved_reason + ", ".join(labels) + "." + budget_reason
    unresolved = []
    over_budget = False
    owner_context = []
    for label, matches in zip(labels, choices, strict=True):
        if len(matches) != 1:
            unresolved.append(label)
            continue
        name, source, node, owner = matches[0]
        owner_start = min([owner.lineno, *(decorator.lineno for decorator in owner.decorator_list)])
        method_start = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
        first = owner_start if node.end_lineno - owner_start < 24 else method_start
        query.add(source, first, "implementation", node.end_lineno)
        query.excerpts[-1].update(symbol=name, anchor_line=node.lineno, context_truncated=False)
        if query.finish("source_evidence", reserve, **fields)["status"] == "budget_exceeded":
            query.excerpts.pop()
            unresolved.append(label)
            over_budget = True
        else:
            owner_context.append((len(query.excerpts) - 1, source, owner, node))
    if unresolved:
        reason = unresolved_reason + ", ".join(unresolved) + "."
        if over_budget:
            reason += budget_reason
        status = "source_evidence" if query.excerpts else (
            "budget_exceeded" if over_budget else "insufficient_evidence"
        )
        return query.finish(status, reason, **fields)
    for index, source, owner, node in owner_context:
        span = guarded_owner_range(source, owner, node)
        if span is None:
            continue
        original = query.excerpts[index]
        query.excerpts[index] = {**original, **source.cite(span[0], "implementation", span[1])}
        if query.finish("source_evidence", reserve, **fields)["status"] == "budget_exceeded":
            query.excerpts[index] = original
    return query.finish(
        "source_evidence",
        "Committed source contains a distinct duplicate-insertion guard for each requested owner.",
        **fields,
    )


def operation_clauses(question, *, parsed=None):
    """Require independently verifiable actions before claiming clause coverage."""
    clauses = source_clauses(question) if parsed is None else parsed
    return clauses if all(ops and (topics or explicit) for ops, topics, explicit in clauses) else []


_NAVIGATION_NOUNS = {
    "acquisition": "acquire", "accumulation": "accumulate", "construction": "construct",
    "registration": "register", "replacement": "replace", "readiness": "ready",
}



def exact_acronym_candidates(question, ranked):
    """Identify unique admitted definitions explicitly named by a bare acronym."""
    mentions = {name.casefold() for name in re.findall(r"\b[A-Z][A-Z0-9]{2,}\b", operation_prose(question))}
    if not mentions:
        return set()
    by_leaf = {}
    for key, _ in ranked:
        leaf = key[1].rsplit(".", 1)[-1].casefold()
        if leaf in mentions:
            by_leaf.setdefault(leaf, []).append(key)
    return {keys[0] for keys in by_leaf.values() if len(keys) == 1}

def navigation_parts(question, parts):
    """Keep a directional trace's source and destination as distinct requests."""
    trace = re.fullmatch(r"\s*(?:trace|connect)\s+([^;?]+?)\s+(?:to|with)\s+([^;?]+)[?]?",
                         question, re.I)
    if trace:
        return trace.groups()
    return parts if len(parts) == 2 else ()


def navigation_terms(part):
    terms = set(words(part)) - STOP - {"trace", "connect", "compare"}
    return terms | {_NAVIGATION_NOUNS[term] for term in terms if term in _NAVIGATION_NOUNS}


def part_title_match(leaf, terms):
    return leaf and all(
        word in terms or word + ("d" if word.endswith("e") else "ed") in terms
        or word + "ing" in terms or (word.endswith("e") and word[:-1] + "ing" in terms)
        for word in leaf
    )


_SERIALIZE = re.compile(r"\bserializ(?:e[sd]?|ing|ation)\b", re.I)
_PERSIST = re.compile(r"\b(?:sav(?:e[sd]?|ing)|writ(?:e[sn]?|ing|ten)|persist\w*)\b", re.I)


def requests_serialization(prose):
    return bool(_SERIALIZE.search(prose) and not _PERSIST.search(prose))


def returns_bound_json(source, node):
    """Recognize a returned JSON result without treating file writes as encoding."""
    imports, _, _ = bindings(source.tree, source.path)
    _, _, local = bindings(node, source.path)
    for statement in node.body:
        if isinstance(statement, ast.Raise):
            return False
        if not isinstance(statement, ast.Return):
            continue
        value = statement.value
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) and value.func.attr == "encode":
            value = value.func.value
        if not isinstance(value, ast.Call):
            return False
        head, dot, rest = dotted(value.func).partition(".")
        return head in imports and head not in local and imports[head] + dot + rest == "json.dumps"
    return False


def pair_entries(query, pair, terms, operations):
    """Verify the indexed identities and each part's own executable cues."""
    entries = []
    for row, requested, wanted in zip(pair, terms, operations, strict=True):
        path, blob, _, name, first, last, _ = row
        source = query.load(os.fsdecode(path))
        if not source or source.entry.oid != blob or source.tree is None:
            return ()
        defs = definitions(source.tree)
        node = defs.get(name)
        owner_name = name.rpartition(".")[0]
        owner = defs.get(owner_name)
        if not isinstance(node, FUNCTION) or not (first <= node.end_lineno and node.lineno <= last):
            return ()
        if owner_name and (not isinstance(owner, ast.ClassDef) or node not in owner.body
                           or owner not in source.tree.body):
            return ()
        if owner is not None and (
            owner.name not in bindings(source.tree, source.path)[1]
            or node.name not in bindings(owner, source.path)[1]
            or replaced_method(source.tree, node.name, float("inf"), owner.name)
        ):
            return ()
        if owner is None and node.name not in bindings(source.tree, source.path)[1]:
            return ()
        leaf = set(words(node.name))
        executable = executable_text(source, node, include_nested=False)
        context = set(words(owner_name)) | set(words(str(source.path))) | set(words(executable))
        distinguishing = requested - leaf
        if not distinguishing & context:
            # Call summaries omit predicate operands and field accesses.
            # Match their committed AST names without consulting comments,
            # docstrings or the text of diagnostic messages.
            predicate_names = (
                dotted(item) for item in local_nodes(node) if isinstance(item, (ast.Name, ast.Attribute))
            )
            context.update(word for name_ in predicate_names for word in words(name_))
        if not distinguishing & context:
            return ()
        declared = operation_words(node.name)
        supported = declared | operation_words(executable) | structural_operations(node, local_nodes, dotted, wanted)
        if "validate" in wanted and contains_guarded_raise(node):
            supported.add("validate")
        if not wanted <= supported or (
            wanted & {"save", "load"} and not wanted & declared and declared & {"save", "load"}
        ):
            return ()
        entries.append((name, source, node, owner))
    return entries


def connected_source_pair(left, right):
    left_name, left_source, _, left_owner = left
    right_name, right_source, _, right_owner = right
    if left_source is right_source and left_owner is right_owner and left_owner is not None:
        return True
    if context_call_direction((str(left_source.path), left_name), left_source,
                              {(str(right_source.path), right_name): right_source}):
        return True
    for (_, source, _, owner), (_, base_source, _, base) in ((left, right), (right, left)):
        if owner is None or base is None or owner.decorator_list or base.decorator_list:
            continue
        imports, stable, _ = bindings(source.tree, source.path)
        if owner.name not in stable or base.name not in bindings(base_source.tree, base_source.path)[1]:
            continue
        target = module_name(str(base_source.path)) + "." + base.name
        if any(isinstance(expr, ast.Name) and imports.get(expr.id) == target for expr in owner.bases):
            return True
    return False


def bound_navigation_pair(query, rows, parts):
    """Nominate each requested part from discovery before global operation pruning."""
    terms = tuple(navigation_terms(part) for part in parts)
    operations = tuple(clause_operations(part) for part in parts)
    if any(len(requested) < 2 for requested in terms):
        return ()
    lanes = [[], []]
    for row in rows:
        if row[3].count(".") > 1:
            continue
        leaf = title_name_features(row[3].rsplit(".", 1)[-1])[0]
        matched = [i for i, requested in enumerate(terms) if part_title_match(leaf, requested)]
        if len(matched) == 1:
            lanes[matched[0]].append(row)
    pairs = []
    for left, right in product(*lanes):
        left_owner = left[3].rpartition(".")[0]
        right_owner = right[3].rpartition(".")[0]
        if left[0] == right[0] or (
            b"/" in left[0] and left[0].rpartition(b"/")[0] == right[0].rpartition(b"/")[0]
            and left_owner and right_owner
            and (set(words(left_owner)) & terms[0] or set(words(right_owner)) & terms[1])
        ):
            pairs.append((left, right))
            if len(pairs) > 8:
                return ()
    if not pairs:
        return ()
    query.prepare(os.fsdecode(row[0]) for pair in pairs for row in pair)
    verified = []
    for pair in pairs:
        if (entries := pair_entries(query, pair, terms, operations)) and connected_source_pair(*entries):
            verified.append([entry[:3] for entry in entries])
            if len(verified) > 1:
                return ()
    return verified[0] if verified else ()


def clause_matches(clauses, name, terms, supported, declared, *, predicate_terms=None):
    covered = set()
    for i, (ops, topics, identifiers) in enumerate(clauses):
        facts = predicate_terms if "validate" in ops and predicate_terms is not None else terms
        if not ops <= supported or not topics <= facts:
            continue
        if identifiers and not all(name == ident or name.endswith("." + ident)
                                   for ident in identifiers):
            continue
        if any(wanted in ops and opposite in declared and wanted not in declared
               for wanted, opposite in (("load", "save"), ("save", "load"))):
            continue
        covered.add(i)
    return covered


def executable_text(source, node, *, include_nested):
    """Reuse bounded lexical facts attached to the verified parse."""
    cached = getattr(node, "_nexa_executable_text", None)
    if cached is not None and cached[0] == include_nested:
        return cached[1]
    text = code_text(source, node, include_nested=include_nested, import_tree=source.tree)
    if len(text) <= 4096:
        node._nexa_executable_text = (include_nested, text)
    return text


def executable_facts(source, node, *, include_nested):
    """Reuse tokens derived from the committed definition's executable text."""
    text = executable_text(source, node, include_nested=include_nested)
    cached = getattr(node, "_nexa_executable_facts", None)
    if cached is not None and cached[0] == include_nested:
        return cached[1]
    facts = text, frozenset(words(text)), frozenset(operation_words(text))
    if len(text) <= 4096:
        node._nexa_executable_facts = (include_nested, facts)
    return facts


def syntax_terms(node, *, source=None):
    # Store immutable tokens for the lifetime of the verified parse. Limit
    # larger definition sets to a single entry per file.
    cached = getattr(node, "_nexa_source_terms", None)
    if cached is not None:
        return cached
    large = getattr(source, "_large_syntax_terms", None)
    if large is not None and large[0] is node:
        return large[1]
    terms = frozenset(words(ast.unparse(node)))
    if len(terms) <= 512:
        node._nexa_source_terms = terms
    elif source is not None and len(terms) <= 2048:
        source._large_syntax_terms = (node, terms)
    return terms


def literal_condition(node):
    """Recognize conditions with a surely evaluated literal prefix."""
    if isinstance(node, ast.Constant):
        return bool(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        value = literal_condition(node.operand)
        return not value if value is not None else None
    if isinstance(node, ast.BoolOp):
        short_circuit = isinstance(node.op, ast.Or)
        for operand in node.values:
            value = literal_condition(operand)
            if value is None or value == short_circuit:
                return value
        return not short_circuit
    return None


def reachable_clause_blocks(body):
    """Yield possible statements up to an unconditional control transfer."""
    for statement in statements(body):
        truth = literal_condition(statement.test) if isinstance(statement, ast.If) else None
        if truth is None:
            yield statement
            continue
        branch = statement.body if truth else statement.orelse
        for executed in reachable_clause_blocks(branch):
            yield executed
            if isinstance(executed, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                return


def executable_clause_coverage(clauses, src, node, name, declared):
    """Tie each clause's operation and subject to the same executable block."""
    covered = set()
    if any("referential_integrity" in ops for ops, _, _ in clauses):
        owner_name, _, _ = name.rpartition(".")
        owner = definitions(src.tree).get(owner_name)
        if (not isinstance(owner, ast.ClassDef) or node not in owner.body
                or node.decorator_list or node.name not in bindings(owner, src.path)[1]
                or owner.name not in bindings(src.tree, src.path)[1]):
            return covered
        params = node.args.posonlyargs + node.args.args
        if not params:
            return covered
        receiver = params[0].arg
        supported = set()
        owned = rejects_owned_field(node, receiver)
        if owned:
            supported.add("validate")
        if rejects_dangling_reference(src, node, receiver):
            supported.update(("validate", "referential_integrity"))
        owner_terms = set(words(owner.name))
        covered = clause_matches(clauses, name, owner_terms, supported, declared)
        # For a paired request, a collection-level reference guard cannot
        # substitute for the independently owned input validator.
        if "referential_integrity" in supported and not owned:
            covered = {i for i in covered if "referential_integrity" in clauses[i][0]}
        return covered
    wanted = declared.union(*(ops for ops, _, _ in clauses))
    for statement in reachable_clause_blocks(window_statements(node)):
        block = ast.Module(body=[statement], type_ignores=[])
        supported = operation_words(code_text(src, block))
        supported |= structural_operations(block, local_nodes, dotted, wanted)
        predicate_terms = None
        if "validate" in wanted and isinstance(statement, (ast.If, ast.Match)) and any(
            isinstance(child, ast.Raise) for child in local_nodes(block)
        ):
            supported.add("validate")
            if isinstance(statement, ast.If):
                predicate_terms = syntax_terms(statement.test)
        if not supported:
            continue
        terms = set(syntax_terms(statement))
        if len(declared) == 1 and declared <= supported:
            terms.update(words(node.name))
        covered.update(clause_matches(clauses, name, terms, supported, declared,
                                      predicate_terms=predicate_terms))
        if len(covered) == len(clauses):
            break
    return covered


def bound_operation_group(query, clauses, resolved):
    """Return exact named operations once every clause has a committed witness."""
    if not 2 <= len(clauses) <= 4 or any(len(names) != 1 for _, _, names in clauses):
        return []
    indexed = []
    for clause in clauses:
        identifier, = clause[2]
        findings = resolved.get(identifier)
        if not findings or findings["truncated"] or len(findings["matches"]) != 1:
            return []
        hit = findings["matches"][0]
        path = os.fsencode(hit["path"])
        if not path.endswith(b".py") or is_test_path(path):
            return []
        indexed.append((clause, hit))
    query.locate(*(hit["path"] for _, hit in indexed))
    query.prepare(hit["path"] for _, hit in indexed)
    group = {}
    for clause, hit in indexed:
        entry = indexed_callable(query, hit)
        if entry is None:
            return []
        name, source, node = entry
        first = words(node.name)
        declared = operation_words(first[0]) if first else set()
        if not executable_clause_coverage([clause], source, node, name, declared):
            return []
        group[hit["path"], name] = entry
    return list(group.values())


def identifier_facets(question):
    """Separate explicitly coordinated action clauses, keeping field lists conjunctive."""
    clauses = re.split(r"[,;]\s*(?:and\s+)?|\band\b", question, flags=re.I)
    facets = []
    for clause in clauses:
        ids = {
            name
            for name in query_identifiers(clause)
            if strong_identifier(name, clause)
        }
        if not ids or not clause_operations(clause):
            continue
        facets.append(ids)
    return facets if len(facets) >= 2 else []


def declaration_fields(question):
    """Recognize an explicit conjunctive list of fields on one type."""
    match = re.search(
        r"\b(?:types?|schemas?|records?|classes|class|dataclasses?)\s+(?:that\s+)?"
        r"(?:stores?|carries|declares?|contains?|containing|with)\s+([\w` ,]+)[.?!]?\s*$",
        question, re.I,
    )
    if not match:
        return ()
    fields = tuple(frozenset(words(term)) for term in re.split(r",\s*(?:and\s+)?|\s+and\s+", match[1]))
    return fields if 2 <= len(fields) <= 12 and all(0 < len(field) <= 4 for field in fields) else ()


def has_declared_fields(members, required):
    fields = set()
    for stmt in members:
        targets = stmt.targets if isinstance(stmt, ast.Assign) else (stmt.target,)
        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            name = frozenset(words(target.id))
            fields.add(name)
            if name == {"byte"} and (
                isinstance(stmt, ast.AnnAssign) and dotted(stmt.annotation) == "int"
                or isinstance(stmt.value, ast.Constant) and type(stmt.value.value) is int
            ):
                fields.add(frozenset({"byte", "count"}))
            if name in ({"byte", "size"}, {"byte", "length"}):
                fields.add(frozenset({"byte", "count"}))
    return all(field in fields for field in required)


def definitions(tree):
    cached = getattr(tree, "_source_definitions", None)
    if cached is not None:
        return cached
    result = direct_definitions(tree)
    # Enable cached walks only on definitions discovered for this search.
    # Parsing the file doesn't need a second pass over executable statements.
    for node in result.values():
        if not hasattr(node, "_indexed_nodes"):
            node._indexed_nodes = None
    tree._source_definitions = result
    return result


def property_dependencies(src, owner, node):
    """Direct local getter references, for source context rather than dispatch proof."""
    if not isinstance(owner, ast.ClassDef) or owner not in src.tree.body:
        return []
    module_imports, _, module_names = bindings(src.tree, src.path)
    _, stable_members, class_names = bindings(owner, src.path)
    if any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names)
           for n in src.tree.body):
        return []

    def getter(member):
        if (not isinstance(member, ast.FunctionDef) or member.name not in stable_members
                or len(member.decorator_list) != 1):
            return False
        decorator = dotted(member.decorator_list[0])
        return ((decorator == "property" and "property" not in module_names | class_names)
                or (module_imports.get(decorator) == "builtins.property"
                    and decorator.split(".")[0] not in class_names))

    if not getter(node):
        return []
    args = [*node.args.posonlyargs, *node.args.args]
    if len(args) != 1 or args[0].arg not in bindings(node, src.path)[1]:
        return []
    receiver = args[0].arg
    reads = {n.attr for n in local_nodes(node) if isinstance(n, ast.Attribute)
             and isinstance(n.ctx, ast.Load) and isinstance(n.value, ast.Name)
             and n.value.id == receiver}
    return [member for member in owner.body if member is not node and getter(member)
            and member.name in reads
            and not replaced_method(src.tree, member.name, float("inf"), owner.name)]


def merge_discovery(*pools):
    """Interleave bounded discovery lanes without cutting before eligibility."""
    result = []
    seen = set()
    for group in zip_longest(*pools):
        for row in group:
            if row is None:
                continue
            key = (row[0], row[3])
            if key in seen:
                continue
            seen.add(key)
            result.append(row)
    return result


def clause_candidate_pools(db, params, clauses, resolved, initial, *, verify_clauses):
    """Discover missing prose subjects separately from mandatory operation clauses."""
    pools = []
    missing = []
    if len(clauses) > 4:
        return pools
    seen = set()
    indexed_terms = [
        (row, title_name_features(row[3])[0] | set(words(row[6][:512])))
        for row in initial
    ] if clauses and not verify_clauses else []
    for _, topics, identifiers in clauses:
        if identifiers and all(resolved.get(name, {}).get("matches") for name in identifiers):
            continue  # Exact definitions already enter the shortlist directly.
        terms = topics | {word for name in identifiers for word in words(name)}
        if not 1 <= len(terms) <= 8:
            continue
        if not verify_clauses:
            if len(terms) < 2 and not identifiers:
                continue
            # Descriptive clauses can reserve existing candidates. Only an
            # executable requirement warrants an additional index query.
            matches = [row for row, available in indexed_terms if terms <= available]
            if matches:
                pools.append(matches[:3])
            continue
        # Executable windows do not repeat the definition header. A
        # subject can span its name and the indexed executable text.
        # Keep all terms mandatory and leave the operation to verification.
        focus = "{name body} : (" + " AND ".join(f'"{term}"' for term in sorted(terms)) + ")"
        if focus in seen:
            continue
        seen.add(focus)
        matches = ranked_candidates(db, params, focus, 6, role="implementation", unique_symbols=True)
        if matches:
            pools.append(matches)
        elif len(terms) > 1:
            missing.append(terms)
    if missing:
        pools.extend(fragment_candidate_pools(db, params, missing))
    return pools


def fragment_candidate_pools(db, params, requirements):
    """Nominate definitions when subject terms straddle indexed windows."""
    wanted = set().union(*requirements)
    match = "{name body} : (" + " OR ".join(f'"{term}"' for term in sorted(wanted)) + ")"
    fragments = ranked_candidates(db, params, match, 96, role="implementation")
    definitions = {}
    for row in fragments:
        key = row[0], row[1], row[3]
        _, found = definitions.setdefault(key, (row, set()))
        found.update(wanted & (title_name_features(row[3])[0] | set(words(row[6]))))
    # These terms are only discovery hints. A committed AST block still has
    # to witness the subject and operation together.
    return [[row for row, found in definitions.values() if terms <= found][:6]
            for terms in requirements]


def json_window_sizer(src, start, end):
    """Exact JSON UTF-8 size of any whole-line interval, in constant time.

    File.cite falls back to Latin-1 for the entire interval when any line is
    invalid UTF-8. Keep both prefix sums so mixed encodings preserve that rule.
    """
    utf8, latin1, invalid = [0], [0], [0]
    for raw in src.lines[start - 1 : end]:
        latin1.append(
            latin1[-1]
            + len(json.dumps(raw.decode("latin-1"), ensure_ascii=False).encode("utf-8"))
            - 2
        )
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            utf8.append(utf8[-1])
            invalid.append(invalid[-1] + 1)
        else:
            utf8.append(
                utf8[-1] + len(json.dumps(text, ensure_ascii=False).encode("utf-8")) - 2
            )
            invalid.append(invalid[-1])

    def size(lo, hi):
        if not start <= lo <= hi <= end:
            raise ValueError("Window is outside the prepared source interval")
        left, right = lo - start, hi - start + 1
        prefix = latin1 if invalid[right] != invalid[left] else utf8
        return 2 + prefix[right] - prefix[left] + 2 * (right - left - 1)

    return size


def window(src, node, topics, operations, max_bytes, *, prepared=None):
    """Prefer complete functions; otherwise retain whole sibling statements.

    Reserve room for citation/result metadata. The final serialized-result check
    remains authoritative. Short functions are indivisible, including a single
    oversized statement: budget failure is safer than cutting its syntax.
    """

    def size(lo, hi):
        text = src.cite(lo, "implementation", hi)["text"]
        return len(json.dumps(text, ensure_ascii=False).encode("utf-8"))

    allowance = max_bytes - 1600
    if (
        node.end_lineno - node.lineno < 40
        or size(node.lineno, node.end_lineno) <= allowance
    ):
        return node.lineno, node.end_lineno

    size = json_window_sizer(src, node.lineno, node.end_lineno)

    statements = window_statements(node)
    features = prepared() if prepared is not None else None
    if features is not None and len(features) != len(statements):
        raise ValueError("Prepared statement count disagrees with the verified Git source")
    if features is None:
        features = [statement_feature(stmt) for stmt in statements]
    scores = [
        4 * sum(len(operation_words(call) & operations) for call in calls)
        + 2 * len(set(words(statement)) & topics)
        for calls, statement in features
    ]
    best = None
    # Scores are nonnegative. For each start, only the longest fitting
    # interval's score and its shortest equally scoring prefix can win.
    # The fitting frontier never moves backwards when the start advances.
    end = 0
    total = 0
    last_positive = -1
    for start, first in enumerate(statements):
        lo = node.lineno if start == 0 else first.lineno
        while end < len(statements) and size(lo, statements[end].end_lineno) <= allowance:
            total += scores[end]
            if scores[end]:
                last_positive = end
            end += 1
        if total:
            hi = statements[last_positive].end_lineno
            key = (total, -(hi - lo), -lo)
            if best is None or key > best[0]:
                best = (key, lo, hi)
        if end > start:
            total -= scores[start]
        else:
            end = start + 1
    if best is None:
        return node.lineno, node.end_lineno
    return best[1], best[2]


def prepared_window(revision, scope, src, node):
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        row = db.execute(
            f"""SELECT f.features FROM variants v {MEMBERS}
                JOIN statement_features f ON f.key=v.key
                WHERE {SCOPE} AND v.path=? AND v.oid=? AND f.start=? AND f.end=?""",
            (*params, os.fsencode(str(src.path)), src.entry.oid, node.lineno, node.end_lineno),
        ).fetchone()
    return json.loads(row[0]) if row else None


def indexed_callable(query, hit):
    """Verify an indexed callable against committed source and its AST."""
    source = query.load(hit["path"])
    qualified = hit["qualified_name"].removeprefix(module_name(hit["path"]) + ".")
    node = definitions(source.tree).get(qualified) if source and source.tree else None
    if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.lineno == hit["start_line"] and source.entry.oid == hit["blob"]):
        return qualified, source, node
    return None


def indexed_owner(query, hit):
    """Read the committed class identified by a scoped symbol hit."""
    path = hit["path"]
    if is_test_path(os.fsencode(path)):
        return None
    source = query.load(path)
    local = hit["qualified_name"].removeprefix(module_name(path) + ".")
    owner = definitions(source.tree).get(local) if source and source.tree else None
    if (isinstance(owner, ast.ClassDef) and owner.lineno == hit["start_line"]
            and source.entry.oid == hit["blob"]):
        return local, source, owner
    return None


def unique_indexed_owner(query, name):
    """Bind an unambiguous class to verified bytes in the requested scope."""
    bound = find_symbols_at(query.rev, (name,), scope=query.scope, limit=1)[name]
    if len(bound["matches"]) != 1 or bound["truncated"]:
        return None
    hit, = bound["matches"]
    return indexed_owner(query, hit)


def unique_indexed_callable(query, name):
    """Resolve one indexed callable and confirm its identity in committed source."""
    exact = find_symbol_at(query.rev, name, scope=query.scope, limit=1)
    if len(exact["matches"]) == 1 and not exact["truncated"]:
        return indexed_callable(query, exact["matches"][0])
    return None


_CALLABLE_LIST_PROSE = frozenset(
    "a all an are both body code defined definition display find for function give i implementation "
    "is list locate located me method need of please see show source the us want where".split()
)


def named_callable_list(question):
    """Recognize a list of exact source names with no behavior obligations."""
    names = []
    for part in source_parts(question, include_commas=True):
        identifiers = query_identifiers(part)
        if len(identifiers) != 1:
            return ()
        name, = identifiers
        if (not strong_identifier(name, part) or not all(token.isidentifier() for token in name.split("."))
                or not set(words(operation_prose(part))) <= _CALLABLE_LIST_PROSE):
            return ()
        names.append(name)
    return tuple(dict.fromkeys(names)) if len(names) > 1 else ()


def named_callable_evidence(query, names, fields):
    """Admit each unambiguous function by exact identity, in request order."""
    resolved = find_symbols_at(query.rev, names, scope=query.scope, limit=1)
    hits = {}
    for name in names:
        exact = resolved[name]
        if len(exact["matches"]) != 1 or exact["truncated"]:
            continue
        hit = exact["matches"][0]
        path = os.fsencode(hit["path"])
        if path.endswith(b".py") and not is_test_path(path):
            hits[name] = hit
    query.prepare(hit["path"] for hit in hits.values())
    missing = []
    seen = set()
    for name in names:
        hit = hits.get(name)
        entry = indexed_callable(query, hit) if hit is not None else None
        if entry is None:
            missing.append(name)
            continue
        identity = str(entry[1].path), entry[0]
        if identity not in seen:
            add_bound_source(query, entry, "implementation", include_decorators=True)
            seen.add(identity)
    reason = (
        "No unique committed function was verified for " + ", ".join(missing) + "."
        if missing else "Committed definitions for the requested functions."
    )
    status = "source_evidence" if query.excerpts else "insufficient_evidence"
    return query.finish(status, reason, **fields)


def add_bound_source(query, entry, role, *, include_decorators=False):
    name, source, node = entry
    first = node.lineno
    if role == "test" or include_decorators:
        first = min([first, *(d.lineno for d in node.decorator_list)])
    query.add(source, first, role, node.end_lineno)
    query.excerpts[-1].update(symbol=name, anchor_line=node.lineno, context_truncated=False)


def add_owner_context(query, entries, finish):
    """Include a nearby owner declaration after required excerpts have fit."""
    if len(query.excerpts) < 2:
        return
    selected = {(str(source.path), name): (source, node) for name, source, node in entries}
    for index, hit in enumerate(query.excerpts):
        if hit["role"] != "implementation" or hit.get("context_truncated"):
            continue
        name = hit.get("symbol", "")
        entry = selected.get((hit["path"], name))
        if entry is None:
            continue
        source, node = entry
        if not isinstance(node, FUNCTION):
            continue
        owner = definitions(source.tree).get(name.rpartition(".")[0])
        if not isinstance(owner, ast.ClassDef) or node not in owner.body:
            continue
        before = owner.body[:owner.body.index(node)]
        if any(not isinstance(stmt, (ast.AnnAssign, ast.Assign))
               and not (i == 0 and isinstance(stmt, ast.Expr)
                        and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str))
               for i, stmt in enumerate(before)):
            continue
        first = min([owner.lineno, *(decorator.lineno for decorator in owner.decorator_list)])
        if not 0 < hit["start_line"] - first <= 16:
            continue
        if any(other is not hit and other["path"] == hit["path"]
               and other["start_line"] <= hit["start_line"] - 1 and other["end_line"] >= first
               for other in query.excerpts):
            continue
        expanded = {**hit, **source.cite(first, hit["role"], hit["end_line"])}
        if "encoding" in hit:
            raw = b"\n".join(source.lines[first - 1:hit["end_line"]])
            try:
                raw.decode("utf-8")
            except UnicodeDecodeError:
                expanded["encoding"] = "iso-8859-1"
        query.excerpts[index] = expanded
        if finish()["status"] == "budget_exceeded":
            query.excerpts[index] = hit


_BOUND_SOURCE_REASON = (
    "Committed source for the requested static relation; runtime dispatch and test proof are unverified."
)


def clause_budget_group(query, ranked, coverage, count, fields):
    """Find a complete set of already verified witnesses that fits the response."""
    if not 2 <= count <= 4:
        return ()
    empty = query.finish("source_evidence", _BOUND_SOURCE_REASON, **fields)
    if empty["status"] != "source_evidence":
        return ()
    # Each member after the first adds a JSON list separator.
    available = query.limit - result_size(empty) + 1
    states = {(0, 0): (0, ())}
    for rank, (key, (_, source, node, _, _)) in enumerate(ranked):
        if not (covered := coverage.get(key)) or not isinstance(node, FUNCTION):
            continue
        path, name = key
        if is_test_path(os.fsencode(path)):
            continue
        mask = sum(1 << index for index in covered)
        first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
        hit = source.cite(first, "implementation", node.end_lineno)
        hit.update(symbol=name, anchor_line=node.lineno, context_truncated=False)
        cost = result_size(hit) + 1
        for (previous, size), (used, choices) in tuple(states.items()):
            union = previous | mask
            total = used + cost
            if union == previous or size == 4 or total > available:
                continue
            state = union, size + 1
            trial = total, (*choices, rank)
            if state not in states or trial < states[state]:
                states[state] = trial
    all_required = (1 << count) - 1
    for size in range(1, 5):
        matched = states.get((all_required, size))
        if matched is not None:
            entries = [ranked[index] for index in matched[1]]
            return tuple((key[1], item[1], item[2]) for key, item in entries)
    return ()


def finish_bound_source(query, group, fields, role="implementation", *, include_decorators=False):
    group = tuple(group)
    for entry in group:
        add_bound_source(query, entry, role, include_decorators=include_decorators)

    def finish():
        return query.finish(
            "source_evidence",
            _BOUND_SOURCE_REASON,
            **fields,
        )

    add_owner_context(query, group, finish)
    return finish()


def state_conflict_result(query, resolved, field, fields):
    """Return corrective context only for a unique, verified state owner."""
    owners = [result for name, result in resolved.items() if name != field]
    if len(owners) != 1 or len(owners[0]["matches"]) != 1 or owners[0]["truncated"]:
        return None
    hit, = owners[0]["matches"]
    path = hit["path"]
    source = query.load(path) if not is_test_path(os.fsencode(path)) else None
    name = hit["qualified_name"].removeprefix(module_name(path) + ".")
    owner = definitions(source.tree).get(name) if source and source.tree else None
    if (not isinstance(owner, ast.ClassDef) or owner.lineno != hit["start_line"]
            or source.entry.oid != hit["blob"] or not (group := state_field_conflict(source, owner, field))):
        return None
    for node in group:
        add_bound_source(query, (name + "." + node.name, source, node), "corrective_context")
    reason = f"The committed restore validator rejects changes to {field}."
    result = query.finish("insufficient_evidence", reason, **fields)
    if result["status"] == "budget_exceeded":
        query.excerpts.clear()
        return query.finish("insufficient_evidence", reason, **fields)
    return result


def cite_receiver_text(query, lookup, plan):
    """Add the committed text conversion and the class context it depends on."""
    if len(lookup["matches"]) != 1 or lookup["truncated"]:
        return False
    hit, = lookup["matches"]
    path = hit["path"]
    source = query.load(path) if not is_test_path(os.fsencode(path)) else None
    local = hit["qualified_name"].removeprefix(module_name(path) + ".")
    owner = definitions(source.tree).get(local) if source and source.tree else None
    if (not isinstance(owner, ast.ClassDef) or owner.lineno != hit["start_line"]
            or source.entry.oid != hit["blob"] or owner.name not in bindings(source.tree, source.path)[1]
            or not (witness := receiver_text_method(source, owner, plan))):
        return False
    method, field = witness
    symbol = local + "." + method.name
    first = min([owner.lineno, *(decorator.lineno for decorator in owner.decorator_list)])
    has_doc = ast.get_docstring(owner) is not None
    preceding = owner.body[int(has_doc):owner.body.index(method)]
    if (field.lineno < method.lineno and method.end_lineno - first <= 24
            and all(isinstance(statement, ast.AnnAssign) for statement in preceding)):
        query.add(source, first, "implementation", method.end_lineno)
        query.excerpts[-1].update(symbol=symbol, anchor_line=method.lineno, context_truncated=False)
    else:
        add_bound_source(query, (symbol, source, method), "implementation")
        header_end = owner.body[0].end_lineno if has_doc else owner.body[0].lineno - 1
        query.add(source, first, "implementation", header_end)
        query.excerpts[-1].update(symbol=local, anchor_line=owner.lineno, context_truncated=True)
        query.add(source, field.lineno, "implementation", field.end_lineno)
        query.excerpts[-1].update(symbol=local + "." + field.target.id,
                                  anchor_line=field.lineno, context_truncated=False)
    return True


def linked_test_source(query, ranked, coverage, required_clauses):
    """Find a test that calls the same Git-verified implementation candidate."""
    implementations = {}
    tests = []
    for key, (_, source, node, _, _) in ranked:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if is_test_path(os.fsencode(key[0])):
            if len(tests) < 12:
                tests.append((key, source, node))
        else:
            implementations[(source.path, source.entry.oid, node.lineno)] = (key, source, node)

    seen = set()
    for key, source, node in tests:
        calls = [call for call in local_nodes(node) if isinstance(call, ast.Call)]
        if len(calls) > 32:
            continue
        for call in calls:
            try:
                destination, callee = target_for_call(query, source, call, cite_bindings=False)
            except Stop:
                continue
            candidate = implementations.get((destination.path, destination.entry.oid, callee.lineno))
            if candidate is None:
                continue
            implementation, _, _ = candidate
            pair = implementation, key
            if pair in seen:
                continue
            seen.add(pair)
            if required_clauses <= coverage.get(implementation, set()) | coverage.get(key, set()):
                return (candidate, (key, source, node))
    return None


def native_navigation(query, db, params, match, topics, fields):
    def read_rust(path):
        source = query.load(str(path))
        if source:
            try:
                return source.entry.oid, [line.decode() for line in source.lines]
            except UnicodeDecodeError:
                return None

    def load_python(path):
        source = query.load(str(path))
        if source and source.tree is not None:
            return source.entry.oid, source.lines, source.tree, *bindings(source.tree, source.path)

    rows = ranked_candidates(db, params, f'body : "raises" AND ({match})', 6, role="test")
    group = native_candidates(
        Sources(db, params), rows, topics, lambda focus: ranked_candidates(db, params, focus, 5),
        read_rust=read_rust, load_python=load_python, include_registration=True,
    )
    if not group:
        return query.finish("insufficient_evidence", "No unique local PyO3 source chain in the requested scope.", **fields)
    for index, (raw_path, oid, _, name, start, end, _) in enumerate(group):
        source = query.load(os.fsdecode(raw_path))
        if not source or oid != source.entry.oid:
            raise ValueError("Native candidate identity disagrees with the committed source")
        query.add(source, start, "test" if index == 0 else "implementation", end)
        query.excerpts[-1].update(symbol=name, anchor_line=start)
    return query.finish(
        "source_evidence", "Committed Python test and PyO3 source candidates. Build selection and runtime behavior are unverified.",
        **fields,
    )


FILE_DEFINITION_REQUEST = re.compile(
    r"\s*(?:show|find|locate)\s+(?:me\s+)?(?:the\s+)?"
    r"(?P<kind>function|method|class|definition)\s+`?(?P<name>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)`?"
    r"\s+(?:from|in)\s+`?(?P<path>[A-Za-z0-9_./-]+\.py)`?[.?]?\s*",
    re.I,
)

NAMED_DEFINITION_REQUEST = re.compile(
    r"\s*(?:show|find|locate)\s+(?:me\s+)?(?:the\s+)?"
    r"(?P<kind>function|method|class|definition)\s+named\s+"
    r"`?(?P<name>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)`?"
    r"(?:\s+in\s+(?:this|the)\s+(?:repository|repo|codebase))?\s*"
    r"(?=$|[.?](?:\s|$))",
    re.I,
)


def source_file_suffix(query, path):
    """Resolve an exact path or one unambiguous repository-relative suffix."""
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return None
    direct = query.load(path)
    if direct:
        return direct
    suffix = os.fsencode("/" + path)
    with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
        rows = db.execute(
            f"""SELECT v.path,v.oid FROM variants v {MEMBERS}
                WHERE {SCOPE} AND substr(v.path,-length(?))=? LIMIT 2""",
            (*params, suffix, suffix),
        ).fetchall()
    if len(rows) == 1:
        source = query.load(os.fsdecode(rows[0][0]))
        if source and source.entry.oid == rows[0][1]:
            return source
    return None


def file_definition(query, request_match, fields):
    path = request_match["path"]
    name = request_match["name"]
    kind = request_match["kind"].lower()
    if any(part in {"", ".", ".."} for part in path.split("/")):
        return query.finish("insufficient_evidence", "No eligible definition in the requested file.", **fields)
    source = query.load(path)
    matches = []
    if source and source.tree is not None:
        def collect(nodes, owner=""):
            for node in nodes:
                if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                local = owner + node.name
                matches_name = local == name or local.endswith("." + name)
                matches_kind = (
                    kind == "definition"
                    or kind == "class" and isinstance(node, ast.ClassDef)
                    or kind in {"function", "method"}
                    and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and (kind != "method" or bool(owner))
                )
                if matches_name and matches_kind:
                    matches.append((local, node))
                collect(node.body, local + ".")
        collect(source.tree.body)
    if len(matches) != 1:
        return query.finish("insufficient_evidence", "No unique eligible definition in the requested file.", **fields)
    local, node = matches[0]
    return finish_bound_source(query, [(local, source, node)], fields)


# Start with the shortlist so SQLite does not enumerate all snapshot members.
_SHORTLIST_VARIANTS = f"""
    FROM wanted w
    CROSS JOIN variants v ON v.path=w.path AND v.oid=w.oid
    CROSS {MEMBERS}
"""


def may_supply_clause(clauses, name, facts):
    available = facts | title_name_features(name)[0]
    return any(
        terms <= available and all(name == ident or name.endswith("." + ident) for ident in identifiers)
        for _, terms, identifiers in clauses
    )


def indexed_subject_filter(revision, scope, rows, topics, groups, *, required_terms=(), clauses=()):
    """Only reject when exact indexed facts disprove an existing source gate."""
    if not rows:
        return rows
    keys = list(dict.fromkeys((r[0], r[1], r[3]) for r in rows))
    placeholders = ",".join("(?,?,?)" for _ in keys)
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        facts = {
            (path, oid, name): frozenset(json.loads(tokens))
            for path, oid, name, tokens in db.execute(
                f"""WITH wanted(path,oid,name) AS (VALUES {placeholders})
                SELECT w.path,w.oid,w.name,t.tokens
                {_SHORTLIST_VARIANTS}
                CROSS JOIN definition_tokens t ON t.key=v.key AND t.name=w.name
                WHERE {SCOPE}""",
                (*[value for key in keys for value in key], *params),
            )
        }
    kept = []
    for row in rows:
        terms = facts.get((row[0], row[1], row[3]))
        if terms is not None:
            if required_terms and not terms.issuperset(required_terms):
                continue
            name_path_terms = set(words(row[3])) | set(words(os.fsdecode(row[0])))
            if (not (topics & name_path_terms) and len(topics & terms) < 2
                    and not may_supply_clause(clauses, row[3], terms)):
                continue
            if groups and not any(group <= terms for group in groups):
                continue
        kept.append(row)
    return kept


def indexed_source_facts(revision, scope, rows):
    if not rows:
        return {}
    placeholders = ",".join("(?,?,?)" for _ in rows)
    keys = tuple(value for row in rows for value in (row[0], row[1], row[3]))
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                          (SOURCE_FACTS_TABLE,)).fetchone():
            return {}
        return {
            (path, oid, name): data
            for path, oid, name, data in db.execute(
                f"""WITH wanted(path,oid,name) AS (VALUES {placeholders})
                    SELECT w.path,w.oid,w.name,f.facts
                    {_SHORTLIST_VARIANTS}
                    CROSS JOIN {SOURCE_FACTS_TABLE} f ON f.key=v.key AND f.name=w.name
                    WHERE {SCOPE}""",
                (*keys, *params),
            )
        }



def staged_input_contrast(query, plan, scope_terms):
    """Discover exact input uses before running the ordinary broad ranking lanes."""
    field, _, _ = plan
    with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, f'body : "{field}"', 17,
                                 role="implementation", unique_symbols=True, include_body=False)
    if len(rows) > 16:
        return ()
    if scope_terms:
        rows = [row for row in rows if scope_terms & title_name_features(row[3])[0]]
    query.prepare(os.fsdecode(row[0]) for row in rows)
    candidates = []
    for raw_path, oid, _, name, *_ in rows:
        path = os.fsdecode(raw_path)
        source = query.load(path)
        if source is None or source.tree is None or source.entry.oid != oid:
            return ()
        node = definitions(source.tree).get(name)
        if isinstance(node, FUNCTION):
            candidates.append(((path, name), (0, source, node, (), ())))
    return input_contrast_group(candidates, plan)

def staged_source_witness(q, revision, scope, rows, obligations, topics):
    """Verify a bounded set of possible witnesses before opening other files."""
    # Reuse the exact scoped definition facts. If the index is old, stale, or
    # the possible set is too broad, the normal exhaustive path retains it.
    facts = indexed_source_facts(revision, scope, rows)
    possible = potential_witnesses(rows, facts, obligations[0])
    if not possible or len({row[0] for row in possible}) > 8 or len(possible) >= len(rows):
        return ()
    q.prepare(os.fsdecode(row[0]) for row in possible)
    matches = {}
    for raw_path, oid, _, name, *_ in possible:
        path = os.fsdecode(raw_path)
        source = q.load(path)
        if not source or not source.tree or source.entry.oid != oid:
            return ()
        defs = definitions(source.tree)
        local = name.removeprefix(module_name(path) + ".")
        node = defs.get(local)
        if not isinstance(node, FUNCTION) or node.decorator_list:
            continue
        owner_name, _, _ = local.rpartition(".")
        owner = defs.get(owner_name) if owner_name else source.tree
        if not isinstance(owner, (ast.ClassDef, ast.Module)) or node not in owner.body:
            continue
        if node.name not in bindings(owner, source.path)[1]:
            continue
        if owner_name and (owner not in source.tree.body
                           or owner.name not in bindings(source.tree, source.path)[1]
                           or replaced_method(source.tree, node.name, float("inf"), owner_name)):
            continue
        title, _ = title_name_features(local)
        if not (topics & title) and len(topics & syntax_terms(node, source=source)) < 2:
            continue
        if satisfies_source_obligations(obligations, node, words):
            matches[path, local] = local, source, node
            if len(matches) > 1:
                return ()
    return tuple(matches.values())


def prune_source_files(revision, scope, rows, operations, topics, hints, groups, *, clauses=()):
    """Reject impossible shortlisted definitions before loading their files."""
    if len({row[0] for row in rows}) < 24:
        return rows
    facts = indexed_source_facts(revision, scope, rows)
    kept = []
    for row in rows:
        data = facts.get((row[0], row[1], row[3]))
        if data is not None:
            try:
                terms, possible = json.loads(data)
                if not isinstance(terms, list) or not isinstance(possible, list):
                    raise ValueError("Malformed indexed source facts")
                terms = set(terms)
            except (ValueError, TypeError):
                kept.append(row)
                continue
            title, _ = title_name_features(row[3])
            path, _ = title_path_features(row[0])
            origin = title | path
            subject = topics & (origin | terms)
            if groups and not any(group <= terms for group in groups):
                continue
            if (operations.isdisjoint(possible) or not subject
                    or not topics & origin and len(subject) < 2 and not hints & origin
                    ) and not may_supply_clause(clauses, row[3], terms):
                continue
        kept.append(row)
    return kept


def bounded_exception_rows(query, rows, subjects, identifiers, outcomes):
    """Defer files that cannot match the best verified exception outcome."""
    by_path_overlap = {}
    for row in rows:
        terms, _ = title_path_features(row[0])
        path_overlap = sum(bool(forms & terms) for forms in subjects.values())
        by_path_overlap.setdefault(path_overlap, []).append(row)

    for path_overlap in sorted(by_path_overlap, reverse=True):
        # The actual symbol can differ from the indexed name when resolved by
        # source line. Take its maximum possible score and bound by path alone.
        upper_bound = (len(identifiers), len(subjects), path_overlap)
        if any(score > upper_bound for score, *_ in outcomes.values()):
            break
        batch = by_path_overlap[path_overlap]
        query.prepare(dict.fromkeys(os.fsdecode(row[0]) for row in batch))
        yield from batch


def screen_source_subjects(query, rows, topics=None, hints=(), groups=(), *, clauses=(),
                           required_terms=(), required_origin=()):
    """Apply subject and syntax prerequisites from committed definition facts.

    The index supplies these facts only for direct functions. Declarations and
    rows with unavailable facts still reach the existing committed verifier.
    """
    paths = {os.fsdecode(row[0]) for row in rows}
    if len(paths) < 16:
        return rows
    facts = indexed_source_facts(query.rev, query.scope, rows)
    if not facts:
        return rows
    query.locate(*paths)
    kept = []
    for row in rows:
        entry = query.entries.get(os.fsdecode(row[0]))
        data = facts.get(row[:2] + (row[3],))
        if entry is not None and entry.oid == row[1] and data is not None:
            try:
                terms, _ = json.loads(data)
                if not isinstance(terms, list) or not all(isinstance(term, str) for term in terms):
                    raise ValueError("Malformed definition terms")
                body = set(terms)
            except (TypeError, ValueError):
                kept.append(row)
                continue
            if required_terms and not body.issuperset(required_terms):
                continue
            if topics is not None or required_origin:
                origin = title_name_features(row[3])[0] | title_path_features(row[0])[0]
                if required_origin and origin.isdisjoint(required_origin):
                    continue
            if topics is not None:
                subject = topics & (origin | body)
                if (not subject or not (topics & origin or len(subject) >= 2 or hints & origin)
                        ) and not may_supply_clause(clauses, row[3], body):
                    continue
            if groups and not any(group <= body for group in groups):
                continue
        kept.append(row)
    return kept


def title_contains_owner(name, owner_terms):
    title = title_name_features(name)[0]
    return owner_terms <= title | {word[:-2] + "y" for word in title if word.endswith("ie")}


def facts_for_verified_blobs(facts, verified):
    """Discard bounds whose path and object ID disagree with the checked tree."""
    return {
        key: facts[key]
        for key in facts
        if (entry_and_bytes := verified.get(os.fsdecode(key[0]))) is not None
        and entry_and_bytes[0].oid == key[1]
    }


_SYNC_DEFINITION = re.compile(r"^\s*(?:def|class)\s+")


def exclude_indexed_sync_definitions(revision, scope, rows):
    if not rows:
        return rows
    keys = list(dict.fromkeys((row[0], row[1], row[3]) for row in rows))
    placeholders = ",".join("(?,?,?)" for _ in keys)
    synchronous = {}
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        for path, oid, name, header in db.execute(
            f"""WITH wanted(path,oid,name) AS (VALUES {placeholders})
                SELECT w.path,w.oid,w.name,s.body
                {_SHORTLIST_VARIANTS}
                CROSS JOIN spans s ON s.key=v.key AND s.name=w.name
                WHERE {SCOPE} AND s.kind='definition'""",
            (*[value for key in keys for value in key], *params),
        ):
            key = path, oid, name
            # Unusual or missing headers still reach the AST check.
            synchronous[key] = synchronous.get(key, True) and bool(_SYNC_DEFINITION.match(header))
    return [row for row in rows if not synchronous.get((row[0], row[1], row[3]), False)]


def exercises_decorator(node, topics):
    """Find a direct decorated-function call in an asserted expression."""
    local = tuple(local_nodes(node))
    asserted = {
        dotted(call.func)
        for stmt in local if isinstance(stmt, ast.Assert)
        for call in ast.walk(stmt.test) if isinstance(call, ast.Call)
    }
    return any(
        set(words(dotted(decorator.func if isinstance(decorator, ast.Call) else decorator))) & topics
        for member in local
        if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name in asserted
        for decorator in member.decorator_list
    )


def helper_matcher(question, root, identifiers, topics):
    prose = operation_prose(question)
    direct_helper = re.search(
        r"\b(?:and\s+(?:its|their|the)|including)\b[^.;?]{0,100}\bhelpers?\b",
        prose, re.I,
    )
    trace = re.search(r"^\s*(?:trace|connect)\b[^?]*\b(?:from|through|to)\b", prose, re.I)
    if not (direct_helper or trace):
        return None
    named = [set(words(value)) for value in identifiers
             if strong_identifier(value, question)
             and root != value and not root.endswith("." + value)]
    if named:
        return lambda name, arguments="": any(group <= set(words(name)) for group in named)
    if trace and (transit := re.search(r"\bthrough\s+([^?;]+?)\s+to\b", prose, re.I)):
        # An explicit intermediate step can depend on words such as "path"
        # that are too common to seed repository-wide discovery.
        step = set(words(transit[1])) - {"a", "an", "the", "its", "their", "and", "or"}
        step -= set(words(root))
        if step:
            return lambda name, arguments="": bool(step & set(words(name + " " + arguments)))
    relevant = topics - {"trace", "connect", "canon", "canonical", "helper", "helpers"}
    relevant -= set(words(root))
    return lambda name, arguments="": bool(relevant & set(words(name + " " + arguments)))


_PRECONDITION_REQUEST = re.compile(
    r"\s*(?:in\s+`(?P<name>[\w.]+)`\s*,\s*)?(?:what|which)\s+[^?;]{1,100}"
    r"\b(?:is|are)\s+(?:checked|verified|validated)\s+before\s+(?P<effect>[^?;]+)[?]?\s*",
    re.I,
)
_DELEGATED_OWNER = re.compile(r"\b(?:identify|name|show|trace)\s+(?:the\s+)?delegated\s+owner[.?!]?\s*$", re.I)


def rejection_guard_context(query, effect, source, root, root_name):
    """Follow a unique blocking check to the committed helper it calls."""
    guards = [
        node for node in root.body[:-1]
        if isinstance(node, ast.If) and not node.orelse
        and len(node.body) == 1 and isinstance(node.body[0], ast.Raise)
    ]
    if len(guards) != 1:
        return []
    guard, = guards
    operations = operation_words(effect)
    subjects = {word for word in set(words(effect)) - STOP - DESCRIPTORS if not operation_words(word)}
    after = ast.Module(body=root.body[root.body.index(guard) + 1:], type_ignores=[])
    calls = [node for node in local_nodes(after) if isinstance(node, ast.Call)]
    if not any(subjects <= set(words(dotted(call.func))) and (
        operations & operation_words(dotted(call.func))
        or ("publish" in operations and isinstance(call.func, ast.Attribute)
            and call.func.attr in {"rename", "replace"} and len(call.args) == 1 and not call.keywords)
    ) for call in calls):
        return []
    check = guard.test
    if not (isinstance(check, ast.UnaryOp) and isinstance(check.op, ast.Not)
            and isinstance(call := check.operand, ast.Call)):
        return []
    try:
        dest, helper = target_for_call(query, source, call, cite_bindings=False)
    except Stop:
        return []
    if (not isinstance(helper, (ast.FunctionDef, ast.AsyncFunctionDef)) or helper is root
            or not any(isinstance(node, ast.Return) for node in local_nodes(helper))):
        return []
    group = [(root_name, source, root), (helper.name, dest, helper)]
    return [*group, *helper_initializers(query, group[1:])]


def named_call_request(question, identifiers, topics):
    """Separate a caller lookup from navigation to the named definition."""
    if len(identifiers) != 1:
        return None
    name = identifiers[0]
    if not name.isidentifier() or not strong_identifier(name, question):
        return None
    reference = rf"`?{re.escape(name)}`?(?![\w.])"
    explicit = re.search(
        rf"\b(?:callers?\s+of|calls?|invokes?)\s+{reference}|"
        rf"{reference}\s+(?:called|invoked)\b",
        question, re.I,
    )
    placement = bool(
        re.match(r"\s*(?:does|do)\b", question, re.I)
        and re.search(r"\bcalls?\b", question, re.I)
        and re.search(r"\b(?:each|every)\b[^?;]+\bor\s+once\b|\bonce\b[^?;]+\bor\s+(?:for\s+)?(?:each|every)\b",
                      question, re.I)
    )
    if not (explicit or placement):
        return None
    subject = topics - set(words(name)) - {
        "call", "caller", "invoked", "invok", "direct", "once", "every", "each", "per",
    }
    return name, subject, placement


def named_route_label(question, identifiers):
    """Treat a named dispatch operand as a route label, as well as a symbol."""
    matches = [
        name for name in identifiers if name.isidentifier() and strong_identifier(name, question)
        and re.search(rf"\bdispatch(?:es|ing)?\s+`?{re.escape(name)}`?(?!\w|\.\w)", question, re.I)
    ]
    return matches[0] if len(matches) == 1 else None


def dispatch_suites(statements, label):
    """Yield branches selected by equality or a terminating mismatch guard."""
    for index, statement in enumerate(statements):
        if isinstance(statement, (ast.Return, ast.Raise)):
            break
        if isinstance(statement, ast.If):
            test = statement.test
            if isinstance(test, ast.Constant):
                yield from dispatch_suites(statement.body if test.value else statement.orelse, label)
                continue
            if (isinstance(test, ast.Compare) and len(test.ops) == 1
                    and isinstance(test.ops[0], (ast.Eq, ast.NotEq)) and len(test.comparators) == 1):
                left, right = test.left, test.comparators[0]
                if isinstance(left, ast.Constant):
                    left, right = right, left
                if (isinstance(left, (ast.Name, ast.Attribute, ast.Subscript, ast.Call))
                        and isinstance(right, ast.Constant) and right.value == label):
                    if isinstance(test.ops[0], ast.Eq):
                        yield statement.body
                    elif (not statement.orelse and len(statement.body) == 1
                          and isinstance(statement.body[0], (ast.Return, ast.Raise))):
                        yield statements[index + 1:]
            yield from dispatch_suites(statement.body, label)
            yield from dispatch_suites(statement.orelse, label)
        elif isinstance(statement, ast.Try):
            yield from dispatch_suites(statement.body, label)


def dispatch_result_calls(statements):
    """Accept a direct call result or a call whose local value is returned."""
    for index, statement in enumerate(statements):
        if isinstance(statement, ast.Return):
            if isinstance(statement.value, ast.Call):
                yield statement.value
            break
        if isinstance(statement, ast.Raise):
            break
        if isinstance(statement, ast.Try):
            yield from dispatch_result_calls(statement.body)
        elif (isinstance(statement, ast.Assign) and len(statement.targets) == 1
              and isinstance(target := statement.targets[0], ast.Name)
              and isinstance(statement.value, ast.Call) and index + 1 < len(statements)
              and isinstance(outcome := statements[index + 1], ast.Return)
              and outcome.value is not None
              and any(isinstance(use, ast.Name) and use.id == target.id
                      and isinstance(use.ctx, ast.Load) for use in ast.walk(outcome.value))):
            yield statement.value
            break


def dispatch_source(query, revision, scope, label):
    """Recall string routes from the index and verify their result flow in Git."""
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, f'body : "{label}"', 12,
                                 role="implementation", unique_symbols=True, include_body=False)
    choices = {}
    query.prepare(os.fsdecode(row[0]) for row in rows)
    for raw_path, oid, _, name, *_ in rows:
        source = query.load(os.fsdecode(raw_path))
        if not source or source.tree is None or source.entry.oid != oid:
            continue
        node = definitions(source.tree).get(name)
        if not isinstance(node, ast.FunctionDef) or node.decorator_list:
            continue
        if node in source.tree.body:
            if node.name not in bindings(source.tree, source.path)[1]:
                continue
        else:
            _, methods = owner_methods(source, name, node)
            if methods.get(node.name) is not node:
                continue
        for statements in dispatch_suites(node.body, label):
            for call in dispatch_result_calls(statements):
                try:
                    target, implementation = target_for_call(query, source, call, cite_bindings=False)
                except Stop:
                    continue
                if target is source and implementation is node:
                    continue
                choices[str(source.path), name] = (name, source, node)
                break
        if len(choices) > 1:
            return ()
    return tuple(choices.values())


def parallel_helper_request(question):
    """Interpret a caller and the independently requested helpers it calls."""
    relation = re.fullmatch(
        r"\s*(?P<caller>.+?)\s+and\s+(?:the\s+)?(?:(?:lower[- ]level|underlying)\s+)?"
        r"(?P<helpers>.+?)\s+(?:it|they)\s+calls?\s*[.?!]?\s*",
        question, re.I,
    )
    if not relation:
        return None
    operations, _, caller_topics, identifiers = request(relation["caller"])
    if operations or not caller_topics:
        return None
    names = [name for name in identifiers if strong_identifier(name, relation["caller"])]
    if len(names) > 1 or (names and not names[0].isidentifier()):
        return None
    caller_topics = {
        word for word in caller_topics
        if not any(word != other and word in words(other) for other in caller_topics)
    }
    helpers = source_clauses(relation["helpers"], include_commas=True)
    requirements = [
        terms | {word for name in names for word in words(name)}
        for _, terms, names in helpers
    ]
    if not 2 <= len(requirements) <= 3 or not all(requirements):
        return None
    return caller_topics, requirements, names[0] if names else None


def helper_modules(rows, requirements):
    paths = {}
    for path, oid, _, name, *_ in rows:
        if "." in name:
            continue
        terms, _ = title_name_features(name)
        covered = {i for i, requirement in enumerate(requirements) if requirement <= terms}
        if covered:
            paths.setdefault((os.fsdecode(path), oid), set()).update(covered)
    return [key for key, hits in paths.items() if len(hits) == len(requirements)]


def discover_helper_modules(revision, scope, requirements):
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = []
        for terms in requirements:
            match = "name : (" + " AND ".join(f'"{term}"' for term in sorted(terms)) + ")"
            matches = ranked_candidates(db, params, match, 25, "definition",
                                        role="implementation", unique_symbols=True)
            if not matches or len(matches) > 24:
                return []
            rows.extend(matches)
    return helper_modules(rows, requirements)


def discover_parallel_callers(revision, scope, topics):
    terms = [term for term in sorted(topics) if re.fullmatch(r"[a-z0-9]+", term)]
    if not terms:
        return []
    focus = "name : (" + " OR ".join(f'"{term}"' for term in terms) + ")"
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, focus, 25, "definition",
                                 role="implementation", unique_symbols=True)
    return list(dict.fromkeys((os.fsdecode(row[0]), row[1]) for row in rows
                              if "." not in row[3]))


def bound_parallel_helpers(query, eligible, caller_topics, requirements, caller_name):
    if not 1 <= len(eligible) <= 6:
        return []
    query.prepare(path for path, _ in eligible)
    groups = []
    for path, oid in eligible:
        source = query.load(path)
        if not source or source.tree is None or source.entry.oid != oid:
            continue
        _, stable, _ = bindings(source.tree, source.path)
        path_terms, _ = title_path_features(os.fsencode(path))
        caller_terms = [set(words(word)) for word in caller_topics]
        for caller in source.tree.body:
            if (not isinstance(caller, (ast.FunctionDef, ast.AsyncFunctionDef))
                    or caller.name not in stable or caller.decorator_list
                    or (caller_name and caller.name != caller_name)):
                continue
            title, _ = title_name_features(caller.name)
            origin = title | path_terms
            if not any(terms & origin for terms in caller_terms):
                continue
            available = origin | syntax_terms(caller, source=source)
            if any(terms.isdisjoint(available) for terms in caller_terms):
                continue
            match = lambda name, args="": any(need <= title_name_features(name)[0] for need in requirements)
            group = local_helper_group(source, caller, caller.name, match,
                                       helper_limit=len(requirements), query=query)
            if len(group) != len(requirements) + 1 or any(node not in destination.tree.body or not isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef)
            ) for _, destination, node in group[1:]):
                continue
            titles = [title_name_features(name)[0] for name, _, _ in group[1:]]
            if any(all(need <= title for need, title in zip(requirements, assignment))
                   for assignment in permutations(titles)):
                groups.append(group)
                if len(groups) > 1:
                    return []
    if not groups:
        return []
    group = groups[0]
    return [*group, *helper_initializers(query, group[1:])]


def documented_placeholder(node):
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    return bool(re.match(
        r"\s*(?:(?:return|provide)s?\s+(?:an?\s+)?)?(?:stub|placeholder)\b",
        ast.get_docstring(node, clean=False) or "", re.I,
    ))


def class_context(q, revision, scope, owner_terms, bind, *, all_title_terms=False):
    if not owner_terms or len(owner_terms) > 6:
        return []
    terms = sorted(owner_terms)
    joiner = " AND " if all_title_terms else " OR "
    predicate = joiner.join("s.name LIKE ?" for _ in terms)
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = db.execute(
            f"""SELECT v.path,v.oid,s.name,s.start FROM variants v {MEMBERS}
                JOIN spans s ON s.key=v.key WHERE {SCOPE} AND s.kind='definition'
                AND instr(s.name,'.')=0 AND substr(s.body,1,5)='class' AND ({predicate})
                ORDER BY v.path,s.start LIMIT 33""",
            (*params, *("%" + term + "%" for term in terms)),
        ).fetchall()
    if len(rows) > 32:
        return []
    groups = []
    for path, oid, name, start in rows:
        if not owner_terms <= title_name_features(name)[0]:
            continue
        source = q.load(os.fsdecode(path))
        if source is None or source.tree is None or source.entry.oid != oid:
            continue
        owner = definitions(source.tree).get(name)
        if isinstance(owner, ast.ClassDef) and owner.lineno == start:
            if group := bind(source, owner):
                groups.append(group)
                if len(groups) > 1:
                    return []
    return groups[0] if groups else []


def registry_origin_source(q, revision, scope, plan):
    package, terms = plan
    package = package.replace(".", "/")
    if scope and not (scope == package or scope.startswith(package + "/") or package.startswith(scope + "/")):
        return []
    folder = scope if scope.startswith(package + "/") else package
    required = terms - {"callable", "function", "handler", "registry"}
    # Definition headers and executable body postings are separate spans.
    focus = "name : (" + " OR ".join(
        f'"{term}"' for term in sorted(terms)
    ) + ")"
    with revision_snapshot(revision, folder, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, focus, 25, "definition", role="implementation",
                                 unique_symbols=True)
    if len(rows) > 24:
        return []
    q.prepare(os.fsdecode(row[0]) for row in rows)
    groups = []
    for path, oid, _, name, start, _, _ in rows:
        if not required <= set(words(name)):
            continue
        source = q.load(os.fsdecode(path))
        if source is None or source.tree is None or source.entry.oid != oid:
            continue
        node = definitions(source.tree).get(name)
        if isinstance(node, ast.FunctionDef) and node.lineno == start:
            if group := registry_origin_group(q, source, node, name):
                groups.append(group)
                if len(groups) > 1:
                    return []
    return groups[0] if groups else []


def directional_source(q, revision, scope, plan):
    terms = sorted(term for term in plan[1] if term.isalnum())
    if not terms:
        return []
    focus = "name : (" + " OR ".join(f'"{term}"' for term in terms) + ")"
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, focus, 25, "definition", role="implementation",
                                 unique_symbols=True)
    if len(rows) > 24:
        return []
    q.prepare(os.fsdecode(row[0]) for row in rows)
    groups = []
    for path, oid, _, name, start, _, _ in rows:
        source = q.load(os.fsdecode(path))
        if source is None or source.tree is None or source.entry.oid != oid:
            continue
        node = definitions(source.tree).get(name)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno == start:
            if group := directional_group(q, source, node, name, plan):
                groups.append(group)
                if len(groups) > 1:
                    return []
    return groups[0] if groups else []


def liveness_removal_source(q, revision, scope, question):
    """Discover candidates by subject and confirm a bound removal in Git bytes."""
    _, _, subjects, identifiers = request(question)
    subjects -= {"garbage", "collection", "anymore", "longer", "reference", "referenced"}
    terms = sorted(term for term in subjects if term.isalnum())
    if not terms:
        return []
    focus = 'body : ("unlink" OR "delete" OR "remove" OR "del" OR "rmtree" OR "pop" OR "discard")'
    focus += " AND (" + " OR ".join(f'"{term}"' for term in terms) + ")"
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, focus, 24, role="implementation", unique_symbols=True)
    q.prepare(os.fsdecode(row[0]) for row in rows)
    matches = []
    for path, blob, _, name, line, _, _ in rows:
        source = q.load(os.fsdecode(path))
        if not source or source.tree is None or source.entry.oid != blob:
            continue
        node = definitions(source.tree).get(name)
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not node.lineno <= line <= node.end_lineno:
            continue
        parts = name.split(".")
        if identifiers and not all(identifier in parts or name.endswith("." + identifier)
                                   or name == identifier for identifier in identifiers):
            continue
        actual = set(words(name)) | set(words(code_text(source, node)))
        if not (subjects & actual) or not guarded_removal(node):
            continue
        matches.append((name, source, node))
        if len(matches) > 1:
            return []
    return matches


def required_key_source(q, revision, scope):
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(
            db, params, 'body : ("missing" AND ("required fields" OR "required keys"))',
            24, role="implementation", unique_symbols=True,
        )
    q.prepare(os.fsdecode(row[0]) for row in rows)
    matches = []
    for path, oid, _, name, _, _, _ in rows:
        src = q.load(os.fsdecode(path))
        node = definitions(src.tree).get(name) if src and src.tree else None
        if node is not None and src.entry.oid == oid and required_key_predicate(node):
            matches.append((name, src, node))
    return matches if len(matches) == 1 else []


def environment_dispatch_source(q, revision, scope, backend_terms):
    focus = "body : ((getenv OR environ) AND (" + " AND ".join('"' + term + '"' for term in sorted(backend_terms)) + "))"
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, focus, 20, role="implementation", unique_symbols=True)
    paths = list(dict.fromkeys(os.fsdecode(row[0]) for row in rows))
    q.prepare(paths)
    groups = []
    for path in paths:
        src = q.load(path)
        if src and src.tree:
            for owner in src.tree.body:
                if isinstance(owner, ast.ClassDef):
                    if group := environment_dispatch_group(src, owner, backend_terms, words):
                        groups.append(registration_context(src, owner, group))
                        if len(groups) > 1:
                            return []
    return groups[0] if groups else []


def collection_dispatch(source, method):
    """Find one direct call on an element of a receiver-owned collection."""
    args = method.args.posonlyargs + method.args.args
    if not args or args[0].arg not in bindings(method, source.path)[1]:
        return ()
    prefix = args[0].arg + "."
    result = []
    for loop in method.body:
        if not isinstance(loop, ast.For) or not isinstance(loop.target, ast.Name):
            continue
        collection = dotted(loop.iter)
        if not collection.startswith(prefix) or "." in collection.removeprefix(prefix):
            continue
        if loop.target.id not in bindings(method, source.path)[1]:
            continue
        for statement in loop.body:
            direct = statement.body if isinstance(statement, ast.Try) else [statement]
            for entry in direct:
                if (isinstance(entry, ast.Expr) and isinstance(call := entry.value, ast.Call)
                        and isinstance(call.func, ast.Attribute)
                        and dotted(call.func.value) == loop.target.id):
                    result.append((collection.removeprefix(prefix), call, loop))
    return result if len(result) == 1 else ()


def collection_appends(source, method, field):
    args = method.args.posonlyargs + method.args.args
    if not args or args[0].arg not in bindings(method, source.path)[1]:
        return ()
    target = args[0].arg + "." + field + ".append"
    def appended(statements):
        for statement in statements:
            if isinstance(statement, (ast.Return, ast.Raise)):
                break
            if isinstance(statement, ast.If):
                if not isinstance(statement.test, ast.Constant) or statement.test.value:
                    yield from appended(statement.body)
                if not isinstance(statement.test, ast.Constant) or not statement.test.value:
                    yield from appended(statement.orelse)
            elif (isinstance(statement, ast.Expr) and isinstance(call := statement.value, ast.Call)
                  and dotted(call.func) == target and len(call.args) == 1 and not call.keywords):
                yield call.args[0]
    return tuple(appended(method.body))


def registration_context(source, owner, group):
    """Include a public method that registers inputs in the dispatched collection."""
    _, _, dispatch = group[1]
    if not (loops := collection_dispatch(source, dispatch)):
        return group
    field, _, _ = loops[0]
    _, methods = owner_methods(source, group[1][0], dispatch)
    registrars = []
    for method in methods.values():
        args = method.args.posonlyargs + method.args.args
        added = collection_appends(source, method, field)
        if (method.decorator_list or len(args) != 2 or len(method.body) != 1 or len(added) != 1
                or not isinstance(method.body[0], ast.Expr) or dotted(added[0]) != args[1].arg):
            continue
        if set(words(method.name)) & {"register", "add", "attach"}:
            registrars.append((owner.name + "." + method.name, source, method))
    return [group[0], *registrars, group[1]] if len(registrars) == 1 else group


def constructed_dispatch_context(source, owner, origin, destination):
    """Bind a constructed record to the registered handler consuming it."""
    defs = definitions(source.tree)
    init = defs.get(owner.name + ".__init__")
    if not isinstance(init, ast.FunctionDef) or init.decorator_list:
        return ()
    _, methods = owner_methods(source, owner.name + ".__init__", init)
    _, stable, _ = bindings(source.tree, source.path)
    _, _, ctor_names = bindings(init, source.path)
    produced = navigation_terms(re.sub(rf"\b{re.escape(owner.name)}\b", "", origin, count=1))
    requested = navigation_terms(destination)
    matches = {}
    for name, method in methods.items():
        if method.decorator_list or not (loops := collection_dispatch(source, method)):
            continue
        field, call, loop = loops[0]
        if len(call.args) != 1 or call.keywords or not isinstance(call.args[0], ast.Name):
            continue
        assigned = assigned_value(method, call.args[0].id, loop.lineno, source.path)
        if not isinstance(assigned, ast.Call):
            continue
        record = dotted(assigned.func)
        if (record not in stable - bindings(method, source.path)[2]
                or not isinstance(defs.get(record), ast.ClassDef) or not produced & set(words(record))):
            continue
        for item in collection_appends(source, init, field):
            backend = dotted(item.func) if isinstance(item, ast.Call) else ""
            if (backend not in stable - ctor_names or not isinstance(defs.get(backend), ast.ClassDef)
                    or not requested & set(words(backend))):
                continue
            member = backend + "." + call.func.attr
            handler = defs.get(member)
            if not isinstance(handler, ast.FunctionDef) or handler.decorator_list:
                continue
            _, valid = owner_methods(source, member, handler)
            detail = requested - set(words(backend))
            params = handler.args.posonlyargs + handler.args.args
            if (valid.get(handler.name) is not handler or len(detail & syntax_terms(handler)) < 2
                    or len(params) < 2 or params[1].arg not in bindings(handler, source.path)[1]
                    or not any(isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load)
                               and dotted(node.value) == params[1].arg for node in local_nodes(handler))):
                continue
            matches[name, member] = [(owner.name + "." + name, source, method), (member, source, handler)]
    return next(iter(matches.values())) if len(matches) == 1 else ()


class SourceContextQuery(Query):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cited_sources = {}

    def add(self, src, line, role, end=None):
        super().add(src, line, role, end)
        self.cited_sources[str(src.path), src.entry.oid] = src


def retain_cited_decorators(sources, result, max_bytes):
    """Include the original decorators of an already cited whole declaration."""
    if result.get("status") != "source_evidence" or result.get("search_intent") != "source":
        return result
    excerpts = list(result["excerpts"])
    expanded = dict(result, excerpts=excerpts)
    for index, hit in enumerate(excerpts):
        source = sources.get((hit["path"], hit["blob"]))
        if (source is None or source.tree is None or hit["role"] != "implementation"
                or hit.get("context_truncated") or not hit.get("symbol")):
            continue
        node = definitions(source.tree).get(hit["symbol"])
        if (node is None or not node.decorator_list or node.lineno != hit["start_line"]
                or node.end_lineno > hit["end_line"]):
            continue
        start = min(item.lineno for item in node.decorator_list)
        if any(other is not hit and other["path"] == hit["path"] and other["blob"] == hit["blob"]
               and other["start_line"] < node.lineno and start <= other["end_line"] for other in excerpts):
            continue
        passage = {**hit, **source.cite(start, hit["role"], hit["end_line"])}
        if "encoding" in hit:
            try:
                b"\n".join(source.lines[start-1:hit["end_line"]]).decode("utf-8")
            except UnicodeDecodeError:
                passage["encoding"] = "iso-8859-1"
        excerpts[index] = passage
        if result_size(expanded) > max_bytes:
            excerpts[index] = hit
    return expanded if excerpts != result["excerpts"] else result


def retain_source_separators(sources, result, max_bytes):
    """Keep original separators between verified excerpts in the same source."""
    if result.get("status") != "source_evidence" or result.get("search_intent") != "source":
        return result
    excerpts = list(result["excerpts"])
    expanded = dict(result, excerpts=excerpts)
    ordered = sorted(
        (index for index, hit in enumerate(excerpts)
         if hit["role"] == "implementation" and not hit.get("context_truncated")),
        key=lambda index: (excerpts[index]["path"], excerpts[index]["blob"], excerpts[index]["start_line"]),
    )
    for left, right in zip(ordered, ordered[1:]):
        first, second = excerpts[left], excerpts[right]
        identity = first["path"], first["blob"]
        if identity != (second["path"], second["blob"]):
            continue
        start, end = first["end_line"], second["start_line"] - 1
        source = sources.get(identity)
        if source is None or not 0 < end - start <= 3 or any(line.strip() for line in source.lines[start:end]):
            continue
        if any(hit["path"] == first["path"] and hit["blob"] == first["blob"]
               and hit["start_line"] <= end and start < hit["end_line"] for hit in excerpts):
            continue
        excerpts[left] = {**first, **source.cite(first["start_line"], first["role"], end)}
        if result_size(expanded) > max_bytes:
            excerpts[left] = first
    return expanded if excerpts != result["excerpts"] else result


def returned_record_end(target, include_wrapper):
    """Select the declared fields and, for a requested wrapper, its field projection."""
    body = target.body[int(ast.get_docstring(target) is not None):]
    fields = []
    for item in body:
        if not isinstance(item, ast.AnnAssign) or not isinstance(item.target, ast.Name):
            break
        fields.append(item)
    if not fields:
        return None
    if len(fields) == len(body):
        return target.end_lineno
    if not include_wrapper:
        return None
    projector = body[len(fields)]
    if not isinstance(projector, FUNCTION) or projector.decorator_list:
        return fields[-1].end_lineno
    args = projector.args.posonlyargs + projector.args.args
    statements = projector.body[int(ast.get_docstring(projector) is not None):]
    if (not args or len(statements) != 1 or not isinstance(statements[0], ast.Return)
            or not isinstance(value := statements[0].value, ast.Dict)):
        return fields[-1].end_lineno
    used = {item.attr for item in ast.walk(value) if isinstance(item, ast.Attribute)
            and isinstance(item.value, ast.Name) and item.value.id == args[0].arg}
    if used and used <= {item.target.id for item in fields}:
        return projector.end_lineno
    return fields[-1].end_lineno


def adjacent_source_context(sources, question, result, max_bytes):
    """Expand a full passage to a nearby, directly bound helper or result declaration."""
    if (result.get("status") != "source_evidence" or result.get("search_intent") != "source"
            or len(result["excerpts"]) < 2):
        return result
    excerpts = list(result["excerpts"])
    expanded = dict(result, excerpts=excerpts)
    request_terms = set(words(question)) - STOP - DESCRIPTORS
    wants_wrapper = "wrapper" in request_terms
    remaining_lines = 24
    for index, hit in enumerate(excerpts):
        if not remaining_lines or hit["role"] != "implementation" or hit.get("context_truncated"):
            continue
        source = sources.get((hit["path"], hit["blob"]))
        if source is None or source.tree is None:
            continue
        by_name = definitions(source.tree)
        name = hit.get("symbol")
        caller = by_name.get(name)
        start, end = hit["start_line"], hit["end_line"]
        if not isinstance(caller, FUNCTION) or not start <= caller.lineno <= caller.end_lineno <= end:
            continue
        options = []
        for _, kind, binding, target_name in source_links(source.tree, only=name):
            if kind != "call" or binding:
                continue
            target = by_name[target_name]
            target_start = min([target.lineno, *(d.lineno for d in target.decorator_list)])
            target_end = target.end_lineno
            if isinstance(target, ast.ClassDef):
                if not any(isinstance(node, ast.Return) and isinstance(node.value, ast.Call)
                           and isinstance(node.value.func, ast.Name) and node.value.func.id == target_name
                           for node in local_nodes(caller)):
                    continue
                target_end = returned_record_end(target, wants_wrapper)
                if target_end is None:
                    continue
            elif not (isinstance(target, FUNCTION) and request_terms.intersection(words(target.name))):
                continue
            if target_end < start:
                gap = source.lines[target_end:start - 1]
            elif end < target_start:
                gap = source.lines[end:target_start - 1]
            else:
                continue
            left, right = min(start, target_start), max(end, target_end)
            extra = right - left - (end - start)
            if extra > remaining_lines or len(gap) > 3 or any(line.strip() for line in gap):
                continue
            if any(other is not hit and other["path"] == hit["path"]
                   and other["blob"] == hit["blob"] and other["start_line"] <= right
                   and left <= other["end_line"] for other in excerpts):
                continue
            options.append((extra, left, right))
        for extra, left, right in sorted(set(options)):
            passage = {**hit, **source.cite(left, hit["role"], right)}
            if "encoding" in hit:
                raw = b"\n".join(source.lines[left - 1:right])
                try:
                    raw.decode("utf-8")
                except UnicodeDecodeError:
                    passage["encoding"] = "iso-8859-1"
            excerpts[index] = passage
            if result_size(expanded) <= max_bytes:
                remaining_lines -= extra
                break
            excerpts[index] = hit
    return expanded if excerpts != result["excerpts"] else result


def callable_context_score(source, name, node, part, terms):
    """Score part-specific cues in a committed callable, including predicates."""
    if node.end_lineno - node.lineno > 160:
        return 0
    body_names = set()
    for item in local_nodes(node):
        if isinstance(item, (ast.Name, ast.Attribute)):
            body_names.update(words(dotted(item)))
        elif isinstance(item, ast.Subscript) and isinstance(item.slice, ast.Constant) and isinstance(item.slice.value, str):
            body_names.update(words(item.slice.value))
        elif (isinstance(item, ast.BinOp) and isinstance(item.op, ast.Div)
              and isinstance(item.right, ast.Constant) and isinstance(item.right.value, str)):
            body_names.update(words(item.right.value))
    if body_names & {"digest", "sha256"}:
        body_names.add("hash")
    matches = terms & (body_names | title_name_features(name)[0])
    wanted = clause_operations(part)
    observed = operation_words(executable_text(source, node, include_nested=False))
    observed |= structural_operations(node, local_nodes, dotted, wanted)
    guarded = "validate" in wanted and contains_guarded_raise(node)
    if guarded:
        observed.add("validate")
    if requests_serialization(operation_prose(part)) and returns_bound_json(source, node):
        observed.add("save")
        return len(matches) + 2 if wanted <= observed else 0
    if wanted <= observed and guarded and any(operation_words(term) == {"validate"} for term in terms):
        return len(matches) + 3
    return len(matches) + int(bool(wanted and matches)) if wanted <= observed else 0


def add_linked_source_context(query, question, result):
    """Include a unique committed direct dependency for a stronger requested part."""
    if (result.get("status") != "source_evidence" or result.get("search_intent") != "source"
            or not result["excerpts"] or len(result["excerpts"]) >= 6 or _EXCLUSION.search(question)):
        return result
    parts = source_parts(question, include_commas=True)
    if not 2 <= len(parts) <= 4:
        return result
    terms = [navigation_terms(part) for part in parts]
    # Use distinctive terms to prevent the main subject from claiming every part.
    common = set.intersection(*terms)
    terms = [group - common for group in terms]
    anchors = {}
    companions = {}
    verified_links = {}
    seen = {(hit["path"], hit.get("symbol")) for hit in result["excerpts"]}
    for hit in result["excerpts"][:4]:
        source = query.cited_sources.get((hit["path"], hit["blob"]))
        name = hit.get("symbol")
        if not source or source.tree is None or not name:
            continue
        defs = definitions(source.tree)
        node = defs.get(name)
        if (not isinstance(node, FUNCTION) or not hit["start_line"] <= node.lineno
                or not node.end_lineno <= hit["end_line"] or len(defs) > 180):
            continue
        anchors[str(source.path), name] = source, node
        links = {target for _, kind, binding, target in source_links(source.tree, only=name)
                 if kind == "call" and not binding}
        verified_links[str(source.path), name] = {(str(source.path), target) for target in links}
        for target in links:
            key = str(source.path), target
            member = defs.get(target)
            if key not in seen and isinstance(member, FUNCTION):
                companions.setdefault(key, (source, member, set()))[2].add((str(source.path), name))
    if not companions:
        return result
    scores = {
        key: tuple(callable_context_score(src, key[1], node, part, subject)
                   for part, subject in zip(parts, terms, strict=True))
        for key, (src, node) in anchors.items()
    }
    linked_parts = {
        key: {i for target in targets if target in scores
              for i, score in enumerate(scores[target]) if score >= 2}
        for key, targets in verified_links.items()
    }

    def witnesses_other_part(caller, index):
        return bool(linked_parts[caller] - {index}) or any(
            score >= 2 for i, score in enumerate(scores[caller]) if i != index
        )

    excerpts = list(result["excerpts"])
    expanded = dict(result, excerpts=excerpts)
    order = sorted(range(len(parts)), key=lambda i: not any(
        witnesses_other_part(caller, i) for _, _, callers in companions.values() for caller in callers
    ))
    for index in order:
        part, subject = parts[index], terms[index]
        if len(excerpts) >= 6 or len(subject) < 2:
            continue
        scored = []
        for key, (src, node, callers) in companions.items():
            if key in seen:
                continue
            # A lexical decoy elsewhere in the reply cannot suppress a
            # dependency when its own caller answers another requested part.
            bound = [scores[caller] for caller in callers if witnesses_other_part(caller, index)]
            if not bound:
                continue
            score = callable_context_score(src, key[1], node, part, subject)
            if score >= max(2, min(values[index] for values in bound) + 1):
                scored.append((score, key))
        if not scored:
            continue
        strongest = max(score for score, _ in scored)
        winners = [key for score, key in scored if score == strongest]
        if len(winners) != 1:
            continue
        key, = winners
        src, node, callers = companions[key]
        start = min([node.lineno, *(item.lineno for item in node.decorator_list)])
        hit = src.cite(start, "implementation", node.end_lineno)
        hit.update(symbol=key[1], anchor_line=node.lineno, context_truncated=False,
                   relationship_hint="direct_local_call; runtime dispatch unverified")
        excerpts.append(hit)
        if result_size(expanded) > query.limit:
            excerpts.pop()
        else:
            seen.add(key)
            for caller in callers:
                linked_parts[caller].add(index)
    return expanded if excerpts != result["excerpts"] else result


def receiver_fields(node, *, stored=False):
    parameters = node.args.posonlyargs + node.args.args
    if not parameters:
        return set()
    receiver = parameters[0].arg
    return {item.attr for item in local_nodes(node)
            if isinstance(item, ast.Attribute) and isinstance(item.value, ast.Name)
            and item.value.id == receiver and (not stored or isinstance(item.ctx, ast.Store))}


def forwarded_receiver_passages(source, node, terms):
    """Show a bound forwarding target and the local state initialized for it."""
    body = node.body[int(ast.get_docstring(node) is not None):]
    if (len(body) != 1 or not isinstance(body[0], ast.Return)
            or not isinstance(call := body[0].value, ast.Call)
            or not isinstance(call.func, ast.Attribute) or not isinstance(call.func.value, ast.Name)):
        return ()
    receiver = call.func.value.id
    if receiver in bindings(node, source.path)[2]:
        return ()
    stable = bindings(source.tree, source.path)[1]
    if receiver not in stable or not (binding := local_instance_method(
        source, receiver, call.func.attr, call.lineno, stable,
    )):
        return ()
    assignment, owner, callee = binding
    cls = definitions(source.tree)[owner]
    prefix = cls.body[int(ast.get_docstring(cls) is not None):cls.body.index(callee)]
    start = callee.lineno
    if (terms & {"default", "initial", "registry", "table"} and prefix
            and all(isinstance(method, FUNCTION) and not method.decorator_list for method in prefix)
            and prefix[0].name == "__init__"):
        fields = receiver_fields(prefix[0], stored=True) & receiver_fields(callee)
        if fields and all(fields & receiver_fields(method) for method in prefix) and callee.end_lineno - cls.lineno <= 40:
            start = cls.lineno
    return ((receiver, assignment.lineno, assignment.end_lineno, assignment.lineno),
            (owner + "." + callee.name, start, callee.end_lineno, callee.lineno))


def returned_constructor(source, node):
    """Find one local construction whose result flows directly to the return."""
    returned = node.body[-1]
    if not isinstance(returned, ast.Return) or any(
        isinstance(item, ast.Return) and item is not returned for item in local_nodes(node)
    ):
        return None
    value = returned.value
    used = {value.id} if isinstance(value, ast.Name) else set()
    if isinstance(value, ast.Call):
        used.update(item.id for item in (*value.args, *(kw.value for kw in value.keywords))
                    if isinstance(item, ast.Name))
    _, stable, local = bindings(node, source.path)
    creates = [stmt.value for stmt in node.body[:-1] if isinstance(stmt, ast.Assign)
               and len(stmt.targets) == 1 and isinstance(target := stmt.targets[0], ast.Name)
               and target.id in used & stable and isinstance(stmt.value, ast.Call)]
    if isinstance(value, ast.Call):
        creates.append(value)
    module = bindings(source.tree, source.path)[1]
    classes = {cls.name: cls for cls in source.tree.body if isinstance(cls, ast.ClassDef)
               and cls.name in module and cls.name not in local and not cls.decorator_list}
    owners = [classes[call.func.id] for call in creates if isinstance(call.func, ast.Name) and call.func.id in classes]
    return owners[0] if len(owners) == 1 else None


def constructor_dependency_passages(source, node, terms):
    cls = returned_constructor(source, node)
    if cls is None:
        return ()
    symbol = cls.name + ".__init__"
    init = definitions(source.tree).get(symbol)
    if (not isinstance(init, FUNCTION) or init.decorator_list
            or init.name not in bindings(cls, source.path)[1]
            or replaced_method(source.tree, init.name, float("inf"), cls.name)):
        return ()
    parameters = init.args.posonlyargs + init.args.args
    if not parameters:
        return ()
    receiver = parameters[0].arg
    dependencies = set()
    for statement in init.body:
        if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
            continue
        target = statement.targets[0]
        if (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                and target.value.id == receiver and terms.intersection(words(target.attr))
                and isinstance(call := statement.value, ast.Call) and isinstance(call.func, ast.Name)):
            dependencies.add(call.func.id)
    if len(dependencies) != 1:
        return ()
    group = local_helper_group(source, init, symbol, lambda name: name in dependencies, helper_limit=1)
    if len(group) != 2:
        return ()
    helper, _, body = group[1]
    first = cls.lineno if init is cls.body[int(ast.get_docstring(cls) is not None)] else init.lineno
    return ((helper, body.lineno, body.end_lineno, body.lineno),
            (symbol, first, init.end_lineno, init.lineno))


def add_delegated_source_context(query, question, result):
    if result.get("status") != "source_evidence" or result.get("search_intent") != "source" or _EXCLUSION.search(question):
        return result
    prose = operation_prose(question)
    forwarding = re.search(r"\b(?:forward\w*|delegat\w*)\b", prose, re.I)
    dependency = re.search(r"\b(?:relies on|depends on|rely on|depend on)\b", prose, re.I)
    if not (forwarding or dependency):
        return result
    terms = navigation_terms(question)
    excerpts = list(result["excerpts"])
    expanded = dict(result, excerpts=excerpts)
    for hit in result["excerpts"][:2]:
        source = query.cited_sources.get((hit["path"], hit["blob"]))
        name = hit.get("symbol")
        if source is None or source.tree is None or not name:
            continue
        node = definitions(source.tree).get(name)
        if (not isinstance(node, ast.FunctionDef) or node not in source.tree.body
                or node.decorator_list or not hit["start_line"] <= node.lineno <= node.end_lineno <= hit["end_line"]):
            continue
        spans = forwarded_receiver_passages(source, node, terms) if forwarding else ()
        if not spans and dependency:
            spans = constructor_dependency_passages(source, node, terms)
        pending = []
        for symbol, start, end, anchor in spans:
            if any(old["path"] == hit["path"] and old["blob"] == hit["blob"]
                   and old["start_line"] <= start and end <= old["end_line"] for old in excerpts):
                continue
            passage = source.cite(start, "implementation", end)
            passage.update(symbol=symbol, anchor_line=anchor, context_truncated=False)
            pending.append(passage)
        if pending and result_size(dict(expanded, excerpts=[*excerpts, *pending])) <= query.limit:
            excerpts.extend(pending)
            return expanded
    return result


def ordered_caller_context(source, anchor_name, earlier, later):
    """Require separate straight-line calls with distinct argument subjects."""
    defs = definitions(source.tree)
    if "." in anchor_name or len(defs) > 120:
        return ()
    callers = {
        name for name, kind, binding, target in source_links(source.tree)
        if kind == "call" and not binding and target == anchor_name and "." not in name
    }
    found = []
    for name in sorted(callers):
        node = defs[name]
        if node.decorator_list:
            continue
        earlier_slots = set()
        for statement in node.body:
            if isinstance(statement, (ast.Return, ast.Raise)):
                break
            if not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Call):
                continue
            call = statement.value
            if not isinstance(call.func, ast.Name) or call.func.id != anchor_name:
                continue
            arguments = list(enumerate(call.args))
            arguments.extend((kw.arg, kw.value) for kw in call.keywords if kw.arg is not None)
            if any(isinstance(arg, ast.Starred) for arg in call.args):
                continue
            argument_terms = [(slot, syntax_terms(arg)) for slot, arg in arguments]
            if any(slot in earlier_slots and terms & (later - earlier) and not terms & earlier
                   for slot, terms in argument_terms):
                found.append((name, node))
                break
            earlier_slots.update(slot for slot, terms in argument_terms
                                 if terms & (earlier - later) and not terms & later)
    return found if len(found) == 1 else ()


def receiver_writer_context(source, anchor_name, node, terms):
    """Find the unique sibling assigning a computed value to a requested field."""
    owner_name, _, _ = anchor_name.rpartition(".")
    owner = definitions(source.tree).get(owner_name)
    if not isinstance(owner, ast.ClassDef) or node not in owner.body:
        return ()
    if (owner.name not in bindings(source.tree, source.path)[1]
            or node.name not in bindings(owner, source.path)[1] or node.decorator_list):
        return ()
    params = node.args.posonlyargs + node.args.args
    if not params or params[0].arg not in bindings(node, source.path)[1]:
        return ()
    receiver = params[0].arg
    fields = {
        use.attr for use in local_nodes(node)
        if isinstance(use, ast.Attribute) and isinstance(use.ctx, ast.Load)
        and isinstance(use.value, ast.Name) and use.value.id == receiver
        and set(words(use.attr)) & terms
    }
    if not fields:
        return ()
    matches = []
    stable = bindings(owner, source.path)[1]
    for member in owner.body:
        if (not isinstance(member, ast.FunctionDef) or member is node or member.decorator_list
                or member.name not in stable):
            continue
        params = member.args.posonlyargs + member.args.args
        if not params or params[0].arg not in bindings(member, source.path)[1]:
            continue
        for statement in member.body:
            if isinstance(statement, (ast.Return, ast.Raise)):
                break
            if not (isinstance(statement, ast.Assign) and isinstance(statement.value, ast.Call)
                    and len(statement.targets) == 1):
                continue
            target = statement.targets[0]
            if (isinstance(target, ast.Attribute) and target.attr in fields
                    and isinstance(target.value, ast.Name) and target.value.id == params[0].arg):
                matches.append((owner_name + "." + member.name, member))
                break
    return matches if len(matches) == 1 else ()


def receiver_effects(source, node):
    """Collect assignments or method calls on a named receiver's fields."""
    params = node.args.posonlyargs + node.args.args
    if not params or params[0].arg not in bindings(node, source.path)[1]:
        return set()
    receiver = params[0].arg + "."
    return {
        name.removeprefix(receiver)
        for n in local_nodes(node)
        if (isinstance(n, ast.Call) or
            isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store))
        and (name := dotted(n.func if isinstance(n, ast.Call) else n)).startswith(receiver)
        and (not isinstance(n, ast.Call) or "." in name.removeprefix(receiver))
    }


def owner_methods(source, name, anchor):
    owner_name, _, _ = name.rpartition(".")
    owner = definitions(source.tree).get(owner_name)
    if (not isinstance(owner, ast.ClassDef) or owner not in source.tree.body or anchor not in owner.body
            or owner.name not in bindings(source.tree, source.path)[1]):
        return None, {}
    stable = bindings(owner, source.path)[1] - set(replaced_methods(source.tree, float("inf"), owner.name))
    if anchor.name not in stable:
        return None, {}
    return owner, {
        node.name: node for node in owner.body
        if isinstance(node, ast.FunctionDef) and node.name in stable and not node.name.startswith("__")
    }


def parallel_receiver_context(source, name, anchor, parts):
    """Match explicitly compared sibling method names and their common effect."""
    owner, methods = owner_methods(source, name, anchor)
    if not methods or anchor.decorator_list or len(parts) < 2:
        return ()
    subjects = [navigation_terms(part) for part in parts[:2]]
    leaf = set(words(anchor.name))
    if sum(part_title_match(leaf, terms) for terms in subjects) != 1:
        return ()
    other = subjects[1] if part_title_match(leaf, subjects[0]) else subjects[0]
    effects = receiver_effects(source, anchor)
    relation = set().union(*(navigation_terms(part) for part in parts[2:]))
    related = []
    for member in methods.values():
        if (member is anchor or member.decorator_list or
                not part_title_match(set(words(member.name)), other)):
            continue
        shared = effects & receiver_effects(source, member)
        if any("." in effect and (not relation or set(words(effect)) & relation) for effect in shared):
            related.append((owner.name + "." + member.name, member))
    return related if len(related) == 1 else ()


def persistence_receiver_context(source, name, anchor, subject, action):
    """Keep a named record's persisted and mutated state together."""
    owner, methods = owner_methods(source, name, anchor)
    if (not methods or owner.name not in query_identifiers(subject)
            or anchor.decorator_list or operation_words(anchor.name) != {"save"}):
        return ()
    body = code_text(source, anchor)
    if "save" not in operation_words(body):
        return ()
    terms = navigation_terms(action)
    if not re.search(r"\b(?:updat|merg|mutat|assign)\w*\b", action, re.I):
        return ()
    affected = []
    loaders = []
    for member in methods.values():
        if member is anchor:
            continue
        if not member.decorator_list:
            effects = receiver_effects(source, member)
            fields = {effect.partition(".")[0] for effect in effects}
            if len({field for field in fields if set(words(field)) & terms}) >= 2:
                affected.append(member)
        if ([dotted(d) for d in member.decorator_list] == ["classmethod"]
                and "classmethod" not in bindings(source.tree, source.path)[2] | bindings(owner, source.path)[2]
                and operation_words(member.name) == {"load"}):
            params = member.args.posonlyargs + member.args.args
            if params and params[0].arg in bindings(member, source.path)[1] and any(
                isinstance(n, ast.Return) and isinstance(n.value, ast.Call)
                and dotted(n.value.func) == params[0].arg for n in local_nodes(member)
            ) and "load" in operation_words(code_text(source, member)):
                loaders.append(member)
    if len(affected) != 1:
        return ()
    companions = [*loaders, *affected] if len(loaders) == 1 else affected
    return [(owner.name + "." + member.name, member) for member in companions]


def mapping_factory_context(source, name, validator, origin, validation):
    """Find a mapping-consuming factory of the same rejected record type."""
    owner, methods = owner_methods(source, name, validator)
    if (not methods or not contains_guarded_raise(validator)
            or not set(words(owner.name)) & navigation_terms(origin)):
        return ()
    detail = navigation_terms(validation) - {
        "duplicate", "validation", "validat", *words(owner.name),
    }
    if not any(isinstance(node, ast.If) and isinstance(node.body[0], ast.Raise)
               and detail & syntax_terms(node.test) for node in local_nodes(validator)):
        return ()
    imports, stable, _ = bindings(source.tree, source.path)
    if any(imports.get(dotted(d.func if isinstance(d, ast.Call) else d)) != "dataclasses.dataclass"
           for d in owner.decorator_list):
        return ()
    choices = []
    for node in source.tree.body:
        if (not isinstance(node, ast.FunctionDef) or node.name not in stable
                or node.decorator_list or not isinstance(node.body[-1], ast.Return)
                or sum(isinstance(stmt, ast.Return) for stmt in local_nodes(node)) != 1):
            continue
        result = node.body[-1].value
        if not isinstance(result, ast.Call) or dotted(result.func) != owner.name:
            continue
        _, local_stable, local = bindings(node, source.path)
        if owner.name in local:
            continue
        parameters = {p.arg for p in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)}
        if any(
            isinstance(item, ast.Subscript) and isinstance(item.ctx, ast.Load)
            and isinstance(item.value, ast.Name) and item.value.id in parameters & local_stable
            or isinstance(item, ast.Call) and isinstance(item.func, ast.Attribute)
            and item.func.attr == "get" and isinstance(item.func.value, ast.Name)
            and item.func.value.id in parameters & local_stable
            for item in ast.walk(result)
        ):
            choices.append((node.name, node))
    return choices if len(choices) == 1 else ()


def configured_lookup_context(source, constructor, key):
    """Connect a config producer to a lookup over its returned collection."""
    returned = constructor.body[-1]
    if (not isinstance(returned, ast.Return) or not isinstance(created := returned.value, ast.Call)
            or not isinstance(created.func, ast.Name) or not contains_guarded_raise(constructor)):
        return ()
    kind = created.func.id
    _, stable, _ = bindings(source.tree, source.path)
    if kind not in stable or kind in bindings(constructor, source.path)[2]:
        return ()
    definitions_ = definitions(source.tree)
    if not isinstance(definitions_.get(kind), ast.ClassDef):
        return ()
    collections = set()
    for kw in created.keywords:
        if kw.arg is None or not isinstance(kw.value, ast.Name):
            continue
        named = kw.value.id
        if (isinstance(assigned_value(constructor, named, returned.lineno, source.path), ast.List)
                and any(isinstance(n, ast.Call) and dotted(n.func) == named + ".append"
                        for n in local_nodes(constructor))):
            collections.add(kw.arg)
    if not collections:
        return ()
    choices = {}
    for fn in source.tree.body:
        if not isinstance(fn, ast.FunctionDef) or fn.name not in stable or fn.decorator_list:
            continue
        params = fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs
        config = {p.arg for p in params if dotted(p.annotation) == kind}
        param_names = {p.arg for p in params}
        if len(config) != 1:
            continue
        owner, = config
        unchanged = bindings(fn, source.path)[1]
        if owner not in unchanged:
            continue
        for loop in fn.body:
            if (not isinstance(loop, ast.For) or not isinstance(loop.target, ast.Name)
                    or not isinstance(loop.iter, ast.Attribute) or dotted(loop.iter.value) != owner
                    or loop.iter.attr not in collections or loop.target.id not in unchanged):
                continue
            field = loop.target.id + "." + key
            for stmt in loop.body:
                if (not isinstance(stmt, ast.If) or not isinstance(compare := stmt.test, ast.Compare)
                        or len(compare.ops) != 1 or not isinstance(compare.ops[0], ast.Eq)
                        or len(stmt.body) != 1 or not isinstance(stmt.body[0], ast.Return)
                        or dotted(stmt.body[0].value) != loop.target.id):
                    continue
                left, right = dotted(compare.left), dotted(compare.comparators[0])
                if (left == field and right in param_names & unchanged - config
                        or right == field and left in param_names & unchanged - config):
                    choices[fn.name] = fn
    return tuple(choices.items()) if len(choices) == 1 else ()


def add_verified_relationship_context(query, question, result):
    if (result.get("status") != "source_evidence" or result.get("search_intent") != "source"
            or _EXCLUSION.search(question)):
        return result
    parts = source_parts(question)
    comparison = re.match(r"\s*compare\b", question, re.I)
    trace = navigation_parts(question, ())
    mapping = (trace and re.search(r"\bmapping\b.+\bconstruct\w*\b", trace[0], re.I)
               and re.match(r"\s*validat\w*\b", trace[1], re.I))
    lookup = (len(parts) > 1 and re.search(r"\b(?:resolv|look\s+up)\w*\b[^?;]*\bname\b", parts[0], re.I)
              and any(re.search(r"\bconfig(?:uration)?\b.*\b(?:reject|validat)\w*\b", part, re.I)
                      for part in parts[1:]))
    if len(parts) != 2 and not (comparison or mapping or lookup):
        return result
    order = re.search(r"\bafter\s+(.+)", parts[0], re.I) if len(parts) == 2 else None
    writer = (re.search(r"\b(?:record|store|assign|updat|set)\w*\s+(?:a\s+|the\s+)?(?:fresh|new)\s+(.+)",
                        parts[1], re.I) if len(parts) == 2 else None)
    persistence = len(parts) == 2 and re.search(r"\bpersistence\b", parts[0], re.I)
    if not (order or writer or comparison or persistence or mapping or lookup):
        return result
    if order:
        before, after = navigation_terms(order[1]), navigation_terms(parts[0][:order.start()])
    if writer:
        # The final noun identifies the field being assigned. Earlier words
        # can describe the enclosing state and are not interchangeable fields.
        field = re.search(r"\w+(?=\W*$)", writer[1])
        if not field:
            return result
        field_terms = set(words(field[0]))
    excerpts = result["excerpts"]
    for hit in excerpts[:2]:
        source = query.cited_sources.get((hit["path"], hit["blob"]))
        name = hit.get("symbol")
        if not source or source.tree is None or not name or hit.get("context_truncated"):
            continue
        anchor = definitions(source.tree).get(name)
        if (not isinstance(anchor, FUNCTION)
                or not hit["start_line"] <= anchor.lineno <= anchor.end_lineno <= hit["end_line"]):
            continue
        related = ordered_caller_context(source, name, before, after) if order else ()
        if not related and writer:
            related = receiver_writer_context(source, name, anchor, field_terms)
        if not related and comparison:
            related = parallel_receiver_context(source, name, anchor, parts)
        if not related and persistence:
            related = persistence_receiver_context(source, name, anchor, *parts)
        if not related and mapping:
            related = mapping_factory_context(source, name, anchor, *trace)
        if not related and lookup:
            related = configured_lookup_context(source, anchor, "name")
        pending = []
        for symbol, node in related:
            first = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
            if any(other["path"] == hit["path"] and other["blob"] == hit["blob"]
                   and other["start_line"] <= first <= node.end_lineno <= other["end_line"]
                   for other in excerpts):
                continue
            passage = source.cite(first, "implementation", node.end_lineno)
            passage.update(symbol=symbol, anchor_line=node.lineno, context_truncated=False)
            pending.append(passage)
        if pending:
            expanded = dict(result, excerpts=[*excerpts, *pending])
            if result_size(expanded) <= query.limit:
                return expanded
    return result


def bound_stop_predicate(ranked, question):
    """Choose a local boolean rule whose result controls a terminating handler."""
    if not re.search(r"\buses?\s+it\s+to\s+(?:stop|exit|reject)\b", question, re.I):
        return ()
    parts = source_parts(question)
    if (len(parts) != 2 or not re.search(r"\b(?:rule|predicate)\b", parts[0], re.I)
            or not re.search(r"\buses?\s+it\s+to\s+(?:stop|exit|reject)\b", parts[1], re.I)):
        return ()
    subjects = request(parts[0])[2] - {"rule", "predicate", "selection"}
    if len(subjects) < 2:
        return ()
    synchronous = re.search(r"\bsynchronous\b", parts[1], re.I)
    found = {}
    for (path, name), (_, src, caller, _, _) in ranked[:24]:
        if (not isinstance(caller, FUNCTION) or caller not in src.tree.body
                or caller.decorator_list or synchronous and not isinstance(caller, ast.FunctionDef)):
            continue
        _, stable, _ = bindings(src.tree, src.path)
        if name not in stable:
            continue
        local = bindings(caller, src.path)[2]
        defs = definitions(src.tree)
        for handler in local_nodes(caller):
            if not isinstance(handler, ast.ExceptHandler) or not handler.name:
                continue
            for branch in handler.body:
                if (not isinstance(branch, ast.If)
                        or not isinstance(branch.body[0], (ast.Raise, ast.Return))):
                    continue
                for call in ast.walk(branch.test):
                    if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name)
                            or call.func.id not in stable or call.func.id in local
                            or not any(dotted(arg) == handler.name for arg in call.args)):
                        continue
                    predicate = defs.get(call.func.id)
                    if (not isinstance(predicate, ast.FunctionDef) or predicate.decorator_list
                            or predicate not in src.tree.body or predicate is caller):
                        continue
                    returns = [node.value for node in local_nodes(predicate) if isinstance(node, ast.Return)]
                    if (not all(isinstance(value, ast.Constant) and type(value.value) is bool
                                for value in returns) or {value.value for value in returns} != {True, False}):
                        continue
                    terms = set(words(predicate.name))
                    terms.update(word for node in local_nodes(predicate)
                                 if isinstance(node, (ast.Name, ast.Attribute)) for word in words(dotted(node)))
                    if subjects <= terms:
                        found[path, name, predicate.name] = [(predicate.name, src, predicate), (name, src, caller)]
                        if len(found) > 1:
                            return ()
    return next(iter(found.values())) if found else ()


def branch_features(branch):
    """Collect identifier and comparison-operand words from the same block."""
    terms = set()
    for node in local_nodes(ast.Module(body=[branch], type_ignores=[])):
        if isinstance(node, (ast.Name, ast.Attribute)):
            terms.update(words(dotted(node)))
        elif isinstance(node, ast.Compare):
            for item in (node.left, *node.comparators):
                if isinstance(item, ast.Constant) and isinstance(item.value, str) and item.value.isidentifier():
                    terms.update(words(item.value))
    return terms


def connected_body_pair(ranked, question):
    """Keep requested blocks together when one directly calls the other."""
    if not re.search(r"\b(?:together|same\s+(?:function|routine))\b", question, re.I):
        return ()
    parts = source_parts(_REQUEST_PREAMBLE.sub("", question))
    if len(parts) != 2:
        return ()
    wanted = []
    for part in parts:
        terms = navigation_terms(re.sub(r"(?<=\w)-level\b", "", part, flags=re.I))
        builds = bool(terms & {"construction", "construct"})
        terms -= {"construction", "construct"}
        average = {word for word in terms if word.startswith("averag")}
        if average:
            terms = (terms - average) | {"mean"}
        if len(terms) < 2:
            return ()
        wanted.append((terms, builds))
    groups = []
    for (_, name), (_, src, parent, _, _) in ranked[:24]:
        if (not isinstance(parent, ast.FunctionDef) or parent not in src.tree.body
                or parent.decorator_list or parent.end_lineno - parent.lineno > 180):
            continue
        if name not in bindings(src.tree, src.path)[1]:
            continue
        stable = bindings(parent, src.path)[1]
        children = {
            node.name: node for node in parent.body
            if isinstance(node, ast.FunctionDef) and node.name in stable and not node.decorator_list
        }
        if not children:
            continue
        for outer in local_nodes(parent):
            if not isinstance(outer, ast.If) or (isinstance(outer.test, ast.Constant) and not outer.test.value):
                continue
            outer_terms = branch_features(outer)
            local_body = tuple(local_nodes(ast.Module(body=outer.body, type_ignores=[])))
            calls = [n for n in local_body if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Name) and n.func.id in children]
            if not calls:
                continue
            assigned = {n.id for n in local_body if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
            for i, (terms, builds) in enumerate(wanted):
                if not terms <= outer_terms:
                    continue
                built = {name for name in assigned if set(words(name)) & terms}
                called = {
                    call.func.id for call in calls
                    if not builds or any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in built
                                         for arg in (*call.args, *(kw.value for kw in call.keywords))
                                         for n in ast.walk(arg))
                }
                child_terms, child_builds = wanted[1 - i]
                if child_builds:
                    continue
                if any(child_terms <= branch_features(inner)
                       for helper in called for inner in local_nodes(children[helper])
                       if isinstance(inner, ast.If) and not (
                           isinstance(inner.test, ast.Constant) and not inner.test.value)):
                    groups.append((name, src, parent))
                    break
            if groups and groups[-1][2] is parent:
                break
        if len(groups) > 1:
            return ()
    return groups if len(groups) == 1 else ()


def positive_field_group(ranked, origin, fields):
    """Resolve configuration precedence to the validated class and its fields."""
    wanted = [{*words(part)} - STOP for part in re.split(r"\s+and\s+|,\s*", fields)]
    if not all(wanted):
        return ()
    origin_terms = navigation_terms(origin)
    groups = {}
    for (_, name), (_, src, load, _, _) in ranked[:24]:
        if (not isinstance(load, ast.FunctionDef) or load not in src.tree.body
                or load.decorator_list or not (origin_terms & (
                    title_name_features(name)[0] | set(words(str(src.path)))))):
            continue
        imports, stable, _ = bindings(src.tree, src.path)
        local = bindings(load, src.path)[2]
        if load.name not in stable:
            continue
        branches = [node for node in load.body if isinstance(node, ast.If)]
        if not branches or "config" not in branch_features(ast.Expr(value=branches[0].test)):
            continue
        first_returns = [node.value for node in local_nodes(branches[0]) if isinstance(node, ast.Return)]
        later_returns = [node.value for branch in branches[1:] for node in local_nodes(branch)
                         if isinstance(node, ast.Return)]
        for cls in src.tree.body:
            if not isinstance(cls, ast.ClassDef) or cls.name not in stable - local or cls.decorator_list:
                continue
            models = {f"{cls.name}.model_validate", cls.name}
            def validates(result):
                return result is not None and any(
                    isinstance(call, ast.Call) and dotted(call.func) in models for call in ast.walk(result)
                )
            if not any(map(validates, first_returns)) or not any(map(validates, later_returns)):
                continue
            members = {n.target.id for n in cls.body if isinstance(n, ast.AnnAssign)
                       and isinstance(n.target, ast.Name) and dotted(n.annotation) == "int"}
            covered = set()
            class_bound = bindings(cls, src.path)[2]
            for fn in cls.body:
                if not isinstance(fn, ast.FunctionDef) or len(fn.args.args) < 2:
                    continue
                param = fn.args.args[1].arg
                if not rejects_numeric_bound(fn, set(words(param)), "below", 1, words):
                    continue
                for deco in fn.decorator_list:
                    if not isinstance(deco, ast.Call):
                        continue
                    head, dot, tail = dotted(deco.func).partition(".")
                    if head in class_bound or imports.get(head, "") + dot + tail != "pydantic.field_validator":
                        continue
                    covered.update(arg.value for arg in deco.args if isinstance(arg, ast.Constant)
                                   and isinstance(arg.value, str) and arg.value in members)
            if all(any(part <= set(words(field)) for field in covered) for part in wanted):
                groups[str(src.path), name, cls.name] = [(cls.name, src, cls), (name, src, load)]
                if len(groups) > 1:
                    return ()
    return next(iter(groups.values())) if groups else ()


def typed_collection_group(ranked, origin, destination):
    """Resolve item validation and enclosing collection checks by annotation."""
    origin_terms = navigation_terms(origin) - {"identity", "validation", "validat"}
    destination_terms = navigation_terms(destination)
    groups = {}
    for (_, symbol), (_, src, validator, _, _) in ranked[:24]:
        owner_name = symbol.rpartition(".")[0]
        if not destination_terms & set(words(owner_name)) or not isinstance(validator, ast.FunctionDef):
            continue
        owner, methods = owner_methods(src, symbol, validator)
        if not methods or validator.decorator_list or not validator.args.args:
            continue
        receiver = validator.args.args[0].arg
        ann = {
            node.target.id: node.annotation for node in owner.body
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
        }
        _, module_stable, _ = bindings(src.tree, src.path)
        for loop in validator.body:
            if not isinstance(loop, ast.For) or not isinstance(loop.target, ast.Name):
                continue
            if not isinstance(loop.iter, ast.Attribute) or dotted(loop.iter.value) != receiver:
                continue
            annotation = ann.get(loop.iter.attr)
            if not isinstance(annotation, ast.Subscript):
                continue
            types = {node.id for node in ast.walk(annotation.slice)
                     if isinstance(node, ast.Name) and node.id in module_stable}
            if len(types) != 1:
                continue
            item_type, = types
            if not origin_terms & set(words(item_type)):
                continue
            item = loop.target.id
            for stmt in loop.body:
                if (not isinstance(stmt, ast.Expr) or not isinstance(call := stmt.value, ast.Call)
                        or not isinstance(call.func, ast.Attribute) or dotted(call.func.value) != item
                        or call.args or call.keywords):
                    continue
                source_name = item_type + "." + call.func.attr
                check = definitions(src.tree).get(source_name)
                if not isinstance(check, ast.FunctionDef) or check.decorator_list:
                    continue
                record, local_methods = owner_methods(src, source_name, check)
                if not local_methods or not contains_guarded_raise(check):
                    continue
                keys = {"id", "protocol"} & destination_terms
                guarded = [branch for branch in loop.body if isinstance(branch, ast.If)
                           and isinstance(branch.body[0], ast.Raise)]
                duplicates = set()
                for branch in guarded:
                    test = branch.test
                    if (isinstance(test, ast.Compare) and len(test.ops) == 1
                            and isinstance(test.ops[0], ast.In)
                            and isinstance(test.left, ast.Attribute) and dotted(test.left.value) == item):
                        duplicates.add((dotted(test.left), dotted(test.comparators[0])))
                if not any(
                    isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and len(n.value.args) == 1
                    and any(dotted(n.value.func) == seen + ".add" and dotted(n.value.args[0]) == key
                            for key, seen in duplicates) for n in loop.body
                ):
                    continue
                if keys and not keys <= set().union(*(branch_features(branch) for branch in guarded)):
                    continue
                if not any(
                    isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotEq)
                    and isinstance(node.left, ast.Attribute) and isinstance(node.comparators[0], ast.Attribute)
                    and node.left.attr == node.comparators[0].attr
                    and {dotted(node.left.value), dotted(node.comparators[0].value)} == {receiver, item}
                    for branch in guarded for node in ast.walk(branch.test)
                ):
                    continue
                groups[str(src.path), symbol, source_name] = [(item_type, src, record), (symbol, src, validator)]
                if len(groups) > 1:
                    return ()
    return next(iter(groups.values())) if groups else ()


def convenience_caller_group(query, revision, scope, request_name, question):
    """Resolve named convenience code, its local getter and its payload caller."""
    parts = source_parts(question)
    if (len(parts) != 2 or not re.search(r"\bconvenience\s+(?:route|wrapper)\b", parts[1], re.I)
            or request_name not in query_identifiers(parts[1])):
        return ()
    terms = navigation_terms(parts[0]) - {"metadata", "context"}
    if not terms or not re.search(r"\b(?:metadata|context)\b", parts[0], re.I):
        return ()
    bound = unique_indexed_callable(query, request_name)
    if not bound:
        return ()
    wrapper_name, source, wrapper = bound
    if wrapper.decorator_list or wrapper not in source.tree.body:
        return ()
    body = wrapper.body[int(ast.get_docstring(wrapper) is not None):]
    if (len(body) != 1 or not isinstance(body[0], (ast.Expr, ast.Return))
            or not isinstance(call := body[0].value, ast.Call) or not isinstance(call.func, ast.Attribute)
            or not isinstance(getter_call := call.func.value, ast.Call)):
        return ()
    try:
        getter_source, getter = target_for_call(query, source, getter_call, cite_bindings=False)
    except Stop:
        return ()
    if getter_source is not source or not isinstance(getter.body[-1], ast.Return):
        return ()
    receiver = dotted(getter.body[-1].value)
    stable = bindings(source.tree, source.path)[1]
    if (len(getter.body) != 1 or not receiver
            or not local_instance_method(source, receiver, call.func.attr, call.lineno, stable)):
        return ()
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        paths = call_candidate_paths(db, params, request_name, terms)
    query.prepare(paths)
    found = {}
    for path in paths:
        caller_source = query.load(path)
        if not caller_source or not caller_source.tree:
            continue
        for name, node in definitions(caller_source.tree).items():
            if not isinstance(node, FUNCTION) or node.decorator_list:
                continue
            if not terms & (set(words(path)) | set(words(name))):
                continue
            for invoke in local_nodes(node):
                if (not isinstance(invoke, ast.Call) or dotted(invoke.func).rsplit(".", 1)[-1] != request_name
                        or not any(kw.arg in {"metadata", "context"} and isinstance(kw.value, ast.Dict)
                                   for kw in invoke.keywords)):
                    continue
                try:
                    dest, fn = target_for_call(query, caller_source, invoke, cite_bindings=False)
                except Stop:
                    continue
                if dest is source and fn is wrapper:
                    found[path, name] = (name, caller_source, node)
                    if len(found) > 1:
                        return ()
    return [next(iter(found.values())), (getter.name, source, getter), bound] if found else ()


def data_builder_plan(question):
    parts = source_parts(question)
    if len(parts) != 2:
        return None
    first = re.search(r"\b(?:generat|creat|build)\w*\s+(.+)", parts[0], re.I)
    second = re.match(r"\s*(?:place|set|populate)\s+(?:the\s+)?(one|two|three|four|five|[1-5])\s+(.+)",
                      parts[1], re.I)
    if not first or not second:
        return None
    produce = set(words(first[1])) - STOP
    place = set(words(second[2])) - STOP
    if not (2 <= len(produce) <= 5 and 2 <= len(place) <= 5):
        return None
    numbers = dict(zip(("one", "two", "three", "four", "five"), range(1, 6), strict=True))
    count = int(second[1]) if second[1].isdigit() else numbers[second[1].lower()]
    return produce, place, count


def data_builder_kind(source, node, produce, place, count):
    if (node.decorator_list or not isinstance(node.body[-1], ast.Return)
            or sum(isinstance(item, ast.Return) for item in local_nodes(node)) != 1):
        return None
    returned = node.body[-1]
    value = returned.value
    if value is None:
        return None
    names = set(words(node.name))
    if names & produce and isinstance(value, ast.Dict):
        for key, item in zip(value.keys, value.values, strict=True):
            if not (isinstance(key, ast.Constant) and isinstance(key.value, str)
                    and isinstance(item, ast.Name) and isinstance(
                        assigned_value(node, item.id, returned.lineno, source.path), ast.Call)):
                continue
            if produce <= names | set(words(key.value)):
                return "produce"
    if not names & place:
        return None
    writes = {}
    for stmt in node.body[:-1]:
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            continue
        target, = stmt.targets
        if (isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name)
                and isinstance(stmt.value, ast.Constant) and type(stmt.value.value) in (int, float)
                and stmt.value.value != 0
                and any(isinstance(part, ast.Slice) for part in ast.walk(target.slice))):
            writes.setdefault(target.value.id, []).append(target.slice)
    for name, slices in writes.items():
        if (len(slices) == count and len({ast.dump(node) for node in slices}) == count
                and place <= names | set(words(name))
                and isinstance(assigned_value(node, name, returned.lineno, source.path), ast.Call)
                and any(isinstance(use, ast.Name) and use.id == name for use in ast.walk(value))):
            return "place"
    return None


def paired_data_builders(query, revision, scope, plan):
    produce, place, count = plan
    terms = " OR ".join(f'"{word}"' for word in sorted(produce | place))
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        rows = ranked_candidates(db, params, f"name : ({terms})", 16, "definition",
                                 role="implementation", unique_symbols=True, include_body=False)
    query.prepare(os.fsdecode(row[0]) for row in rows)
    matches = {}
    for raw_path, oid, _, name, start, _, _ in rows:
        path = os.fsdecode(raw_path)
        src = query.load(path)
        node = definitions(src.tree).get(name) if src and src.tree else None
        if (not isinstance(node, ast.FunctionDef) or node not in src.tree.body or node.lineno != start
                or src.entry.oid != oid or node.name not in bindings(src.tree, src.path)[1]):
            continue
        kind = data_builder_kind(src, node, produce, place, count)
        if kind:
            matches.setdefault(path, {}).setdefault(kind, []).append((name, src, node))
    pairs = [v["produce"] + v["place"] for v in matches.values()
             if len(v.get("produce", ())) == len(v.get("place", ())) == 1]
    return pairs[0] if len(pairs) == 1 else ()


def policy_comparisons(source, member, where):
    params = member.args.posonlyargs + member.args.args
    if not params:
        return ()
    stable = bindings(member, source.path)[1]
    receiver = params[0].arg
    if receiver not in stable:
        return ()
    out = set()
    for comparison in where:
        if not (isinstance(comparison, ast.Compare) and len(comparison.ops) == 1
                and isinstance(comparison.ops[0], (ast.Gt, ast.GtE, ast.Lt, ast.LtE))):
            continue
        left, right = comparison.left, comparison.comparators[0]
        if isinstance(left, ast.Attribute):
            left, right = right, left
        if (isinstance(left, ast.Name) and left.id in stable
                and left.id in {p.arg for p in (*params[1:], *member.args.kwonlyargs)}
                and isinstance(right, ast.Attribute) and dotted(right.value) == receiver):
            out.add(left.id)
    return out


def paired_policy_context(query, rows, question):
    parts = source_parts(question)
    if (len(parts) != 2 or not re.search(r"\bthresholds?\b.*\breject\w*\b", parts[0], re.I)
            or not (count := re.search(r"\bby\s+([^?.,]+\bcount)\b", parts[1], re.I))):
        return ()
    origins = tuple(navigation_terms(part) for part in parts)
    count_terms = set(words(count[1]))
    paths = {}
    for raw, oid, _, name, *_ in rows:
        owner = name.rpartition(".")[0]
        if owner:
            roles = paths.setdefault(os.fsdecode(raw), (oid, set()))[1]
            roles.update(i for i, terms in enumerate(origins) if terms & set(words(owner)))
    eligible = [path for path, (_, roles) in paths.items() if roles == {0, 1}]
    if len(eligible) > 6:
        return ()
    query.prepare(eligible)
    groups = []
    for path in eligible:
        src = query.load(path)
        if not src or not src.tree or src.entry.oid != paths[path][0]:
            continue
        predicates = [[], []]
        for name, node in definitions(src.tree).items():
            if not isinstance(node, ast.FunctionDef) or node.decorator_list:
                continue
            owner, methods = owner_methods(src, name, node)
            if not methods:
                continue
            terms = set(words(owner.name))
            local = tuple(local_nodes(node))
            failures = [branch.test for branch in local if isinstance(branch, ast.If)
                        and isinstance(branch.body[0], ast.Return)
                        and isinstance(branch.body[0].value, ast.Constant) and branch.body[0].value.value is False]
            if terms & origins[0] and policy_comparisons(src, node, failures):
                predicates[0].append((owner.name, (name, src, node)))
            returns = [ret.value for ret in local if isinstance(ret, ast.Return)]
            if terms & origins[1] and any(count_terms <= set(words(param))
                                          for param in policy_comparisons(src, node, returns)):
                predicates[1].append((owner.name, (name, src, node)))
        for (left, a), (right, b) in product(*predicates):
            bundled = any(isinstance(cls, ast.ClassDef) and {left, right} <= {
                dotted(n.annotation) for n in cls.body if isinstance(n, ast.AnnAssign)
            } for cls in src.tree.body)
            if left != right and bundled:
                groups.append([a, b])
                if len(groups) > 1:
                    return ()
    return groups[0] if groups else ()


def symbol_anchored_source(revision, question, symbols, scope, max_bytes):
    """Use exact definitions for navigation, and the question for excerpt selection."""
    fields = dict(
        link=None, server_version=__version__, retrieval_route="symbol_anchored_source",
        search_intent="source", source_mode="committed_snapshot", runtime_verified=False,
        test_relationship_verified=False, coverage_complete=False,
    )
    query = SourceContextQuery(
        revision.config, revision.repo, revision.sha, scope, max_bytes, revision=revision,
    )
    resolved = find_symbols_at(revision, symbols, scope=scope, limit=1)
    unresolved = [
        name for name, result in resolved.items()
        if result["truncated"] or len(result["matches"]) != 1
    ]
    if unresolved:
        return query.finish("insufficient_evidence", "Requested symbols absent or ambiguous in this snapshot and scope.",
                            unresolved_symbols=unresolved, **fields)
    hits = [result["matches"][0] for result in resolved.values()]
    if any(is_test_path(os.fsencode(hit["path"])) for hit in hits):
        return query.finish("insufficient_evidence", "Use a test-source question to retrieve test definitions.", **fields)
    with query.batch_blobs():
        group = [indexed_callable(query, hit) or indexed_owner(query, hit) for hit in hits]
    if not all(group):
        return query.finish("insufficient_evidence", "The symbol index did not match the committed definitions.",
                            **fields)
    entries = list({(str(src.path), name): (name, src, node) for name, src, node in group}.values())
    reason = "Committed definitions for the requested symbols. Inspect the code to assess the behavior in the question."
    for entry in entries:
        add_bound_source(query, entry, "implementation", include_decorators=True)
    result = query.finish("source_evidence", reason, **fields)
    if result["status"] != "budget_exceeded":
        return result
    query.excerpts.clear()
    operations, _, topics, _ = request(question)
    allowance = max_bytes // len(entries)
    for name, src, node in entries:
        lo, hi = window(src, node, topics, operations, allowance)
        if lo == node.lineno:
            lo = min([lo, *(decorator.lineno for decorator in node.decorator_list)])
        query.add(src, lo, "implementation", hi)
        query.excerpts[-1].update(
            symbol=name, anchor_line=lo,
            context_truncated=lo > node.lineno or hi < node.end_lineno,
        )
    return query.finish("source_evidence", reason, **fields)


def retain_projection_definitions(query, result, max_bytes):
    """Keep the schema needed to interpret an admitted record projection.

    Lexical novelty cannot establish whether omitted constructor arguments have
    defaults. Reuse the static projection binding rather than admitting nearby
    classes merely because their names appear in the same file.
    """
    if result.get("status") != "source_evidence" or result.get("search_intent") != "source":
        return result
    excerpts = list(result["excerpts"])
    for hit in result["excerpts"]:
        if hit["role"] != "implementation" or hit.get("context_truncated"):
            continue
        source = query.cited_sources.get((hit["path"], hit["blob"]))
        if source is None or source.tree is None:
            continue
        method = definitions(source.tree).get(hit.get("symbol", ""))
        if not isinstance(method, ast.FunctionDef):
            continue
        constructors = {dotted(node.func) for node in local_nodes(method) if isinstance(node, ast.Call)}
        for record in source.tree.body:
            if not isinstance(record, ast.ClassDef) or record.name not in constructors:
                continue
            bound = record_projection_group(source, record, set(), selected_method=method)
            if not bound:
                continue
            last_field, _, _ = bound
            first = min([record.lineno, *(d.lineno for d in record.decorator_list)])
            if any(other["path"] == hit["path"] and other["blob"] == hit["blob"]
                   and other["start_line"] <= first and other["end_line"] >= last_field
                   for other in excerpts):
                continue
            schema = source.cite(first, "implementation", last_field)
            schema.update(symbol=record.name, anchor_line=record.lineno, context_truncated=False,
                          relationship_hint="bound_record_projection_schema; runtime dispatch unverified")
            excerpts.append(schema)
    expanded = dict(result, excerpts=excerpts)
    if result_size(expanded) <= max_bytes:
        return expanded
    fields = {key: result[key] for key in (
        "link", "server_version", "retrieval_route", "search_intent", "source_mode",
        "runtime_verified", "test_relationship_verified", "coverage_complete",
    ) if key in result}
    query.excerpts.clear()
    return query.finish("budget_exceeded", "The projection and required field declarations exceed max_bytes.", **fields)


def hinted_source_rows(query, symbols):
    """Nominate exact definitions and committed, statically bound neighbors."""
    if not symbols:
        return ()
    resolved = find_symbols_at(query.rev, symbols, scope=query.scope, limit=1)
    anchors = {}
    with query.batch_blobs():
        for result in resolved.values():
            if result["truncated"] or len(result["matches"]) != 1:
                continue
            hit = result["matches"][0]
            if is_test_path(os.fsencode(hit["path"])):
                continue
            if entry := (indexed_callable(query, hit) or indexed_owner(query, hit)):
                name, source, node = entry
                anchors[str(source.path), name] = entry
        if not anchors:
            return ()
        seeds = [(os.fsencode(path), source.entry.oid, "definition", name,
                  node.lineno, node.end_lineno, "") for (path, name), (_, source, node) in anchors.items()]
        with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
            rows = linked_definitions(db, params, seeds)
        neighbors = {}
        for raw, oid, _, name, line, *_ in rows[:8]:
            if is_test_path(raw):
                continue
            path = os.fsdecode(raw)
            source = query.load(path)
            if source and source.tree and source.entry.oid == oid:
                node = definitions(source.tree).get(name)
                if isinstance(node, FUNCTION) and node.lineno == line:
                    neighbors[path, name] = source
        linked = set()
        for key, (_, source, node) in anchors.items():
            if isinstance(node, FUNCTION):
                linked.update(context_call_direction(key, source, neighbors))
    return merge_discovery(seeds, [row for row in rows
                                   if (os.fsdecode(row[0]), row[3]) in linked])


_REGISTRATION_LOCATION = re.compile(
    r"\s*where\s+is\s+(?:the\s+)?`?(?P<key>[A-Za-z_]\w*(?:-[A-Za-z0-9_]+)*)`?"
    r"\s+registered(?P<factory>\s+in\s+(?:the\s+)?(?:runtime\s+)?(?:factory|builder))?[.?!]?\s*",
    re.I,
)


def registration_write(source, node, key):
    """Check a direct keyed write into the caller's mapping."""
    if not isinstance(node, ast.FunctionDef) or node.decorator_list:
        return False
    args = [*node.args.posonlyargs, *node.args.args]
    statements = [stmt for stmt in node.body if not isinstance(stmt, (ast.Import, ast.ImportFrom))]
    if ast.get_docstring(node) is not None:
        statements = statements[1:]
    if len(args) != 1 or len(statements) != 1 or args[0].arg not in bindings(node, source.path)[1]:
        return False
    statement = statements[0]
    if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
        return False
    target = statement.targets[0]
    return (
        isinstance(target, ast.Subscript) and dotted(target.value) == args[0].arg
        and isinstance(target.slice, ast.Constant) and target.slice.value == key
        and isinstance(statement.value, ast.Call)
    )


def registration_factory(node, writer):
    """Require a fresh dictionary, a direct call passing it, and its return."""
    if not isinstance(node, ast.FunctionDef) or node.decorator_list:
        return False
    body = node.body[int(ast.get_docstring(node) is not None):]
    if len(body) != 3:
        return False
    assign, invoke, returned = body
    return (
        isinstance(assign, ast.Assign) and len(assign.targets) == 1
        and isinstance(target := assign.targets[0], ast.Name)
        and isinstance(assign.value, ast.Dict)
        and isinstance(invoke, ast.Expr) and isinstance(call := invoke.value, ast.Call)
        and dotted(call.func).rsplit(".", 1)[-1] == writer
        and len(call.args) == 1 and not call.keywords and dotted(call.args[0]) == target.id
        and isinstance(returned, ast.Return) and dotted(returned.value) == target.id
    )


def registration_location(query, claim, hints):
    key = claim["key"]
    with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
        lexical = ranked_candidates(db, params, f'body : "{key}"', 25,
                                    role="implementation", unique_symbols=True, include_body=False)
    if len(lexical) > 24:
        return ()
    rows = merge_discovery(hinted_source_rows(query, hints), lexical)
    writers = {}
    with query.batch_blobs():
        for path, oid, kind, name, line, end, _ in rows:
            source = query.load(os.fsdecode(path))
            node = definitions(source.tree).get(name) if source and source.tree else None
            if (node is not None and source.entry.oid == oid
                    and (node.lineno == line if kind == "definition" else node.lineno <= end and line <= node.end_lineno)
                    and registration_write(source, node, key)):
                writers[str(source.path), name] = (name, source, node)
        if len(writers) != 1:
            return ()
        writer_key, entry = next(iter(writers.items()))
        if not claim["factory"]:
            return (entry,)
        seeds = [row for row in rows if (os.fsdecode(row[0]), row[3]) == writer_key]
        with revision_snapshot(query.rev, query.scope, 1, include_failures=False) as (db, params, _):
            callers = linked_definitions(db, params, seeds)
        if len(callers) > 12:
            return ()
        matches = {}
        for raw, oid, _, name, line, *_ in callers:
            path = os.fsdecode(raw)
            if is_test_path(raw):
                continue
            source = query.load(path)
            node = definitions(source.tree).get(name) if source and source.tree else None
            if (node is not None and source.entry.oid == oid and node.lineno == line
                    and registration_factory(node, entry[2].name)
                    and context_call_direction((path, name), source, {writer_key: entry[1]}).get(writer_key)
                    == "called_by_anchor"):
                matches[path, name] = (name, source, node)
        if len(matches) == 1:
            return entry, next(iter(matches.values()))
    return ()


def source_search(revision, question, scope, max_bytes, *, restrict_write_discovery=True,
                  search_intent=None, named_test=None, allow_prepared=True, symbol_hints=()):
    with ExitStack() as batch_lifetime:
        q = SourceContextQuery(revision.config, revision.repo, revision.sha, scope, max_bytes,
                               revision=revision, batch_lifetime=batch_lifetime)
        q.requirement_evidence = {}
        q.requirement_count = 0
        from .prepared_ranking import PreparedRankMismatch

        try:
            result = _source_search(q, revision, question, scope, max_bytes,
                                    restrict_write_discovery=restrict_write_discovery,
                                    search_intent=search_intent, named_test=named_test,
                                    allow_prepared=allow_prepared, symbol_hints=symbol_hints)
        except PreparedRankMismatch:
            return source_search(revision, question, scope, max_bytes,
                                 restrict_write_discovery=restrict_write_discovery,
                                 search_intent=search_intent, named_test=named_test,
                                 allow_prepared=False, symbol_hints=symbol_hints)
        if getattr(q, "semantic_answer", False):
            return result
        result = adjacent_source_context(q.cited_sources, question, result, max_bytes)
        result = add_linked_source_context(q, question, result)
        result = add_delegated_source_context(q, question, result)
        result = add_verified_relationship_context(q, question, result)
        result = retain_cited_decorators(q.cited_sources, result, max_bytes)
        result = retain_source_separators(q.cited_sources, result, max_bytes)
        result = append_requirement_evidence(q, result, max_bytes)
        return retain_projection_definitions(q, result, max_bytes)


def _source_search(q, revision, question, scope, max_bytes, *, restrict_write_discovery,
                   search_intent, named_test, allow_prepared=True, symbol_hints=()):
    search_intent = search_intent or intent(question)
    module_level = requested_file(revision) is not None and bool(
        re.search(r"\bmodule[- ]level\b", operation_prose(question), re.I)
    )
    hints = set()
    if search_intent == "source":
        question, purpose = split_trailing_purpose(question)
        hint_words = set(words(purpose)) - STOP - DESCRIPTORS - {"see"}
        hints = set(sorted(word for word in hint_words if not operation_words(word))[:12])
    placeholder_pair = re.fullmatch(
        r"\s*(?:show|find|locate)\s+both\s+(?P<subject>[\w -]+?)\s+"
        r"(?:stub|placeholder)\s+reports[.?!]?\s*",
        question, re.I,
    ) if search_intent == "source" else None
    placeholder_subject = set(words(placeholder_pair["subject"])) if placeholder_pair else set()
    stub_exclusion = re.search(
        r"[,;]?\s+excluding\s+(?:the\s+)?(?:API\s+)?(?:stubs?|placeholders?)\s*[.?!]?\s*$",
        question, re.I,
    )
    implementation_required = bool(stub_exclusion or re.search(
        r"\b(?:show|locate|find|where\s+is)\s+(?:the\s+)?(?:actual|implemented)\b",
        question, re.I,
    ))
    discovery_question = question[:stub_exclusion.start()] if stub_exclusion else question
    single_input = re.fullmatch(
        r"\s*with\s+only\s+(?:a\s+|an\s+|the\s+)?(?P<input>[\w ]+?)"
        r"(?:\s+and\s+no\s+files)?\s*,\s*what\s+(?P<fields>[A-Za-z_][\w /]+?)\s+does\s+"
        r"(?P<owner>[\w ]+?)\s+(?:choose|return|select)[.?!]?\s*",
        discovery_question, re.I,
    ) if search_intent == "source" else None
    if single_input:
        single_selector = single_input["input"].split()[-1]
        single_fields = set(re.split(r"\s*(?:/|\band\b)\s*", single_input["fields"]))
        owner_terms = request(single_input["owner"])[2]
        discovery_question = " ".join(single_input[key] for key in ("owner", "input", "fields"))
    replacement = existing_key_replacement(discovery_question) if search_intent == "source" else None
    if replacement:
        discovery_question = discovery_question[:replacement.start()] + replacement["field"]
    operations, excluded, topics, identifiers = request(discovery_question)
    serialization = "save" in operations and requests_serialization(operation_prose(discovery_question))
    if module_level:
        topics.difference_update({"module", "level"})
    progress = progress_request(discovery_question) if search_intent == "source" else None
    requires_signature = search_intent == "source" and bool(re.search(
        r"\bcryptographic\s+signature\s+(?:verification|validation)\b",
        operation_prose(discovery_question), re.I,
    ))
    trusted_signer = requires_signature and bool(re.search(r"\btrusted\s+(?:signer|key)\b", discovery_question, re.I))
    if requires_signature:
        topics.difference_update(words("cryptographic authenticate authenticates authenticating"))
    if implementation_required:
        topics -= {"actual", "implemented"}
    facets = identifier_facets(question)
    positive_question = split_operation_exclusions(question)[0]
    output_type, producer_input = producer_requirements(positive_question) if search_intent == "source" else ("", "")
    if output_type:
        # The product is a value obligation, not the name of its producer.
        identifiers = [identifier for identifier in identifiers if identifier != output_type]
        topics.difference_update(words("produce produces produced producing"))
    mapping_fields = (
        mapping_serialization_request(positive_question)
        if search_intent == "source" and operations == {"save"} else None
    )
    if mapping_fields is not None:
        topics -= SERIALIZATION_DESCRIPTORS
    exception_condition = bool(
        re.search(
            r"\b(?:if|when|after)\b[^?;]{0,160}\b(?:raises?|exceptions?)\b",
            operation_prose(positive_question),
            re.I,
        )
    )
    declaration_request = bool(
        re.search(
            r"\b(?:fields?|types?|schemas?|enums?|strings?|names|values|record)\b",
            positive_question,
            re.I,
        )
    )
    field_list = declaration_fields(positive_question) if search_intent == "source" else ()
    declaration_request = declaration_request or bool(field_list)
    property_request = bool(re.search(r"\bpropert(?:y|ies)\b", positive_question, re.I))
    structural_relation = bool(
        re.search(
            r"\b(?:fields?|types?|schemas?|records?)\b.*\b(?:carries|stores|records|contains|containing|has|with)\b",
            positive_question,
            re.I,
        )
    ) and not re.search(r"\bhow\b", positive_question, re.I)
    relation_only = structural_relation and not operation_words(
        operation_prose(
            re.sub(
                r"\b(?:carries|stores|records|contains|containing|has|with)\b",
                " ",
                positive_question,
                flags=re.I,
            )
        )
    )
    async_definition = search_intent == "source" and not re.search(r"\b(?:sync|synchronous)\b", positive_question, re.I) and bool(re.search(
        r"\b(?:async|asynchronous)\s+(?:\w+\s+){0,2}(?:function|method|entry[ -]?point)\b",
        positive_question, re.I,
    ))
    test_search = search_intent in ("test_source", "source_and_tests")
    only_tests = search_intent == "test_source"
    required_calls = {
        name for name in re.findall(
            r"\bby\s+calling\s+`?([A-Za-z_]\w*(?:\.\w+)*)`?",
            positive_question, re.I,
        )
        if search_intent == "source" and strong_identifier(name, positive_question)
    }
    if search_intent == "source" and any(
        strong_identifier(name, positive_question) for name in identifiers
    ):
        # Membership and equality are not evidence of a requested string
        # boundary match. Reuse the executable-call obligation for named
        # source requests with an explicit matching mechanism.
        required_calls.update(
            method
            for boundary, method in (("prefix", "startswith"), ("suffix", "endswith"))
            if re.search(rf"\b{boundary}[ -]match(?:es|ing)?\b", positive_question, re.I)
        )
    file_and_parent_sync = search_intent == "source" and descriptor_sync_scope(positive_question)
    requires_oversampling = search_intent == "source" and "oversample" in operations
    json_lines_append = search_intent == "source" and "append" in operations and bool(
        re.search(r"\b(?:JSONL|JSON\s+lines)\b", positive_question, re.I)
    )
    action_requirements = source_action_requirements(positive_question) if search_intent == "source" else ()
    requires_action_evidence = any(action_requirements)
    if requires_action_evidence:
        method, failure_call, rollback, _ = action_requirements
        if method:
            topics.difference_update(words("calling invoking each every"))
        if failure_call:
            topics.difference_update(words("diagnostic exception error raised thrown fails"))
        if rollback:
            topics.difference_update(words("rollback transaction fails atomic all-or-nothing"))
    data_requirements = source_data_requirements(positive_question) if search_intent == "source" else ()
    requires_data_evidence = any(data_requirements)
    if requires_data_evidence:
        mechanism, empty_field, selector_argument = data_requirements
        if mechanism:
            topics.difference_update(words(mechanism[0] + " document schema using against"))
        if empty_field:
            topics.difference_update(words("empty mapping dictionary dict collection sequence list"))
        if selector_argument:
            topics.difference_update(words("based selecting select chooses choosing argument parameter specific"))
    stream_terms = {"stream", "streaming", "chunk", "size"}
    requires_stream_digest = (
        search_intent == "source" and requested_file(revision) is not None
        and bool({"digest", "checksum"} & topics)
        and (bool({"stream", "streaming"} & topics) or {"chunk", "size"} <= topics)
        and any(strong_identifier(name, positive_question) for name in identifiers)
    )
    requires_mechanism = (requires_action_evidence or requires_data_evidence
                          or bool(required_calls or replacement or single_input or output_type)) or (
        file_and_parent_sync or requires_oversampling or requires_signature or json_lines_append
        or requires_stream_digest
    )
    execution_prose = operation_prose(positive_question) if test_search else ""
    decorator_test_request = only_tests and bool(re.search(r"\bdecorator\b", execution_prose, re.I))
    decorator_witnesses = set()
    sync_tests = (re.search(r"\bsynchronous\b", execution_prose, re.I)
                  and not re.search(r"\b(?:async|asynchronous)\b", execution_prose, re.I))
    fields = {
        "link": None,
        "server_version": __version__,
        "retrieval_route": "source_search_v3",
        "search_intent": search_intent,
        "source_mode": "committed_snapshot",
        "runtime_verified": False,
        "test_relationship_verified": False,
        "coverage_complete": False,
    }
    if (search_intent == "source" and not excluded
            and (registration := _REGISTRATION_LOCATION.fullmatch(positive_question))):
        if group := registration_location(q, registration, symbol_hints):
            q.semantic_answer = True
            return finish_bound_source(q, group, fields)
        return q.finish(
            "insufficient_evidence", "No unique committed registration write and requested factory path were found.",
            **fields,
        )
    if search_intent == "source" and not (excluded or requires_mechanism) and (
        policy := sqlite_policy_request(positive_question)
    ):
        owner, setting, keys = policy
        with q.batch_blobs():
            group = class_context(
                q, revision, scope, owner,
                lambda source, owner: () if is_test_path(os.fsencode(source.path)) else bound_sql_policy(source, owner, setting, keys),
                all_title_terms=True,
            )
        if group:
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No unique committed connection enables the requested setting and declares the requested keys for that owner.", **fields)
    if search_intent == "source" and (path := requested_file(revision)) and (
        transform := scoped_return_request(positive_question)
    ):
        if group := scoped_return_group(q, path, transform):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "The scoped return does not establish the requested transformation.", **fields)
    if search_intent == "source" and not excluded and (typed_context := type_context_request(positive_question)):
        for source, lo, hi, anchor, symbol in type_context_group(q, typed_context):
            q.add(source, lo, "implementation", hi)
            q.excerpts[-1].update(anchor_line=anchor, symbol=symbol)
        if q.excerpts:
            return q.finish("source_evidence", "Committed declaration and its statically bound source use.", **fields)
        return q.finish("insufficient_evidence", "No unique committed declaration and use match the request.", **fields)
    precondition = _PRECONDITION_REQUEST.fullmatch(positive_question) if (
        search_intent == "source" and not excluded and not requires_mechanism
    ) else None
    delegated_owner = (search_intent == "source" and not excluded and not requires_mechanism
                       and _DELEGATED_OWNER.search(positive_question))
    if delegated_owner and (fixed_path := requested_file(revision)):
        scoped_name = re.match(r"\s*in\s+`(?P<name>[\w.]+)`\s*,", positive_question, re.I)
        if scoped_name and (source := q.load(fixed_path)) and source.tree is not None:
            root = definitions(source.tree).get(scoped_name["name"])
            if isinstance(root, ast.FunctionDef) and (group := factory_delegate(q, source, root)):
                return finish_bound_source(q, group, fields)
    if precondition and precondition["name"]:
        fixed_path = requested_file(revision)
        if fixed_path and (source := q.load(fixed_path)) and source.tree is not None:
            root_name = precondition["name"]
            root = definitions(source.tree).get(root_name)
            if (isinstance(root, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and root in source.tree.body and root_name in bindings(source.tree, source.path)[1]) and (
                group := rejection_guard_context(q, precondition["effect"], source, root, root_name)
            ):
                return finish_bound_source(q, group, fields)
    if search_intent == "source" and not excluded:
        comparison = keyed_comparison_request(positive_question)
        if comparison and (group := keyed_comparison_group(q, comparison, indexed_callable)):
            result = finish_bound_source(q, group, fields)
            if result["status"] != "budget_exceeded":
                q.semantic_answer = True
                return result
            q.excerpts.clear()
    if (search_intent == "source" and not excluded and blob_validation_request(positive_question)):
        if group := blob_validation_group(q):
            return finish_bound_source(q, group, fields)
    if (search_intent == "source" and not (excluded or requires_mechanism)
            and response_stages_request(positive_question)):
        if group := response_stages_group(q):
            return finish_bound_source(q, group, fields)
    if search_intent == "source" and not excluded and (scope_guard := scope_guard_request(positive_question)):
        if group := scope_guard_group(q, scope_guard):
            return finish_bound_source(q, group, fields)
    if (search_intent == "source" and not (excluded or requires_mechanism)
            and (guard_plan := configuration_guard_request(positive_question))):
        if group := configuration_guard_group(q, guard_plan):
            return finish_bound_source(q, group, fields)
    if search_intent == "source" and not excluded and (registry := registry_origin_request(positive_question)):
        if group := registry_origin_source(q, revision, scope, registry):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No unique imported registry links this loader to its original entries.", **fields)
    if search_intent == "source" and not excluded and (keyed := keyed_mutation_request(positive_question)):
        if evidence := scoped_keyed_mutation(q, keyed):
            name, source, owner, method, storage = evidence
            if span := keyed_owner_range(source, owner, method, storage):
                lo, hi = span
                q.add(source, lo, "implementation", hi)
                q.excerpts[-1].update(symbol=owner.name, anchor_line=method.lineno, context_truncated=False)
                return q.finish("source_evidence", "Committed registry storage and the operation that writes the keyed entry.", **fields)
            return finish_bound_source(q, [(name, source, method)], fields)
    if search_intent == "source" and not (excluded or requires_mechanism):
        if verification := owner_validation_request(positive_question, identifiers, lambda part: request(part)[2]):
            name, caller, subjects = verification
            owner_hits = find_symbols_at(revision, (name,), scope=scope, limit=8)[name]
            if not owner_hits["truncated"]:
                matches = []
                for hit in owner_hits["matches"]:
                    if bound := indexed_owner(q, hit):
                        _, source, owner = bound
                        if group := owner_validation_group(source, owner, caller, subjects):
                            matches.append(group)
                if len(matches) == 1:
                    return finish_bound_source(q, matches[0], fields)
        if reset := state_reset_request(positive_question, identifiers):
            name, event, roles = reset
            if bound := unique_indexed_owner(q, name):
                _, source, owner = bound
                if group := state_reset_group(source, owner, event, roles):
                    return finish_bound_source(q, group, fields)
        if remainder_owner := batch_remainder_request(positive_question, identifiers):
            if len(source_parts(positive_question)) == 1 and (bound := unique_indexed_owner(q, remainder_owner)):
                name, source, owner = bound
                if span := batch_remainder_span(source, owner):
                    start, end = span
                    q.add(source, start, "implementation", end)
                    q.excerpts[-1].update(symbol=name, anchor_line=start, context_truncated=False)
                    q.semantic_answer = True
                    return q.finish("source_evidence", "Committed count and iterator show how full groups are emitted.", **fields)
    if search_intent == "source" and not excluded and (comparison := state_comparison_request(positive_question)):
        if group := state_comparison_source(q, revision, scope, comparison):
            return finish_bound_source(q, group, fields)
        if comparison.include_configuration:
            return q.finish("insufficient_evidence", "No unique state override and counter threshold share a committed transition.", **fields)
    if search_intent == "source" and not excluded and (trace := directional_request(positive_question)):
        if group := directional_source(q, revision, scope, trace):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No unique bound helper result reaches the requested output.", **fields)
    if (search_intent == "source" and not excluded
            and (removal_subject := liveness_removal_request(positive_question))):
        if group := liveness_removal_source(q, revision, scope, removal_subject):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No eligible removal is tied to the item's reference state.", **fields)
    if search_intent == "source" and not excluded and (option := elapsed_option_request(positive_question)):
        owner, name = option
        group = class_context(
            q, revision, scope, set(words(owner)),
            lambda source, cls: elapsed_option_group(source, cls, name) if cls.name == owner else [],
        )
        if group:
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No declared option is linked to a shared elapsed-time limit.", **fields)
    if (search_intent == "source" and not excluded and not requires_mechanism
            and (partition := partition_request(question))):
        result = partition_group(q, scope, partition, definitions)
        if result:
            return finish_bound_source(q, result, fields)
        if result == []:
            return q.finish("insufficient_evidence", "No unique source definition returns the requested partition.", **fields)
    if (search_intent == "source" and not excluded and not requires_mechanism
            and (registered := registered_counter_request(positive_question))):
        registry, _, _ = registered
        match = " AND ".join(f'"{term}"' for term in sorted(registry))
        with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
            rows = ranked_candidates(db, params, f"name : ({match})", 25, role="implementation",
                                     unique_symbols=True)
        owners = {(os.fsdecode(row[0]), row[1], row[3].partition(".")[0]) for row in rows if "." in row[3]}
        groups = []
        if len(rows) <= 24:
            q.prepare(path for path, _, _ in owners)
            for path, blob, name in sorted(owners):
                source = q.load(path)
                owner = definitions(source.tree).get(name) if source and source.tree else None
                if isinstance(owner, ast.ClassDef) and source.entry.oid == blob:
                    if group := registered_counter_group(source, owner, registered):
                        groups.append(group)
        if len(groups) == 1:
            return finish_bound_source(q, groups[0], fields)
        return q.finish("insufficient_evidence", "No unique keyed state connects the requested registration, accumulation and selection.", **fields)
    if (search_intent == "source" and not excluded and not requires_mechanism
            and (iterator_owner := cursor_iterator_request(positive_question))):
        if group := class_context(q, revision, scope, iterator_owner, cursor_iterator_group):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No unique iterator and bounded writer use the same cursor.", **fields)
    if (search_intent == "source" and not excluded and not requires_mechanism
            and (transition := cursor_transition_request(positive_question))):
        owner, selector = transition
        if group := class_context(q, revision, scope, owner,
                                  lambda source, node: cursor_transition_group(source, node, selector)):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No unique class links the requested selector change, iteration and cursor advancement.", **fields)
    if search_intent == "source" and not excluded and not requires_mechanism:
        if origin_request := field_origin_request(positive_question):
            owner, field, origin = origin_request
            group = class_context(
                q, revision, scope, set(words(owner)),
                lambda source, cls: field_origin_group(source, cls, field, origin) if cls.name == owner else [],
            )
            if group:
                return finish_bound_source(q, group, fields)
            return q.finish("insufficient_evidence", "No unique assignment connects the named field to the requested input.", **fields)
    if search_intent == "source" and not excluded and physical_jsonl_lines_request(positive_question):
        with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
            rows = ranked_candidates(db, params, 'body : "enumerate" AND name : ("jsonl" OR "json lines")',
                                     33, role="implementation", unique_symbols=True)
        matches = []
        if len(rows) <= 32:
            q.prepare(os.fsdecode(row[0]) for row in rows)
            for path, blob, _, name, line, _, _ in rows:
                source = q.load(os.fsdecode(path))
                node = definitions(source.tree).get(name) if source and source.tree else None
                if (isinstance(node, ast.FunctionDef) and source.entry.oid == blob
                        and node.lineno <= line <= node.end_lineno and reports_physical_jsonl_lines(source, node)):
                    matches.append((name, source, node))
        if len(matches) == 1:
            return finish_bound_source(q, matches, fields)
        return q.finish("insufficient_evidence", "No unique JSON Lines reader ties blank skipping and syntax errors to physical input lines.", **fields)
    if search_intent == "source" and (unbuffered := unbuffered_json_lines_request(discovery_question)):
        source = source_file_suffix(q, unbuffered["path"])
        if source is None or source.tree is None:
            return q.finish("insufficient_evidence", "The named file is absent, ambiguous or outside scope.", **fields)
        validators = [node for node in definitions(source.tree).values()
                      if isinstance(node, ast.FunctionDef)
                      and {"jsonl", "validate"} <= set(words(node.name))]
        if len(validators) == 1 and buffers_decoded_records(source, validators[0]):
            return q.finish(
                "insufficient_evidence",
                "The named validator retains decoded records in a list and passes the list to its final call.",
                **fields,
            )
    if search_intent == "source" and not excluded and (fresh_identity := fresh_identity_request(positive_question)):
        bound = unique_indexed_callable(q, fresh_identity["name"])
        if bound:
            name, source, node = bound
            owner = definitions(source.tree).get(name.rpartition(".")[0])
            if isinstance(owner, ast.ClassDef) and preserves_copy_identity(source, owner, node):
                return q.finish("insufficient_evidence", "The returned copy uses the original identity field.", **fields)
    if (search_intent == "source" and not excluded and not requires_mechanism
            and (projection := record_projection_request(positive_question))):
        owner, view = projection
        exact = find_symbols_at(revision, [owner], scope=scope, limit=8)[owner]
        matches = []
        if not exact["truncated"]:
            for hit in exact["matches"]:
                path = hit["path"]
                source = q.load(path)
                name = hit["qualified_name"].removeprefix(module_name(path) + ".")
                node = definitions(source.tree).get(name) if source and source.tree else None
                if (isinstance(node, ast.ClassDef) and node.lineno == hit["start_line"]
                        and source.entry.oid == hit["blob"]
                        and (bound := record_projection_group(source, node, view))):
                    matches.append((name, source, node, bound))
        if len(matches) == 1:
            name, source, node, (last_field, method_name, method) = matches[0]
            q.add(source, node.decorator_list[0].lineno, "implementation", last_field)
            q.excerpts[-1].update(symbol=name, anchor_line=node.lineno, context_truncated=False)
            q.add(source, method.lineno, "implementation", method.end_lineno)
            q.excerpts[-1].update(symbol=method_name, anchor_line=method.lineno, context_truncated=False)
            return q.finish("source_evidence", "Committed field declarations and the bound copy that selects them.", **fields)
        return q.finish("insufficient_evidence", "No unique field projection matches the requested declaration and view.", **fields)
    if (search_intent == "source" and not excluded and not requires_mechanism
            and (eligibility := eligibility_schema_request(positive_question))):
        owner, input_terms, outcome = eligibility
        if group := class_context(q, revision, scope, owner,
                                  lambda src, cls: eligibility_schema_group(src, cls, input_terms, outcome)):
            return finish_bound_source(q, group, fields, include_decorators=True)
        return q.finish("insufficient_evidence", "No unique requirements schema is bound to the requested eligibility checks.", **fields)
    if search_intent == "source" and not excluded and not requires_mechanism:
        if calendar_reset := calendar_reset_request(positive_question):
            owner, field, period = calendar_reset.group("owner", "field", "period")
            group = class_context(
                q, revision, scope, set(words(owner)),
                lambda source, cls: calendar_reset_group(source, cls, field, period.lower()) if cls.name == owner else [],
            )
            if group:
                return finish_bound_source(q, group, fields)
            return q.finish("insufficient_evidence", "No unique clock-driven reset matches the named state and period.", **fields)
    if (search_intent == "source" and not excluded and not requires_mechanism
            and (deduplication := daily_deduplication_request(positive_question))):
        owner, event = deduplication
        exact = find_symbol_at(revision, owner, scope=scope, limit=1)
        if len(exact["matches"]) == 1 and not exact["truncated"]:
            hit = exact["matches"][0]
            source = q.load(hit["path"])
            name = hit["qualified_name"].removeprefix(module_name(hit["path"]) + ".")
            node = definitions(source.tree).get(name) if source and source.tree else None
            if isinstance(node, ast.ClassDef) and node.lineno == hit["start_line"] and source.entry.oid == hit["blob"]:
                if group := daily_deduplication_group(source, node, event):
                    return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No day-keyed state suppresses the requested event in the named class.", **fields)
    dispatch_request = re.fullmatch(
        r"\s*(?:show|find|locate)\s+(?:the\s+)?environment[ -]based\s+(?P<backend>[\w ]+?)\s+registration"
        r"\s+and\s+(?:(?:the|independent)\s+){0,2}per[ -][\w-]+\s+"
        r"(?:error|failure)\s+handling\s+during\s+dispatch[.?!]?\s*",
        positive_question, re.I,
    ) if search_intent == "source" and not excluded else None
    if dispatch_request:
        backend_terms = set(words(dispatch_request["backend"]))
        if backend_terms and (group := environment_dispatch_source(q, revision, scope, backend_terms)):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No unique environment registration and dispatch share the required collection.", **fields)
    if search_intent == "source" and all(re.search(pattern, positive_question, re.I) for pattern in (
        r"\brequired\s+(?:keys?|fields?)\b",
        r"(?:\b(?:value\s+is|set\s+to)\s+`?(?:None|null)\b|\b(?:None|null)[ -]valued\b)",
        r"\b(?:count|considered|treated|reported)\s+as\s+missing[.?!]?\s*$",
    )):
        if group := required_key_source(q, revision, scope):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No unique required-key predicate covers the requested condition.", **fields)
    independent = independent_prefix_request(positive_question) if search_intent == "source" and not excluded else None
    if independent:
        bound = unique_indexed_callable(q, independent["name"])
        if bound:
            _, source, node = bound
            if rejects_independent_prefix(source, node, independent["prefix"],
                                          independent["item"], independent["excluded"]):
                return finish_bound_source(q, [bound], fields)
        return q.finish("insufficient_evidence", "No unconditional prefix rejection is established in the named operation.", **fields)
    copy_digest = post_copy_digest_request(positive_question) if search_intent == "source" and not excluded else None
    if copy_digest:
        bound = unique_indexed_callable(q, copy_digest["name"])
        if bound:
            _, source, node = bound
            if verifies_copied_digest(source, node, each=bool(copy_digest["each"])):
                return finish_bound_source(q, [bound], fields)
        return q.finish("insufficient_evidence", "No verified post-copy digest check binds to the named operation.", **fields)
    missing_field = re.fullmatch(
        r"\s*in\s+`(?P<name>[A-Za-z_]\w*(?:\.\w+)*)`\s*,\s*"
        r"does\s+[^?;,]+?\s+reject\s+(?:a\s+)?missing\s+(?P<field>[\w -]+)\?\s*",
        positive_question, re.I,
    ) if search_intent == "source" and not excluded and requested_file(revision) else None
    if missing_field and (bound := unique_indexed_callable(q, missing_field["name"])):
        _, source, node = bound
        if returns_missing_field_default(source, node, set(words(missing_field["field"]))):
            return finish_bound_source(q, [bound], fields, include_decorators=True)
    validator_bound = validator_bound_request(positive_question) if search_intent == "source" and not excluded else None
    if validator_bound:
        owner, field, quantity, bound = (
            set(words(validator_bound[key])) for key in ("owner", "field", "quantity", "bound")
        )
        direction = "above" if validator_bound["direction"].lower().startswith(("above", "larger")) else "below"
        if field and quantity and bound and (group := class_context(
            q, revision, scope, owner,
            lambda source, cls: (
                bounded_field_validator(source, cls, field, quantity, bound, direction, words)
                if cls.name == validator_bound["owner"] else []
            ),
        )):
            return finish_bound_source(q, group, fields, include_decorators=True)
        return q.finish("insufficient_evidence", "No unique field validator rejects the requested value at the stated bound.", **fields)
    threshold = callable_threshold_request(positive_question) if search_intent == "source" and not excluded else None
    if threshold:
        expected_args = [part.strip() for part in (threshold["parameters"] or "").split(",") if part.strip()]
        exact = find_symbol_at(revision, threshold["name"], scope=scope, limit=12)
        bindings_found = []
        if not exact["truncated"]:
            for hit in exact["matches"]:
                path = hit["path"]
                source = q.load(path)
                name = hit["qualified_name"].removeprefix(module_name(path) + ".")
                node = definitions(source.tree).get(name) if source and source.tree else None
                if (not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                        or node.lineno != hit["start_line"] or source.entry.oid != hit["blob"]):
                    continue
                args = [arg.arg for arg in (*node.args.posonlyargs, *node.args.args)]
                if "." in name and args[:1] in (["self"], ["cls"]):
                    args = args[1:]
                if args[:len(expected_args)] == expected_args:
                    bindings_found.append((name, source, node))
        if len(bindings_found) == 1:
            _, _, node = bindings_found[0]
            literal = threshold["bound"]
            bound = float(literal) if "." in literal else int(literal)
            if rejects_numeric_bound(node, set(words(threshold["quantity"])),
                                     threshold["direction"].lower(), bound, words):
                return finish_bound_source(q, bindings_found, fields)
        return q.finish("insufficient_evidence", "The requested numeric rejection is not established in a unique matching callable.", **fields)
    set_request = member_set_comparison(positive_question) if search_intent == "source" and not excluded else None
    if set_request:
        bound = unique_indexed_callable(q, set_request["name"])
        if bound:
            _, source, node = bound
            if compares_set_members(source.tree, node, source.path, set(words(set_request["members"])),
                                    set_request["flag"], words):
                return finish_bound_source(q, [bound], fields)
        return q.finish("insufficient_evidence", "No unique eligible definition checks the requested set membership.", **fields)
    codec_request = re.fullmatch(
        r"\s*(?:show|find|locate)\s+(?:the\s+)?(?P<owner>[\w ]+?)\s+JSON\s+"
        r"serializer\s+and\s+(?:the\s+)?deserializer"
        r"(?:,?\s+including\s+(?P<reconstruction>[\w ]+?)\s+reconstruction)?[.?!]?\s*",
        positive_question, re.I,
    )
    if search_intent == "source" and codec_request and not excluded:
        reconstruction = set(words(codec_request["reconstruction"] or ""))
        if group := class_context(q, revision, scope, set(words(codec_request["owner"])),
                                  lambda src, cls: json_codec_group(src, cls, reconstruction, words)):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No unique JSON encoder and decoder match the requested owner.", **fields)
    constructor_request = re.fullmatch(
        r"\s*(?:show|find|locate)\s+(?:the\s+)?(?P<validation>[\w ]+?)\s+validation\s+and\s+"
        r"(?:the\s+)?(?P<owner>[\w ]+?)\s+constructor\s+that\s+(?:captures|stores|records)\s+"
        r"(?:that\s+|the\s+)?(?P<field>[\w ]+?)(?:\s+and\s+(?P<context>[\w ]+?))?[.?!]?\s*",
        positive_question, re.I,
    )
    if search_intent == "source" and constructor_request and not (excluded or requires_mechanism):
        validation, field, context = (set(words(constructor_request[key] or ""))
                                      for key in ("validation", "field", "context"))
        if group := class_context(
            q, revision, scope, set(words(constructor_request["owner"])),
            lambda src, cls: constructor_validation_group(
                src, cls, validation, field, context, words, contains_guarded_raise,
            ),
        ):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No unique constructor captures the result of the requested validator.", **fields)
    if search_intent == "source_and_tests" and not excluded and (scenario := prefix_scenario_request(positive_question)):
        group = prefix_scenario_group(q, revision, scope, scenario, definitions)
        if not group:
            return q.finish("insufficient_evidence", "No unique test source matches the exact membership operation and prefix scenario.", **fields)
        for (name, source, node), role in zip(group, ("implementation", "test")):
            start = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
            q.add(source, start, role, node.end_lineno)
            q.excerpts[-1].update(symbol=name, anchor_line=node.lineno, context_truncated=False)
        return q.finish(
            "source_evidence",
            "Committed exact-membership implementation and its test for an extended lookalike.",
            **fields,
        )
    if only_tests and not excluded and (failed_trial := failed_trial_request(positive_question)):
        if group := failed_trial_group(q, revision, scope, failed_trial, definitions):
            return finish_bound_source(q, group, fields, role="test")
        return q.finish("insufficient_evidence", "No unique test matches the intermediate state, failure and final assertion.", **fields)
    if only_tests and not excluded and (size_mismatch := equal_size_mismatch_request(positive_question)):
        if group := equal_size_mismatch_group(q, revision, scope, size_mismatch["mechanism"].lower(), definitions):
            return finish_bound_source(q, group, fields, role="test")
        return q.finish("insufficient_evidence", "No unique test binds distinct equal-size byte inputs to the requested mismatch assertion.", **fields)
    if only_tests and not excluded and (scenario := scenario_request(positive_question)):
        if group := scenario_group(q, revision, scope, scenario, definitions):
            return finish_bound_source(q, group, fields, role="test")
    if (search_intent == "source" and not excluded and not requires_mechanism
            and (subject := diagnostic_representation_request(positive_question))):
        terms = " AND ".join(f'"{term}"' for term in sorted(subject))
        with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
            renderers = ranked_candidates(db, params, f'body : "join" AND ({terms})',
                                          17, role="implementation", unique_symbols=True)
        if len(renderers) > 16:
            return q.finish("insufficient_evidence", "The outcome renderer search exceeded its candidate bound.", **fields)
        q.prepare(os.fsdecode(row[0]) for row in renderers)
        groups = {}
        for row in renderers:
            path = os.fsdecode(row[0])
            name = row[3].removeprefix(module_name(path) + ".")
            source = q.load(path)
            if not source or not source.tree or "." not in name:
                continue
            node = definitions(source.tree).get(name)
            if not isinstance(node, ast.FunctionDef) or not node.lineno <= row[4] <= node.end_lineno:
                continue
            if group := diagnostic_representation_group(source, node, subject):
                groups[(path, name)] = group
        if len(groups) == 1:
            return finish_bound_source(q, next(iter(groups.values())), fields, include_decorators=True)
        return q.finish("insufficient_evidence", "No unique outcome record links the diagnostic producer and renderer.", **fields)
    if (search_intent == "source" and not excluded and not requires_mechanism
            and (priority := source_priority_request(positive_question))):
        choices, product = priority
        subjects = " OR ".join(f'"{term}"' for term in sorted(set(choices)))
        outputs = " OR ".join(f'"{term}"' for term in sorted(product))
        with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
            rows = ranked_candidates(db, params, f'body : (exists OR "is_file") AND ({subjects}) AND ({outputs})',
                                     25, role="implementation", unique_symbols=True)
        if len(rows) > 24:
            return q.finish("insufficient_evidence", "The source precedence search exceeded its candidate bound.", **fields)
        q.prepare(os.fsdecode(row[0]) for row in rows)
        matches = []
        for row in rows:
            path = os.fsdecode(row[0])
            source = q.load(path)
            name = row[3].removeprefix(module_name(path) + ".")
            node = definitions(source.tree).get(name) if source and source.tree else None
            if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and node.lineno <= row[4] <= node.end_lineno and source.entry.oid == row[1]
                    and (pair := existing_source_priority(node, choices, product))):
                matches.append((name, source, node, pair))
        if len(matches) == 1:
            name, source, node, (first, second) = matches[0]
            q.add(source, node.lineno, "implementation", second.end_lineno)
            q.excerpts[-1].update(symbol=name, anchor_line=first.lineno, context_truncated=second.end_lineno < node.end_lineno)
            return q.finish(
                "source_evidence",
                "Committed source branches in order, including the early return that establishes precedence.",
                **fields,
            )
        return q.finish("insufficient_evidence", "No unique ordered return branches resolve both sources.", **fields)
    if progress:
        owner_terms, actor, _ = progress
        subjects = " OR ".join(f'"{term}"' for term in sorted(owner_terms | {actor}))
        match = f'body : "enumerate" AND ({subjects})'
        with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
            rows = ranked_candidates(db, params, match, 21, role="implementation", unique_symbols=True)
        if len(rows) > 20:
            return q.finish("insufficient_evidence", "The progress caller search exceeded its candidate bound.", **fields)
        q.prepare(os.fsdecode(row[0]) for row in rows)
        callers = []
        for path, _, _, name, line, _, _ in rows:
            source = q.load(os.fsdecode(path))
            if source and source.tree is not None:
                local_name = name.removeprefix(module_name(os.fsdecode(path)) + ".")
                caller = definitions(source.tree).get(local_name)
                if isinstance(caller, (ast.FunctionDef, ast.AsyncFunctionDef)) and caller.lineno <= line <= caller.end_lineno:
                    callers.append((source, caller))
        group = progress_group(q, callers, progress)
        if not group:
            return q.finish("insufficient_evidence", "No unique typed progress update matches the requested consumer.", **fields)
        name, target, method, caller_source, caller, assignment, guard, loop, call = group
        for source, first, last, anchor, symbol in (
            (target, method.lineno, method.end_lineno, method.lineno, name),
            (caller_source, assignment.lineno, guard.end_lineno, guard.lineno, caller.name),
            (caller_source, loop.lineno, call.end_lineno, call.lineno, caller.name),
        ):
            q.add(source, first, "implementation", last)
            q.excerpts[-1].update(symbol=symbol, anchor_line=anchor, context_truncated=False)
        return q.finish(
            "source_evidence",
            "Committed method, exact-type guard and caller sequence for the requested progress update.",
            **fields,
        )
    if search_intent == "source" and (exact_file := FILE_DEFINITION_REQUEST.fullmatch(question)):
        return file_definition(q, exact_file, fields)
    if search_intent == "source" and (named_callables := named_callable_list(question)):
        return named_callable_evidence(q, named_callables, fields)
    if search_intent == "source" and (named := NAMED_DEFINITION_REQUEST.match(question)):
        found = find_symbols_at(revision, [named["name"]], scope=scope, limit=1)[named["name"]]
        if found["truncated"]:
            return q.finish(
                "insufficient_evidence",
                "The exact name is ambiguous in scope. Specify the owner or file.",
                **fields,
            )
        if not found["matches"]:
            return q.finish("insufficient_evidence", "The exact name is absent in scope.", **fields)
        if not question[named.end():].strip(".? \t\r\n"):
            hit = found["matches"][0]
            local = hit["qualified_name"].removeprefix(module_name(hit["path"]) + ".")
            return file_definition(q, dict(path=hit["path"], name=local, kind=named["kind"]), fields)
    if not topics and not identifiers:
        return q.finish(
            "insufficient_evidence", "No searchable subject was specified.", **fields
        )
    # Exact definition lookup is generic across functions and classes.
    definition_question = bool(
        re.search(r"\b(?:defined|definition|located)\b", question, re.I)
    )
    if definition_question and len(identifiers) == 1 and not (requires_mechanism or implementation_required):
        exact = find_symbol_at(
            revision,
            identifiers[0],
            scope=scope,
            limit=3,
        )
        if len(exact["matches"]) != 1 or exact["truncated"]:
            return q.finish(
                "insufficient_evidence",
                "The requested definition is absent or ambiguous in scope.",
                **fields,
            )
        hit = exact["matches"][0]
        src = q.load(hit["path"])
        if not src or src.tree is None:
            return q.finish(
                "insufficient_evidence", "No eligible parsed definition.", **fields
            )
        name = hit["qualified_name"].split(".")[-1]
        matches = [
            n
            for n in ast.walk(src.tree)
            if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and n.name == name
            and n.lineno == hit["start_line"]
        ]
        if len(matches) != 1:
            raise ValueError("Indexed definition disagrees with the Git source")
        node = matches[0]
        if async_definition and not isinstance(node, ast.AsyncFunctionDef):
            return q.finish("insufficient_evidence", "The pinned definition is not declared async.", **fields)
        lo = node.lineno
        hi = min(node.end_lineno, lo + 24)
        q.add(src, lo, "implementation", hi)
        for h in q.excerpts:
            h.update(anchor_line=lo, encoding="utf-8", symbol=hit["qualified_name"])
        return q.finish(
            "definition",
            "Exact definition in the selected committed snapshot; context may be truncated.",
            **fields,
        )
    if re.search(r"\bfields?\b", positive_question, re.I) and not operations and not requires_mechanism:
        # A qualified field is an owner/member conjunction, not a text phrase.
        # A string in a different class must not manufacture that binding.
        for identifier in tuple(identifiers):
            owner, dot, field = identifier.rpartition(".")
            if not dot:
                continue
            exact = find_symbol_at(
                revision,
                identifier,
                scope=scope,
                limit=3,
            )
            if len(exact["matches"]) == 1 and not exact["truncated"]:
                exact_hit = exact["matches"][0]
                exact_source = q.load(exact_hit["path"])
                exact_name = exact_hit["qualified_name"].removeprefix(
                    module_name(exact_hit["path"]) + "."
                )
                exact_node = (
                    definitions(exact_source.tree).get(exact_name)
                    if exact_source and exact_source.tree
                    else None
                )
                if (
                    isinstance(exact_node, ast.ClassDef)
                    and exact_node.lineno == exact_hit["start_line"]
                ):
                    continue  # A qualified nested class is the field owner.
            found = find_symbol_at(
                revision,
                owner,
                scope=scope,
                limit=3,
            )
            hits = found["matches"]
            valid = False
            if len(hits) == 1 and not found["truncated"]:
                hit = hits[0]
                source = q.load(hit["path"])
                name = hit["qualified_name"].removeprefix(
                    module_name(hit["path"]) + "."
                )
                cls = (
                    definitions(source.tree).get(name)
                    if source and source.tree
                    else None
                )
                if isinstance(cls, ast.ClassDef) and cls.lineno == hit["start_line"]:
                    valid = any(
                        isinstance(target, ast.Name) and target.id == field
                        for member in cls.body
                        if isinstance(member, (ast.Assign, ast.AnnAssign))
                        for target in (
                            member.targets
                            if isinstance(member, ast.Assign)
                            else [member.target]
                        )
                    )
            if not valid:
                return q.finish(
                    "insufficient_evidence",
                    "The qualified field has no unique eligible owner/member declaration.",
                    **fields,
                )
            if owner not in identifiers:
                identifiers.append(owner)
    semantic_plan = (
        compile_plan(positive_question, lambda part: prose_requirement(part)[1])
        if search_intent == "source" and not (excluded or requires_mechanism or field_list
                                               or property_request or async_definition)
        else ()
    )
    # Executable return requirements take precedence over a declaration inferred
    # from generic nouns like "values". An explicit field list still wins.
    collection_parts = ()
    if search_intent == "source" and not (excluded or requires_mechanism):
        parts = source_parts(positive_question)
        if 2 <= len(parts) <= 4 and all(cardinality_request(part) for part in parts):
            collection_parts = tuple(parts)
    if (collection_parts or semantic_plan) and not field_list:
        declaration_request = False
    collection_flag = (
        branch_request(positive_question)
        if search_intent == "source" and not (excluded or requires_mechanism or field_list)
        else None
    )
    request_parts = (
        [requirement.prose for requirement in semantic_plan] if semantic_plan else
        source_parts(positive_question) if search_intent == "source" and not field_list and not property_request else []
    )
    request_clauses = source_clauses(positive_question, parts=request_parts)
    clauses = operation_clauses(positive_question, parsed=request_clauses)
    if search_intent == "source" and not (excluded or requires_mechanism) and (
        grid_count := grid_count_request(request_parts, request_clauses)
    ):
        owner_terms, algorithm = grid_count
        with q.batch_blobs():
            witness = class_context(
                q, revision, scope, owner_terms,
                lambda source, owner: () if is_test_path(os.fsencode(source.path)) else bound_grid_count(q, source, owner, algorithm),
                all_title_terms=True,
            )
        if witness:
            implementation, consumer = witness
            for entry in implementation:
                add_bound_source(q, entry, "implementation", include_decorators=True)
            add_bound_source(q, consumer, "source_context", include_decorators=True)
            return q.finish("source_evidence", "Committed grid validation, derived count, and a statically annotated consumer.", **fields)
        return q.finish("insufficient_evidence", "No unique committed grid check and evaluation count share a field with the requested consumer.", **fields)
    guard_subjects = ()
    if search_intent == "source" and not (
        identifiers or excluded or requires_mechanism or async_definition or requested_file(revision)
    ):
        guard_subjects = duplicate_guard_subjects(request_clauses)
    discovery_requirements = request_clauses
    if guard_subjects:
        # The plan enforces distinct owners. Its relation markers are prose,
        # and the owner requirements drive shortlist reservations.
        topics.difference_update(_OWNER_COMPARISON_MARKERS)
        discovery_requirements = [(set(), subject, set()) for subject in guard_subjects]
    plain_source = search_intent == "source" and not (
        clauses or guard_subjects or identifiers or excluded or requires_mechanism or declaration_request
        or property_request or async_definition or requested_file(revision)
    )
    clause_evidence_plan = ()
    behavior_requirements = {}
    if plain_source or (collection_parts and not (field_list or property_request or identifiers or clauses)):
        parts = navigation_parts(positive_question, request_parts) or request_parts or [positive_question]
        compiled = tuple(prose_requirement(part) for part in parts)
        if 1 <= len(compiled) <= 4 and all(len(terms) >= 2 for _, terms in compiled) and (
            len(compiled) > 1 or compiled[0][0] != operations or "publish" in operations
        ):
            clause_evidence_plan = compiled
            q.requirement_count = len(clause_evidence_plan)
            behavior_requirements = {i: shape for i, part in enumerate(parts)
                                     if (shape := cardinality_request(part)) is not None
                                     and compiled[i][0] <= {"load"}}
            q.collection_requirements = behavior_requirements
    collection_topics = set().union(*(clause_evidence_plan[i][1] for i in behavior_requirements))
    collection_topics -= {"all", "bracket", "caller", "collapse", "collect", "collection", "duplicate",
                          "every", "first", "join", "keys", "key", "lookup", "match", "matching", "one",
                          "repeat", "retrieve", "return", "value", "view"}
    grounded_terms = set()
    posting_rows = []
    referential_clauses = any("referential_integrity" in ops for ops, _, _ in clauses)
    if referential_clauses:
        topics -= _REFERENTIAL_TERMS
    failure_subject = {}
    failure_candidates = {}
    conversion = None
    callback = None
    selector = None
    if search_intent == "source" and not (excluded or requires_mechanism):
        callback = callback_request(positive_question)
        if callback:
            topics -= set(words("notifies notified hook callback"))
        selector = selector_request(positive_question)
        if selector:
            topics -= set(words("absent missing treated handled happens zero"))
    if search_intent == "source" and not (request_clauses or excluded or requires_mechanism):
        failure_subject = exception_subject(positive_question, request)
        if failure_subject:
            topics = set().union(*failure_subject.values())
        else:
            conversion = conversion_request(positive_question)
            if conversion:
                topics -= set(words("constructor convert converts converted converting object"))
    expanded = topics | hints
    if json_lines_append:
        expanded.add("jsonl")
    if placeholder_pair:
        expanded.update(("placeholder", "stub"))
    for operation in operations:
        expanded.update(OPERATIONS[operation])
    expanded.update(identifiers)
    question_words = words(question)
    ordered = [w for w in question_words if w in topics]
    title_topics = {}
    for term in sorted(topics, key=lambda value: (-len(value), value)):
        family = title_topics.setdefault(term, term)
        # Generated inflections and nominal forms identify one query concept.
        # They must not give the same symbol two independent title bonuses.
        for form in words(term):
            if form in topics:
                title_topics.setdefault(form, family)
        if term.endswith("ation"):
            title_topics.setdefault(term[:-3] + "e", family)

    def title_matches(terms):
        return len({title_topics[term] for term in terms if term in title_topics})
    question_subtypes = persistence_subtypes(question_words)
    atomic_request = bool({"atomic", "atomically"}.intersection(question_words))
    compounds = {
        "".join(ordered[i : i + n]) for n in (2, 3) for i in range(len(ordered) - n + 1)
    }
    expanded.update(compounds)
    expanded = {
        term for term in expanded if term and re.fullmatch(r"[A-Za-z0-9_.]+", term)
    }
    if not expanded:
        return q.finish(
            "insufficient_evidence", "No searchable subject was specified.", **fields
        )
    resolved = find_symbols_at(revision, identifiers, scope=scope, limit=20)
    if (search_intent == "source" and not (excluded or requires_mechanism)
            and (data_plan := data_builder_plan(positive_question))
            and (group := paired_data_builders(q, revision, scope, data_plan))):
        return finish_bound_source(q, group, fields)
    if (search_intent == "source" and not (excluded or requires_mechanism)
            and len(identifiers) == 1 and re.search(r"\bconvenience\b", positive_question, re.I)
            and (group := convenience_caller_group(q, revision, scope, identifiers[0], positive_question))):
        return finish_bound_source(q, group, fields)
    if (search_intent == "source" and not (excluded or requires_mechanism)
            and (callback_plan := operator_callback_request(positive_question))
            and (group := operator_callback_group(q, revision, scope, callback_plan))):
        return finish_bound_source(q, group, fields)
    if (search_intent == "source" and not (excluded or requires_mechanism)
            and len(resolved) == 1 and (trace := navigation_parts(positive_question, ()))
            and re.search(r"\b(?:construct|creat|build)\w*\b", trace[0], re.I)):
        owner_name, lookup = next(iter(resolved.items()))
        if len(lookup["matches"]) == 1 and not lookup["truncated"]:
            hit = lookup["matches"][0]
            source = q.load(hit["path"])
            owner = definitions(source.tree).get(owner_name) if source and source.tree else None
            if (isinstance(owner, ast.ClassDef) and source.entry.oid == hit["blob"]
                    and owner.lineno == hit["start_line"]
                    and (group := constructed_dispatch_context(source, owner, *trace))):
                return finish_bound_source(q, group, fields)
    if (search_intent == "source" and not (excluded or requires_mechanism)
            and (label := named_route_label(positive_question, identifiers))
            and (group := dispatch_source(q, revision, scope, label))):
        return finish_bound_source(q, group, fields)
    if search_intent == "source" and positive_question == question:
        if changed_field := state_field_change(question):
            if conflict := state_conflict_result(q, resolved, changed_field, fields):
                return conflict
    helper_relation = None
    if search_intent == "source" and not (excluded or requires_mechanism or implementation_required):
        helper_relation = parallel_helper_request(positive_question)
    if helper_relation:
        caller_topics, requirements, caller_name = helper_relation
        quantity = "both" if len(requirements) == 2 else "all"
        missing_helpers = f"No unique committed caller binds {quantity} requested helpers."
        if caller_name:
            indexed = resolved.get(caller_name, {})
            paths = list(dict.fromkeys(
                (hit["path"], hit["blob"]) for hit in indexed.get("matches", [])
                if hit["path"].endswith(".py") and not is_test_path(os.fsencode(hit["path"]))
            )) if not indexed.get("truncated") else []
        else:
            paths = discover_helper_modules(revision, scope, requirements)
        if group := bound_parallel_helpers(q, paths, *helper_relation):
            return finish_bound_source(q, group, fields)
        if not caller_name:
            candidates = discover_parallel_callers(revision, scope, caller_topics)
            if group := bound_parallel_helpers(q, candidates, *helper_relation):
                return finish_bound_source(q, group, fields)
        if caller_name:
            return q.finish("insufficient_evidence", missing_helpers, **fields)
    if (search_intent == "source" and not (excluded or requires_mechanism or operations)
            and (call_site := named_call_request(positive_question, identifiers, topics))):
        target, call_topics, compare_placement = call_site
        if group := named_call_site(q, revision, scope, target, call_topics, compare_placement=compare_placement):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", "No unique committed caller matches the named invocation.", **fields)
    trace_request = re.match(
        r"\s*(?:trace|connect)\s+`?(?P<name>[A-Za-z_]\w*)`?\s+(?:from|through|to)\b",
        positive_question, re.I,
    )
    if (search_intent == "source" and trace_request and not excluded and not requires_mechanism
            and not operation_clauses(positive_question)):
        root_name = trace_request["name"]
        exact = resolved.get(root_name)
        if exact and len(exact["matches"]) == 1 and not exact["truncated"]:
            hit = exact["matches"][0]
            src = q.load(hit["path"])
            root = definitions(src.tree).get(root_name) if src and src.tree else None
            if (isinstance(root, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and root.lineno == hit["start_line"] and src.entry.oid == hit["blob"]):
                matcher = helper_matcher(positive_question, root_name, identifiers, topics)
                if matcher and (group := local_helper_group(src, root, root_name, matcher, require_instance=True)):
                    return finish_bound_source(q, group, fields)
    value_clauses = re.fullmatch(
        r"\s*(?:show|find|list)\s+(?:the\s+)?(.+?)\s+values\s+and\s+how\s+(.+)",
        positive_question, re.I,
    )
    if search_intent == "source" and value_clauses and not excluded and not requires_mechanism:
        value_terms = set(words(value_clauses[1]))
        _, _, consumer_terms, consumer_names = request(value_clauses[2])
        if len(consumer_names) == 1 and (exact := resolved.get(consumer_names[0])):
            if len(exact["matches"]) == 1 and not exact["truncated"]:
                hit = exact["matches"][0]
                src = q.load(hit["path"])
                owner = definitions(src.tree).get(consumer_names[0]) if src and src.tree else None
                if isinstance(owner, ast.ClassDef) and owner.lineno == hit["start_line"] and src.entry.oid == hit["blob"]:
                    consumer_terms -= set(words(owner.name))
                    if group := enum_consumer_group(src, owner, value_terms, consumer_terms, words):
                        return finish_bound_source(q, group, fields)
    if search_intent == "source" and not excluded and not requires_mechanism and not async_definition and len(resolved) == 1:
        named, resolved_type = next(iter(resolved.items()))
        text_conversion = receiver_text_request(positive_question, named) if positive_question == question else None
        if text_conversion:
            if cite_receiver_text(q, resolved_type, text_conversion):
                return q.finish("source_evidence", "Committed text conversion and its input field.", **fields)
            return q.finish("insufficient_evidence", "No unique text conversion matches the named input field.", **fields)
        update_order = re.search(
            r"\b(?:accumulat\w*|increment\w*|add\w*)\b[^?.,;]+\bbefore\s+"
            r"(?:checking|validating|verifying)\s+([^?.,;]+)\??$",
            positive_question, re.I,
        )
        if (update_order and len(resolved_type["matches"]) == 1
                and not resolved_type["truncated"]):
            check_terms = set(words(update_order[1])) - STOP - DESCRIPTORS
            if check_terms:
                group = ordered_update(q, resolved_type["matches"][0], named, check_terms, words)
                if group:
                    return finish_bound_source(q, group, fields)
                if group == []:
                    return q.finish("insufficient_evidence", "No unambiguous update-before-check source found.", **fields)
        escaped = re.escape(named)
        patterns = {
            "raise": rf"\b(?:rais(?:e[sd]?|ing)|wrapped\s+(?:as|in))\s+(?:an?\s+)?`?{escaped}(?![\w.])",
            "catch": rf"\b(?:catch(?:es|ing)?|caught|handles?)\s+(?:an?\s+)?`?{escaped}(?![\w.])",
            "return": rf"\breturn(?:s|ed|ing)?\s+(?:an?\s+)?`?{escaped}(?![\w.])|\b`?{escaped}`?\s+return\s+type\b",
        }
        intended = [kind for kind, pattern in patterns.items()
                    if re.search(pattern, positive_question, re.I)]
        if len(intended) == 1 and len(resolved_type["matches"]) == 1 and not resolved_type["truncated"]:
            group = type_uses(q, revision, scope, named, resolved_type["matches"][0],
                              intended[0], definitions, words, topics)
            if group:
                return finish_bound_source(q, group, fields)
            if group == []:
                return q.finish("insufficient_evidence", "No unambiguous bound type use found.", **fields)
    if search_intent == "source" and not identifiers and not excluded and operations == {"save", "load", "validate"}:
        subject = re.search(r"\b(?:saved|persisted|serialized)\s+([a-z][a-z0-9_]*)\s+state\b",
                            positive_question, re.I)
        ordered = re.search(r"\bvalidat\w*\b.*\bbefore\b.*\b(?:restor|load|resum)\w*\b",
                            positive_question, re.I)
        if subject and ordered:
            group = state_groups(q, revision, scope, set(words(subject[1])), words)
            if group:
                return finish_bound_source(q, group, fields)
    mixed_clause_subjects = any(not names for _, _, names in clauses)
    if (clauses and not (hints or excluded or requires_mechanism or async_definition)
            and positive_question == question
            and not re.search(r"\b(?:before|after|then|through|connect|trace|using)\b", positive_question, re.I)
            and (group := bound_operation_group(q, clauses, resolved))):
        return finish_bound_source(q, group, fields)
    resolved_names = {
        h["qualified_name"].removeprefix(module_name(h["path"]) + ".")
        for result in resolved.values()
        for h in result["matches"]
    }
    if (search_intent == "source" and not (excluded or requires_mechanism or identifiers or declaration_request
                                          or property_request or implementation_required or async_definition)
            and (requirements := independent_requirements(positive_question))):
        with q.batch_blobs():
            return independent_source(q, requirements, fields)
    obligations = (source_obligations(positive_question, words) if search_intent == "source"
                   and not (excluded or requires_mechanism or field_list or property_request
                            or async_definition or guard_subjects or test_search or requested_file(revision))
                   else (set(), set()))
    input_contrast = (
        input_contrast_request(positive_question)
        if search_intent == "source" and not (clauses or semantic_plan or obligations[0] or excluded)
        else None
    )
    if (input_contrast and len(request_parts) == 1 and set(identifiers) <= {input_contrast[0]}
            and not (operations or requires_mechanism or clause_evidence_plan or declaration_request
                     or property_request or async_definition or callback or selector or collection_flag)):
        prefix = re.match(r"\s*(?:for|within|in)\s+(?P<subject>[^,;?.]+),", positive_question, re.I)
        scope_terms = request(prefix["subject"])[2] if prefix else set()
        if group := staged_input_contrast(q, input_contrast, scope_terms):
            result = finish_bound_source(q, group, fields)
            if result["status"] != "budget_exceeded":
                q.semantic_answer = True
                return result
            q.excerpts.clear()
    format_fallback = False
    match = " OR ".join('"' + term + '"' for term in sorted(expanded))
    if json_lines_append and restrict_write_discovery:
        # The verifier requires a real handle.write call. Use its indexed
        # token to bound lexical discovery, then verify the committed AST.
        match = f'body : "write" AND ({match})'
    with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
        if search_intent == "source_and_tests" and (
            re.search(r"\bpyo3\b", positive_question, re.I) or {"rust", "python"} <= topics
        ):
            return native_navigation(q, db, params, match, topics, fields)
        literal_identifier_terms = set()
        for identifier in identifiers:
            if (
                strong_identifier(identifier, question)
                and db.execute(
                    "SELECT 1 FROM ranked WHERE ranked MATCH ? LIMIT 1",
                    ('"' + identifier.replace('"', '""') + '"',),
                ).fetchone()
            ):
                literal_identifier_terms.update(words(identifier))
        unknown = []
        for term in sorted(topics):
            exists = db.execute(
                "SELECT 1 FROM ranked WHERE ranked MATCH ? LIMIT 1", ('"' + term + '"',)
            ).fetchone()
            if exists is None:
                unknown.append(term)
        weak_terms = (
            set().union(
                *(
                    set(words(name))
                    for name in identifiers
                    if not strong_identifier(name, question)
                )
            )
            if identifiers
            else set()
        )
        unknown_roots = set(unknown) - weak_terms - literal_identifier_terms
        if guard_subjects:
            # Keep behavior words as ranking signals. The selector verifies
            # this predicate in committed ASTs even if no source names it.
            unknown_roots.difference_update(_DUPLICATE_GUARD_TERMS)
        if requires_stream_digest:
            unknown_roots.difference_update(stream_terms)
        if output_type:
            # CamelCase products may be one FTS token. The committed return
            # expression, rather than posting availability, checks the type.
            unknown_roots.difference_update(words(output_type))
        unknown_roots = {
            term
            for term in unknown_roots
            if not any(
                term != original and term in words(original) for original in unknown_roots
            )
        }
        if len(unknown_roots) >= 2 and not (field_list or failure_subject):
            known_topics = topics - set(unknown)
            if (plain_source or collection_parts or collection_flag or semantic_plan) and len(known_topics) >= 2:
                grounded_terms = known_topics
            elif (
                "optional_heading_and_indentation" in obligations[0] and not identifiers
                and len(known_topics) >= 2
            ):
                grounded_terms = known_topics
                format_fallback = True
            else:
                return q.finish(
                    "insufficient_evidence",
                    "Multiple requested subject terms are absent from the source index: "
                    + ", ".join(unknown),
                    **fields,
                )
        # A bounded lexical pool is independent of assertion/test routing.
        # Normalize symbol metadata before opening source files. FTS tokenization
        # does not split CamelCase; title discovery must still find class methods.
        weak_discovery_terms = (
            set().union(
                *(
                    set(words(identifier))
                    for identifier in identifiers
                    if not strong_identifier(identifier, question)
                    and not resolved[identifier]["matches"]
                )
            )
            if identifiers
            else set()
        )
        names = sorted((topics - weak_discovery_terms) | set(identifiers) | hints)
        if resolved_names and not test_search:
            names = sorted(resolved_names)
            predicates = " OR ".join("(s.name=? OR s.name LIKE ?)" for _ in names)
            name_params = tuple(
                value for name in names for value in (name, name + ".%")
            )
        else:
            predicates = " OR ".join("s.name LIKE ?" for _ in names)
            name_params = tuple("%" + name + "%" for name in names)
        # Title ranking uses symbol metadata. Verification reads the selected
        # source from Git, so discovery does not need to materialize bodies.
        role = "test" if only_tests else None if test_search else "implementation"
        eligible, role_args = python_source_predicate(db, role)
        if async_definition:
            # The AST check remains authoritative for unknown or unusual headers.
            db.create_function("nexa_definitely_sync", 1, lambda header: bool(_SYNC_DEFINITION.match(header)),
                               deterministic=True)
            eligible += " AND NOT nexa_definitely_sync(s.body)"
        title_rows = db.execute(
            f"""SELECT v.path,v.oid,s.kind,s.name,s.start,s.end,''
                FROM variants v {MEMBERS} JOIN spans s ON s.key=v.key
                WHERE {SCOPE} AND s.kind='definition' AND ({predicates}) AND {eligible}""",
            (*params, *name_params, *role_args),
        ).fetchall()

        if only_tests:
            title_rows = [row for row in title_rows if row[3].rsplit(".", 1)[-1].startswith("test_")]

        def title_score(row):
            title, declared = title_name_features(row[3])
            path, secondary = title_path_features(row[0])
            score = (
                6 * title_matches(title)
                + 2 * len(path & topics)
                + 5 * len(declared & operations)
                + len(hints & (title | path))
            )
            if secondary:
                score -= 5
            return score

        title_rows = nsmallest(
            64, title_rows, key=lambda row: (-title_score(row), row[0], row[4])
        )
        lexical_pools = []
        if not resolved_names or test_search:
            roles = (
                ("test",)
                if only_tests
                else ("implementation", "test")
                if test_search
                else ("implementation",)
            )
            lexical_match = match
            # The read/restore family expands to many common postings. For a
            # specific subject, use those terms as executable obligations and
            # discover broad candidates by subject. Other operation families
            # keep their existing recall lane.
            subject_postings = expanded & (topics | hints | compounds | set(identifiers))
            if (search_intent == "source" and operations == {"load"} and len(topics) >= 3
                    and len(expanded - subject_postings) >= 8 and not json_lines_append):
                lexical_match = " OR ".join(f'"{term}"' for term in sorted(subject_postings))
            elif 16 <= len(expanded) <= 64 and not scope and not json_lines_append:
                # Relative term share is misleading in a small repository.
                lexical_match = selective_match(db, sorted(expanded), match, min_postings=256)
            # Only descriptive clause reservations inspect lexical body text.
            # Executable clauses use their own discovery and committed source.
            include_body = bool(request_clauses) and not clauses
            for role in roles:
                candidates_for_role = ranked_candidates(
                    db, params, lexical_match, 48, role=role, unique_symbols=True,
                    include_body=include_body,
                )
                if not candidates_for_role and lexical_match != match:
                    candidates_for_role = ranked_candidates(
                        db, params, match, 48, role=role, unique_symbols=True,
                        include_body=include_body,
                    )
                lexical_pools.append(candidates_for_role)
        if (plain_source or collection_parts) and (clause_evidence_plan or grounded_terms):
            if not clause_evidence_plan:
                clause_evidence_plan = ((operations, topics),)
                q.requirement_count = 1
            posting_rows = clause_posting_rows(db, params, clause_evidence_plan, topics - set(unknown))
        initial = merge_discovery(title_rows, *lexical_pools)
        clause_pools = clause_candidate_pools(
            db, params, discovery_requirements, resolved, initial, verify_clauses=bool(clauses),
        )
        rows = merge_discovery(*clause_pools, initial) if clause_pools else initial
    if search_intent == "source" and symbol_hints:
        rows = merge_discovery(hinted_source_rows(q, symbol_hints), rows)
    known_identifiers = []
    for identifier in identifiers:
        exact = resolved[identifier]
        if exact["matches"]:
            known_identifiers.append(identifier)
            rows = [
                (
                    os.fsencode(h["path"]),
                    h["blob"],
                    "definition",
                    h["qualified_name"],
                    h["start_line"],
                    h["end_line"],
                    "",
                )
                for h in exact["matches"]
            ] + rows
    unresolved_subjects = [
        identifier
        for identifier in identifiers
        if strong_identifier(identifier, question)
        and not resolved[identifier]["matches"]
    ]
    if unresolved_subjects:
        with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
            literal_rows = []
            for identifier in unresolved_subjects[:8]:
                literal_rows += ranked_candidates(
                    db, params, '"' + identifier.replace('"', '""') + '"', 24
                )
        rows = literal_rows + rows
    if test_search and known_identifiers:
        references = sorted(
            {identifier.rsplit(".", 1)[-1] for identifier in known_identifiers}
        )
        predicates = " OR ".join("imports.body LIKE ?" for _ in references)
        with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
            import_rows = db.execute(
                f"SELECT DISTINCT v.path,v.oid,s.kind,s.name,s.start,s.end,s.body FROM variants v {MEMBERS} JOIN spans imports ON imports.key=v.key AND imports.kind='import' JOIN spans s ON s.key=v.key WHERE {SCOPE} AND s.kind='definition' AND ({predicates}) ORDER BY v.path,s.start LIMIT 64",
                (*params, *("%" + name + "%" for name in references)),
            ).fetchall()
        rows = [
            row
            for row in import_rows
            if "/tests/" in "/" + os.fsdecode(row[0])
            or os.fsdecode(row[0]).rsplit("/", 1)[-1].startswith("test_")
        ] + rows
    coverage = {}
    candidates = {}
    verified_branches = []
    verified_requirements = {}
    allow_false_guard = (
        search_intent == "source" and not (requires_mechanism or excluded or known_identifiers)
        and "validate" in operations and asks_missing_key_response(positive_question)
    )
    expanded_rows = []
    seen_rows = set()
    for row in rows:
        key = row[0], row[3]
        if not row[3] or key in seen_rows or not row[0].endswith(b".py"):
            continue
        if (only_tests and not is_test_path(row[0])) or (not test_search and is_test_path(row[0])):
            continue
        seen_rows.add(key)
        expanded_rows.append(row)
    if (search_intent == "source" and not (excluded or requires_mechanism)
            and "threshold" in topics and (group := paired_policy_context(q, expanded_rows, positive_question))):
        return finish_bound_source(q, group, fields)
    if (search_intent == "source" and not (clauses or guard_subjects or identifiers or excluded
            or requires_mechanism or async_definition or implementation_required or declaration_request
            or property_request)
            and not re.match(r"\s*what\s+(?:does|do)\b[^?;]*?\breturn\s+(?:when|if)\b",
                             positive_question, re.I)
            and (parts := navigation_parts(positive_question, request_parts))
            and (group := bound_navigation_pair(q, expanded_rows, parts))):
        for entry in group:
            add_bound_source(q, entry, "implementation", include_decorators=True)
        paired = q.finish(
            "source_evidence", "Committed source for both requested parts. Runtime behavior is unverified.",
            **fields,
        )
        if paired["status"] != "budget_exceeded":
            return paired
        q.excerpts.clear()
    # Verification is bounded; index facts screen before the final AST budget.
    if known_identifiers and not test_search and not mixed_clause_subjects:
        expanded_rows = [
            row
            for row in expanded_rows
            if any(
                set(words(identifier)) <= set(words(row[3]))
                for identifier in known_identifiers
            )
        ]
    required_groups = (
        [set().union(*(set(words(identifier)) for identifier in group))
         for group in (
             facets or [{identifier for identifier in identifiers
                         if strong_identifier(identifier, question)}]
         )]
        if identifiers and not known_identifiers else []
    )
    semantic_rows = expanded_rows[:24] if semantic_plan else []
    single_action = (
        ((operations, topics, set()),)
        if plain_source and len(request_parts) == 1 and len(operations) == 1 and topics
        and not (known_identifiers or required_groups or obligations[0] or semantic_plan
                 or helper_relation or failure_subject or required_calls or callback
                 or conversion or selector or single_input or output_type or implementation_required)
        and re.match(r"\s*(?:where|which\s+(?:function|method|routine))\b", positive_question, re.I)
        else ()
    )
    admission_clauses = single_action or (
        clauses if search_intent == "source" and not (referential_clauses or requires_stream_digest) else ()
    )
    single_witnesses = {}
    if not test_search and not known_identifiers:
        # JSON Lines support requires an executable with-block and handle.write.
        # Missing facts fall through to verification against the committed AST.
        required_terms = ("with", "write") if json_lines_append else ()
        expanded_rows = indexed_subject_filter(
            revision, scope, expanded_rows, topics, required_groups,
            required_terms=required_terms, clauses=admission_clauses,
        )
    if async_definition:
        expanded_rows = exclude_indexed_sync_definitions(revision, scope, expanded_rows)

    expanded_rows = expanded_rows[:80]
    if helper_relation:
        if group := bound_parallel_helpers(q, helper_modules(expanded_rows, helper_relation[1]), *helper_relation):
            return finish_bound_source(q, group, fields)
        return q.finish("insufficient_evidence", missing_helpers, **fields)
    supplemental_rows = posting_rows
    if clause_evidence_plan and operations:
        supplemental_rows = merge_discovery(posting_rows, [row for row in expanded_rows if any(
            terms & title_name_features(row[3])[0] and ops != operations for ops, terms in clause_evidence_plan
        )][:8])
    if (operations and not (known_identifiers or test_search or declaration_request
                            or property_request or async_definition or mapping_fields is not None)):
        expanded_rows = prune_source_files(
            revision, scope, expanded_rows, operations, topics, hints, required_groups,
            clauses=admission_clauses,
        )
    linked_rows = []
    neighbors = []
    constructed_context = {}
    discovery_clauses = (
        request_clauses or source_clauses(positive_question)
        if search_intent == "source" and not known_identifiers and not excluded
        and not requested_file(revision) and not (requires_mechanism or async_definition)
        else []
    )
    if discovery_clauses:
        with revision_snapshot(revision, scope, 1, include_failures=False) as (db, params, _):
            neighbors = linked_definitions(db, params, expanded_rows[:12])
        existing = {(row[0], row[3]) for row in expanded_rows}
        linked_rows = [
            row for row in neighbors if (row[0], row[3]) not in existing and not is_test_path(row[0])
            and (topics & (title_name_features(row[3])[0] | title_path_features(row[0])[0]))
        ][:8]
        expanded_rows.extend(linked_rows)
    constructor_terms = set()
    constructor_neighbors = set()
    if (neighbors and len(request_clauses) == 2 and request_clauses[0][0]
            and not request_clauses[1][0] and _CONSTRUCTION.search(operation_prose(request_parts[1]))):
        constructor_terms = request_clauses[1][1]
        constructor_neighbors = {(os.fsdecode(row[0]), row[3]) for row in neighbors}
    if obligations[0] and (plain_source or format_fallback) and not (
        semantic_plan or callback or selector or failure_subject or conversion or guard_subjects
        or implementation_required or placeholder_pair or property_request or mapping_fields is not None
        or file_and_parent_sync or replacement or requires_oversampling or requires_signature
        or json_lines_append or single_input or output_type or required_calls or helper_relation
    ):
        group = staged_source_witness(q, revision, scope, expanded_rows, obligations, topics)
        if group:
            result = finish_bound_source(q, group, fields, include_decorators=True)
            if result["status"] != "budget_exceeded":
                q.semantic_answer = True
                return result
            q.excerpts.clear()
    retained_rows = {(r[0], r[3]) for r in expanded_rows}
    if semantic_plan:
        # A verifier for an explicit relationship may recognize a different
        # operation than the keyword-based index screen. Keep bounded
        # candidates from the existing pool available to that verifier.
        supplemental_rows = merge_discovery(supplemental_rows, semantic_rows)
    extra_rows = [r for r in supplemental_rows if (r[0], r[3]) not in retained_rows]
    supplemental_keys = {(os.fsdecode(r[0]), r[3]) for r in extra_rows}
    if failure_subject:
        # The exception witness requires a handler in the very definition it
        # cites. Keep missing facts and verify every surviving candidate.
        expanded_rows = screen_source_subjects(
            q, expanded_rows, required_terms=("except",),
            required_origin=set().union(*failure_subject.values()),
        )
    elif not (
        test_search or known_identifiers or clause_evidence_plan
        or semantic_plan or collection_flag
    ):
        expanded_rows = screen_source_subjects(
            q, expanded_rows, topics, hints, required_groups, clauses=admission_clauses,
        )
    pending_verification = {}
    supports_prepared_operations = operations <= {"validate", "compute", "load", "save"}
    if allow_prepared and plain_source and supports_prepared_operations and len(request_parts) == 1 and not (
        input_contrast or single_action or serialization or allow_false_guard or requires_stream_digest
        or question_subtypes or exception_condition or atomic_request or known_identifiers
        or required_groups or extra_rows or named_test or module_level or implementation_required
        or placeholder_pair or file_and_parent_sync or replacement or requires_oversampling
        or requires_signature or json_lines_append or single_input or output_type or required_calls
        or mapping_fields is not None or failure_subject or conversion or semantic_plan or obligations[0]
        or callback or selector or collection_flag or clause_evidence_plan or discovery_clauses
        or re.search(r"\b(?:fallback|together|same\s+(?:function|routine)|uses?\s+it\s+to)\b",
                     positive_question, re.I)
        or returned_value_request(question, lambda part: request(part)[2])
    ):
        from .prepared_ranking import prepared_candidates

        prepared, pending_verification = prepared_candidates(
            q, expanded_rows, topics, hints, grounded_terms, title_matches, operations,
        )
        candidates.update(prepared)
    bound_exception_scan = bool(failure_subject) and not (
        semantic_plan or obligations[0] or clause_evidence_plan or collection_flag
    )
    if not pending_verification and not bound_exception_scan:
        q.prepare(os.fsdecode(row[0]) for row in [*expanded_rows, *extra_rows])
    if single_input and owner_terms:
        # Facts for the verified blob identify direct definitions. Only those
        # names can safely be used before parsing, since other rows can fall
        # back to a differently named definition at the same source line.
        facts = facts_for_verified_blobs(indexed_source_facts(revision, scope, expanded_rows), q.verified)
        expanded_rows = [
            row for row in expanded_rows
            if row[:2] + (row[3],) not in facts or title_contains_owner(row[3], owner_terms)
        ]
    replaced_owners = {}
    rows_to_parse = [] if pending_verification else [*expanded_rows, *extra_rows]
    if bound_exception_scan:
        rows_to_parse = bounded_exception_rows(
            q, rows_to_parse, failure_subject, known_identifiers, failure_candidates,
        )
    for row in rows_to_parse:
        path = os.fsdecode(row[0])
        name = row[3]
        is_test = is_test_path(row[0])
        key = (path, name)
        if key in candidates:
            continue
        src = q.load(path)
        if not src or src.tree is None:
            continue
        defs = definitions(src.tree)
        node = defs.get(name)
        if node is None:
            name, node = next(
                ((local, n) for local, n in defs.items() if n.lineno == row[4]), (name, None),
            )
        if node is None:
            continue
        if named_test and name != named_test and ("." in named_test or not name.endswith("." + named_test)):
            continue
        if module_level and node not in src.tree.body:
            continue
        if async_definition and not isinstance(node, ast.AsyncFunctionDef):
            continue
        if (implementation_required and not test_search) or placeholder_pair:
            stub = documented_placeholder(node)
            if implementation_required and stub:
                continue
            if placeholder_pair and (
                not stub or not placeholder_subject <= title_name_features(name)[0] | title_path_features(row[0])[0]
            ):
                continue
        if file_and_parent_sync and (
            not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            or not syncs_file_and_parent(src.tree, node, PurePosixPath(path))
        ):
            continue
        if replacement and (
            not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            or not writes_existing_key(node, replacement["field"])
        ):
            continue
        if requires_oversampling and (
            not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            or not any(isinstance(call, ast.Call) and "oversample" in operation_words(dotted(call.func))
                       for call in local_nodes(node))
        ):
            continue
        if requires_signature and (
            not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            or not verifies_signature(node, src.path, trusted_signer, words)
        ):
            continue
        if json_lines_append and (
            not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            or not appends_json_lines(src.tree, node, src.path, "validate" in operations)
        ):
            continue
        if single_input:
            if not owner_terms or not title_contains_owner(name, owner_terms):
                continue
            if not returns_for_single_input(src, node, single_selector, single_fields):
                continue
        if requires_data_evidence and (
            not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            or not satisfies_source_data(src, node, data_requirements)
        ):
            continue
        if output_type and (
            not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            or not returns_constructed_type(src, node, output_type, producer_input)
        ):
            continue
        if requires_action_evidence and (
            not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            or not satisfies_source_actions(src, node, action_requirements)
        ):
            continue
        if required_calls:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            called = {dotted(item.func) for item in local_nodes(node) if isinstance(item, ast.Call)}
            if not required_calls <= called | {target.rsplit(".", 1)[-1] for target in called}:
                continue
        is_declaration = (
            isinstance(node, ast.ClassDef) and declaration_request and not test_search
        )
        if field_list and not is_declaration:
            continue
        if is_declaration:
            if re.search(r"\bhow\b", positive_question, re.I):
                continue
            if known_identifiers and not any(
                name == identifier or name.endswith("." + identifier)
                for identifier in known_identifiers
            ):
                continue
            if operations and not (relation_only and operations == {"save"}):
                # A schema declaration cannot substitute for executable
                # restoration/validation/computation requested in the query.
                continue
            # Class fields and enum members are source declarations. References
            # in methods must not stand in for their declaration or contribute
            # incidental operations to a field/type lookup.
            members = [
                n for n in node.body if isinstance(n, (ast.Assign, ast.AnnAssign))
            ]
            if not members or (field_list and not has_declared_fields(members, field_list)):
                continue
            node = copy.copy(node)
            node.body = members
            node._indexed_nodes = None
            node.end_lineno = members[-1].end_lineno
        elif not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if (
            re.search(r"\bfields?\s+of\b", positive_question, re.I)
            and known_identifiers
            and not is_declaration
        ):
            continue
        module_imports, _, module_names = (
            bindings(src.tree, PurePosixPath(path))
            if property_request
            else ({}, set(), set())
        )
        lexical_names = set()
        if property_request:
            parts = name.split(".")
            for end in range(1, len(parts)):
                ancestor = defs.get(".".join(parts[:end]))
                if ancestor is not None:
                    lexical_names.update(bindings(ancestor, PurePosixPath(path))[2])
        if property_request and not (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and any(
                (
                    dotted(d) == "property"
                    and "property" not in module_names | lexical_names
                )
                or (
                    module_imports.get(dotted(d)) == "builtins.property"
                    and dotted(d) not in lexical_names
                )
                for d in node.decorator_list
            )
        ):
            continue
        key = (path, name)
        if key in candidates:
            continue
        owner_name = name.split(".")[0] if "." in name else None
        owner = defs.get(owner_name) if owner_name else None
        if mapping_fields is not None and not returns_serialized_mapping(src, owner, node, mapping_fields):
            continue
        if isinstance(owner, ast.ClassDef):
            owner_key = path, owner_name
            if owner_key not in replaced_owners:
                methods = {member.name for member in owner.body
                           if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))}
                replaced_owners[owner_key] = not methods.isdisjoint(
                    replaced_methods(src.tree, float("inf"), owner.name)
                )
            if replaced_owners[owner_key]:
                continue
        if is_test and not node.name.startswith("test_"):
            continue
        if is_test and sync_tests and any(isinstance(item, ast.AsyncFunctionDef)
                                          for item in ast.walk(node)):
            continue
        if is_test and re.search(
            r"\b(?:reject\w*|refus\w*|invalid|malformed|damaged|corrupt\w*)\b",
            operation_prose(question),
            re.I,
        ):
            rejection_assertion = any(
                (
                    isinstance(item, ast.Call)
                    and (
                        dotted(item.func).rsplit(".", 1)[-1] == "raises"
                        or dotted(item.func)
                        .rsplit(".", 1)[-1]
                        .startswith("assertRaises")
                    )
                )
                or (
                    isinstance(item, ast.Assert)
                    and (
                        isinstance(item.test, ast.UnaryOp)
                        and isinstance(item.test.op, ast.Not)
                        or isinstance(item.test, ast.Compare)
                        and any(
                            isinstance(value, ast.Constant) and value.value is False
                            for value in item.test.comparators
                        )
                    )
                )
                for item in ast.walk(node)
            )
            if not rejection_assertion:
                continue
        symbol_terms, _ = title_name_features(name)
        path_terms, secondary = title_path_features(row[0])
        named_subject = symbol_terms | path_terms
        if failure_subject and (
            is_declaration or not any(forms & named_subject for forms in failure_subject.values())
        ):
            continue
        executable, executable_terms, executable_ops = executable_facts(
            src, node, include_nested=is_test
        )
        node_name_words = words(node.name)
        declared_ops = operation_words(node_name_words[0]) if node_name_words else set()
        # An explicit subject's clause can require an operation that differs
        # from the global query's operations.
        exact_subjects = [
            identifier for identifier in known_identifiers
            if name == identifier or name.endswith("." + identifier)
        ]
        local_operations = (
            set().union(*(clause_operations(symbol_clause(positive_question, identifier))
                          for identifier in exact_subjects))
            if exact_subjects else operations
        )
        if is_declaration:
            local_operations = set()
        wanted = operations | local_operations
        if clause_evidence_plan:
            wanted |= set().union(*(ops for ops, _ in clause_evidence_plan))
        structural_ops = structural_operations(node, local_nodes, dotted, wanted)
        if requires_stream_digest:
            if not exact_subjects or not isinstance(node, FUNCTION) or not streams_file_digest(src, node):
                continue
            structural_ops.update(("load", "compute"))
        if mapping_fields is not None:
            structural_ops.add("save")
        if serialization and "save" in local_operations and returns_bound_json(src, node):
            structural_ops.add("save")
        observed_ops = declared_ops | executable_ops | structural_ops
        mutation = "mutate" in wanted and any(
            (
                isinstance(n, (ast.Attribute, ast.Subscript))
                and isinstance(n.ctx, ast.Store)
            )
            or (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr
                in {"add", "append", "update", "clear", "discard", "remove", "pop"}
            )
            or (
                isinstance(n, ast.keyword)
                and n.arg is not None
                and set(words(n.arg)) & topics
            )
            for n in local_nodes(node)
        )
        if mutation:
            observed_ops.add("mutate")
        else:
            observed_ops.discard("mutate")
        if "validate" in wanted and (
            contains_guarded_raise(node)
            or allow_false_guard and isinstance(node, FUNCTION) and not is_test
            and src.entry.oid == row[1] and missing_key_response(node)
            or is_test and (any(isinstance(n, ast.Assert) for n in ast.walk(node)) or "raises" in executable)
        ):
            observed_ops.add("validate")
        if (behavior_requirements or collection_flag) and owner_name:
            # Acronyms are one posting in the index. Split the owner only at
            # verification so a shared vocabulary term can bind the witness.
            owner_words = set(words(re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", owner_name)))
        else:
            owner_words = set()
        if clause_evidence_plan and src.entry.oid == row[1] and isinstance(node, FUNCTION) and not is_test and (
            not grounded_terms or (behavior_requirements and collection_topics & owner_words)
            or len(grounded_terms & (symbol_terms | syntax_terms(node, source=src))) >= 2
        ):
            evidence_ops = observed_ops
            if "publish" in wanted and "save" in observed_ops and publishes_written_path(node):
                evidence_ops = observed_ops | {"publish"}
            evidence_terms = syntax_terms(node, source=src) | executable_terms
            scores = requirement_scores(clause_evidence_plan, symbol_terms, executable_terms, evidence_terms,
                                        evidence_ops, declared_ops)
            if behavior_requirements:
                owner_anchors = collection_topics & owner_words
                source_anchors = collection_topics & (symbol_terms | executable_terms)
                shapes = (
                    collection_cardinality(node, src.path, owner, requested=behavior_requirements.values())
                    if owner_anchors or len(source_anchors) >= 2 else ()
                )
                for index, shape in behavior_requirements.items():
                    scores.pop(index, None)
                    if shape in shapes:
                        scores[index] = 10 + 4 * len(owner_anchors) + len(source_anchors)
            if scores:
                q.requirement_evidence[key] = (scores, src, node)
        if (collection_flag and isinstance(node, FUNCTION) and not is_test and src.entry.oid == row[1]
                and (topics - {collection_flag, "flag", "switch", "option", "decide"})
                    & (symbol_terms | owner_words | executable_terms)
                and guarded_collection_write(node, collection_flag)):
            verified_branches.append((name, src, node))
        if semantic_plan and isinstance(node, FUNCTION) and not is_test and src.entry.oid == row[1]:
            if scores := score_plan(semantic_plan, node, symbol_terms, lambda text: set(words(text))):
                verified_requirements[key] = (scores, name, src, node)
        if key in supplemental_keys:
            continue
        constructor_calls = set()
        if local_operations and not (local_operations & observed_ops):
            leaf = name.rsplit(".", 1)[-1]
            if (key in constructor_neighbors and not is_test and isinstance(owner, ast.ClassDef)
                    and isinstance(node, FUNCTION) and constructor_terms & title_name_features(leaf)[0]):
                constructor_calls = returned_constructor_method_inputs(src, node)
            if not constructor_calls:
                continue
        # A function whose declared purpose is the opposite requested operation
        # cannot be admitted on incidental loads/saves in its body.
        if (
            "load" in operations
            and "save" not in operations
            and "save" in declared_ops
            and "load" not in declared_ops
        ):
            continue
        if (
            "save" in operations
            and "load" not in operations
            and "load" in declared_ops
            and "save" not in declared_ops
        ):
            continue
        if excluded & declared_ops and not (operations & declared_ops):
            continue
        identifier_terms = symbol_terms | executable_terms if is_test else symbol_terms
        if known_identifiers and not mixed_clause_subjects and not any(
            set(words(identifier)) <= identifier_terms
            for identifier in known_identifiers
        ):
            continue
        if failure_subject:
            # An owner was already bound to a failure subject. Only explicit
            # identifier groups can still depend on the complete syntax.
            if not all(forms & (named_subject | executable_terms) for forms in failure_subject.values()):
                continue
            if required_groups and not any(group <= executable_terms for group in required_groups):
                available = executable_terms | syntax_terms(node, source=src)
                if not any(group <= available for group in required_groups):
                    continue
            if outcome := exception_outcome(src, node):
                score = (
                    len(exact_subjects),
                    sum(bool(forms & symbol_terms) for forms in failure_subject.values()),
                    sum(bool(forms & path_terms) for forms in failure_subject.values()),
                )
                failure_candidates[key] = (score, src, node, outcome)
            continue
        body_terms = executable_terms
        # The full syntax only matters when it could change subject overlap,
        # body-only hints, or the required identifier groups.
        if (not topics <= symbol_terms | path_terms | executable_terms
                or not hints <= executable_terms
                or (required_groups and not any(group <= executable_terms for group in required_groups))):
            body_terms = syntax_terms(node, source=src) | executable_terms
        if is_declaration and known_identifiers:
            declared_fields = {
                target.id
                for member in node.body
                for target in (
                    member.targets
                    if isinstance(member, ast.Assign)
                    else [member.target]
                )
                if isinstance(target, ast.Name)
            }
            required_fields = {
                identifier.rsplit(".", 1)[-1]
                for identifier in identifiers
                if strong_identifier(identifier, question)
                and identifier not in known_identifiers
            }
            if not required_fields <= declared_fields:
                continue
        if grounded_terms and len(grounded_terms & (symbol_terms | body_terms)) < 2:
            continue
        subject = topics & (symbol_terms | path_terms | body_terms)
        if not subject:
            continue
        if required_groups and not any(group <= body_terms for group in required_groups):
            continue
        if conversion and (is_declaration or not returns_conversion(src, node, conversion)):
            continue
        grounded_clauses = None
        if single_action and src.entry.oid == row[1] and not is_declaration and (
            not node.decorator_list and may_supply_clause(single_action, name, body_terms)
        ):
            owner_scope = defs.get(name.rpartition(".")[0], src.tree)
            if (isinstance(owner_scope, (ast.Module, ast.ClassDef)) and node in owner_scope.body
                    and node.name in bindings(owner_scope, src.path)[1]
                    and (owner_scope is src.tree or (
                        owner_scope in src.tree.body and owner_scope.name in bindings(src.tree, src.path)[1]
                    ))):
                if executable_clause_coverage(single_action, src, node, name, declared_ops):
                    single_witnesses[key] = name, src, node
        hint_subject = hints & (symbol_terms | path_terms)
        if (
            not (topics & (symbol_terms | path_terms))
            and len(subject) < 2
            and not hint_subject
            and not (
                is_test
                and known_identifiers
                and any(
                    set(words(identifier)) <= executable_terms
                    for identifier in known_identifiers
                )
            )
        ):
            # A clause verified against its own executable subject need not
            # share a second word with the rest of the question.
            if not admission_clauses or is_declaration or src.entry.oid != row[1]:
                continue
            if single_action:
                if key not in single_witnesses:
                    continue
            else:
                grounded_clauses = executable_clause_coverage(clauses, src, node, name, declared_ops)
                if not grounded_clauses:
                    continue
        score = (
            6 * title_matches(symbol_terms)
            + 2 * len(topics & path_terms)
            + len(subject)
            + 2 * len(topics & executable_terms)
            + 5 * len(operations & declared_ops)
            + 2 * len(operations & observed_ops)
            + 6 * len(hints & symbol_terms)
            + 2 * len(hints & path_terms)
            + len(hints & body_terms)
        )
        if exception_condition and not is_declaration:
            # An exception handler is stronger evidence for an exception
            # scenario than an owner name or a registration method.
            handlers = [
                n for n in local_nodes(node)
                if isinstance(n, ast.ExceptHandler)
            ]
            score += 12 * bool(handlers)
        if is_declaration:
            score += 12

        if is_test:
            assertion_terms = set()
            for item in ast.walk(node):
                if isinstance(item, ast.Assert):
                    assertion_terms.update(syntax_terms(item.test))
                elif isinstance(item, ast.Call) and dotted(item.func).rsplit(".", 1)[
                    -1
                ].lstrip("_").startswith("assert"):
                    assertion_terms.update(syntax_terms(item))
            score += 8 * len(topics & assertion_terms)
        score += 10 * sum(
            name == identifier or name.endswith("." + identifier)
            for identifier in known_identifiers
        )

        # Preserve distinctions within a synonym family in the ranking. Reading
        # bytes is related to restoration, but a restore/resume entrypoint is
        # the better context for a restoration request.
        score += 8 * len(question_subtypes & persistence_subtypes(node_name_words))
        if atomic_request and any(
            dotted(n.func).endswith("replace")
            for n in ast.walk(node)
            if isinstance(n, ast.Call)
        ):
            score += 8
        if secondary:
            score -= 5
        if any(
            isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef))
            and parent is not node
            and parent.lineno < node.lineno <= parent.end_lineno
            for parent in defs.values()
        ):
            score -= 4
        if clauses and not is_declaration:
            coverage[key] = grounded_clauses if grounded_clauses is not None else executable_clause_coverage(
                clauses, src, node, name, declared_ops
            )
            if requires_stream_digest:
                # The read and digest update form one checked value flow across
                # statements. Neither statement independently proves both.
                facts = stream_terms | {"byte", "content", "digest", "checksum", "algorithm"}
                coverage[key].update(clause_matches(clauses, name, facts, {"load", "compute"}, declared_ops))
        if is_test and decorator_test_request and exercises_decorator(node, topics):
            decorator_witnesses.add(key)
        if constructor_calls:
            constructed_context[key] = constructor_calls
        candidates[key] = (score, src, node, subject, observed_ops)
    if len(single_witnesses) == 1:
        group = tuple(single_witnesses.values())
        result = finish_bound_source(q, group, fields, include_decorators=True)
        if result["status"] != "budget_exceeded":
            q.semantic_answer = True
            return result
        q.excerpts.clear()
    if semantic_plan and verified_requirements:
        full = [item for item in verified_requirements.values() if len(item[0]) == len(semantic_plan)]
        if full:
            ranked_plans = sorted(full, key=lambda item: -sum(item[0].values()))
            if len(ranked_plans) == 1 or sum(ranked_plans[0][0].values()) > sum(ranked_plans[1][0].values()):
                q.semantic_answer = True
                return finish_bound_source(q, [ranked_plans[0][1:]], fields, include_decorators=True)
        elif group := complete_owner_group(verified_requirements, len(semantic_plan)):
            result = finish_bound_source(q, group, fields, include_decorators=True)
            if result["status"] != "budget_exceeded":
                q.semantic_answer = True
                return result
            q.excerpts.clear()
    if not known_identifiers and obligations[0]:
        shortlist_blobs = {(os.fsdecode(row[0]), row[3]): row[1] for row in expanded_rows}
        matching = [(name, src, node) for (path, name), (_, src, node, _, _) in candidates.items()
                    if shortlist_blobs.get((path, name)) == src.entry.oid and isinstance(node, FUNCTION)
                    and satisfies_source_obligations(obligations, node, words)]
        if len(matching) == 1:
            q.semantic_answer = True
            return finish_bound_source(q, matching, fields, include_decorators=True)
    if format_fallback:
        return q.finish("insufficient_evidence", "No unique committed source covers the requested formatting behavior.", **fields)
    if collection_flag:
        if len(verified_branches) == 1:
            return finish_bound_source(q, verified_branches, fields)
        return q.finish("insufficient_evidence", "No unique committed branch matches both requested effects.", **fields)
    if failure_subject:
        if failure_candidates:
            high = max(item[0] for item in failure_candidates.values())
            best = [(key, src, node, outcome) for key, (score, src, node, outcome)
                    in failure_candidates.items() if score == high]
            (_, name), src, node, outcome = min(
                best, key=lambda item: (isinstance(item[2], ast.AsyncFunctionDef), item[0])
            )
            variants = {type(item[2]) for item in best}
            if len(best) == len(variants) and all(
                other_src is src and same_outcome(outcome, other) for _, other_src, _, other in best
            ):
                group = [(name, src, node)]
                if wrapper := outcome[0]:
                    group.append((wrapper.name, src, wrapper))
                return finish_bound_source(q, group, fields)
        return q.finish(
            "insufficient_evidence",
            "No unambiguous committed exception outcome matches the requested operation.",
            **fields,
        )
    if conversion:
        best = sorted(candidates.items(), key=lambda item: (-item[1][0], item[0]))[:2]
        if best and (len(best) == 1 or best[0][1][0] > best[1][1][0]):
            (_, name), (_, src, node, _, _) = best[0]
            return finish_bound_source(q, [(name, src, node)], fields)
        return q.finish(
            "insufficient_evidence",
            "No unambiguous committed value flow matches the requested input and output.",
            **fields,
        )
    if single_input:
        if len(candidates) != 1:
            return q.finish("insufficient_evidence", "No unique return for the requested single-input condition.", **fields)
        (_, name), (_, src, node, _, _) = next(iter(candidates.items()))
        return finish_bound_source(q, [(name, src, node)], fields)
    if placeholder_pair:
        if len(candidates) != 2:
            return q.finish(
                "insufficient_evidence",
                "Could not identify two distinct placeholder reports for the requested subject.",
                **fields,
            )
        group = [(name, src, node) for (_, name), (_, src, node, _, _) in sorted(candidates.items())]
        return finish_bound_source(q, group, fields)
    if callback:
        if group := callback_group(q, revision, scope, candidates, callback):
            return finish_bound_source(q, group, fields)
        return q.finish(
            "insufficient_evidence",
            "No committed wiring binds the requested notification and handler.",
            **fields,
        )
    if selector:
        matching = [(name, src, node) for (_, name), (_, src, node, _, _) in candidates.items()
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and shared_selector(node, selector)]
        if len(matching) == 1:
            return finish_bound_source(q, matching, fields)
        return q.finish(
            "insufficient_evidence",
            "No unique committed branch applies both named alternatives and conditions.",
            **fields,
        )
    positive_fields, typed_parts = None, ()
    if search_intent == "source" and not (excluded or clauses or requires_mechanism):
        positive_fields = re.search(
            r"^(.+?\bprecedence)\s+and\s+(?:the\s+)?validators?\s+enforc\w*\s+positive\s+([^?.]+)",
            positive_question, re.I,
        )
        typed_parts = navigation_parts(positive_question, ())
    # One bounded source-context hop: a method writes a field which another
    # method of the same class reads while performing the requested operation.
    # This is a navigation hint, not proof of dispatch, call order or behavior.
    relationships = {}
    property_parents = {}
    roots = [] if file_and_parent_sync or replacement or requires_oversampling or requires_signature or json_lines_append else sorted(
        (item for item in candidates.items() if item[0] not in constructed_context),
        key=lambda item: (-item[1][0], item[0])
    )[:4]
    def materialize(key, entry):
        if entry[1] is None:
            from .prepared_ranking import hydrate_candidate

            entry = hydrate_candidate(q, key, entry, pending_verification[key],
                                      topics, hints, grounded_terms, title_matches, operations)
            candidates[key] = entry
        return entry

    if pending_verification:
        # These roots are opened to find same-class links. A module-level
        # function has no such links. Keep it pending unless a subsequent
        # structural selector needs source before ordinary excerpt selection.
        if not (positive_fields or typed_parts or guard_subjects or clauses):
            roots = [(key, entry) for key, entry in roots if "." in key[1]]
        q.prepare(path for (path, _), _ in roots)
    for key, entry in roots:
        path, name = key
        score, src, node, subject, observed_ops = materialize(key, entry)
        defs = definitions(src.tree)
        prefix = name.rpartition(".")[0]
        owner = defs.get(prefix)
        for getter in property_dependencies(src, owner, node):
            if excluded & operation_words(getter.name):
                continue
            getter_name = prefix + "." + getter.name
            key = (path, getter_name)
            if key not in candidates or key in property_parents:
                property_parents.setdefault(key, set()).add((path, name))
            candidates[key] = (max(score * 0.75, candidates.get(key, (0,))[0]),
                               src, getter, subject, operation_words(code_text(src, getter)))
            relationships[key] = "same_class_property_reference; runtime dispatch unverified"
        if not isinstance(owner, ast.ClassDef) or not operations:
            continue
        writes = {
            dotted(n)
            for n in ast.walk(node)
            if isinstance(n, ast.Attribute)
            and isinstance(n.ctx, ast.Store)
            and dotted(n).startswith("self.")
        }
        if not writes:
            continue
        for related_name, related in defs.items():
            if (
                related_name.rpartition(".")[0] != prefix
                or related is node
                or not isinstance(related, (ast.FunctionDef, ast.AsyncFunctionDef))
            ):
                continue
            reads = {
                dotted(n)
                for n in ast.walk(related)
                if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load)
            }
            related_ops = operation_words(code_text(src, related))
            if not writes & reads or not related_ops & operations:
                continue
            key = (path, related_name)
            # Prefer linked consumer context over a disconnected lexical match.
            candidates[key] = (
                max(score * 0.75, candidates.get(key, (0,))[0]),
                src,
                related,
                subject,
                related_ops,
            )
            relationships[key] = (
                "same_class_field_use; execution order and dispatch unverified"
            )
            break
    count_constraint = stated_test_count(positive_question) if only_tests else None
    score_counts = Counter(candidate[0] for candidate in candidates.values()) if count_constraint else {}

    def rank_key(item):
        key, (score, source, node, _, _) = item
        count_matched = (count_constraint is not None and score_counts[score] > 1
                         and repeats_counted_action(source, node, count_constraint))
        return -score, -count_matched, key

    ranked = sorted(
        (item for item in candidates.items()
         if item[0] not in constructed_context and
         (not decorator_witnesses or item[0] in decorator_witnesses)),
        key=rank_key,
    )
    if not ranked:
        if json_lines_append and restrict_write_discovery:
            # Subject terms can be indexed in a different span of a valid
            # writer. Retry discovery once with the broader lexical match.
            return source_search(revision, question, scope, max_bytes, restrict_write_discovery=False, symbol_hints=symbol_hints)
        return q.finish(
            "insufficient_evidence",
            "No eligible source function matches the requested subject and operation.",
            **fields,
        )

    if input_contrast and (group := input_contrast_group(ranked, input_contrast)):
        result = finish_bound_source(q, group, fields)
        if result["status"] != "budget_exceeded":
            q.semantic_answer = True
            return result
        q.excerpts.clear()

    if plain_source and not (operations or known_identifiers or obligations[0] or semantic_plan):
        plan = returned_value_request(question, lambda part: request(part)[2])
        if plan and (group := returned_value_group(
            ranked, plan, words,
            lambda name: title_name_features(name)[0],
            lambda path: title_path_features(os.fsencode(path))[0],
        )):
            result = finish_bound_source(q, group, fields)
            if result["status"] != "budget_exceeded":
                q.semantic_answer = True
                return result
            q.excerpts.clear()

    if search_intent == "source" and "fallback" in topics and not clauses and not excluded and not requires_mechanism:
        literal_request = re.search(
            r"\b(?:legal|allowed|permitted|valid)\s+([\w /-]+?)\s+literals?\b",
            positive_question, re.I,
        )
        if literal_request:
            literal_fields = set(words(literal_request[1])) - {"and", "or"}
            linked = []
            for (_, name), (_, src, node, _, _) in ranked:
                support = literal_fallback(src, node, literal_fields, topics)
                if support:
                    linked.append([(name, src, node), *support])
                    if len(linked) > 1:
                        break
            if len(linked) == 1:
                return finish_bound_source(q, linked[0], fields)

    def finish_source():
        reason = (
            "Partial source evidence: verified linked context exceeded the response budget."
            if linked_context_over_budget else
            "Relevant source passages, not a complete behavioral answer or test proof. Multiple API variants may differ; inspect the cited conditions and callers."
        )
        return q.finish(
            "source_evidence",
            reason,
            requested_operations=sorted(operations),
            excluded_operations=sorted(excluded),
            unmatched_terms=unknown,
            **fields,
        )

    role_scores = {}
    for (candidate_path, _), (base, *_) in ranked:
        role = (
            "test"
            if "/tests/" in "/" + candidate_path
            or candidate_path.rsplit("/", 1)[-1].startswith("test_")
            else "implementation"
        )
        role_scores[role] = max(role_scores.get(role, 0), base)
    required_roles = {"implementation", "test"} if search_intent == "source_and_tests" else set()
    if not required_roles <= role_scores.keys():
        return q.finish("insufficient_evidence", "Both implementation and test source are required.", **fields)
    over_budget_roles = set()
    counts = Counter()
    selected = []
    selected_keys = set()
    covered_subjects, covered_ops, covered_identifiers, covered_roles = (
        set(),
        set(),
        set(),
        set(),
    )
    # Explicitly named qualified definitions in separate clauses are
    # independently required. Ambiguous prose remains source navigation.
    required_symbols = set()
    if len(facets) > 1 and search_intent == "source":
        required_symbols = {
            identifier for group in facets for identifier in group
            if "." in identifier and identifier in known_identifiers
        }
    over_budget_symbols = set()
    remaining_clauses = set(range(len(clauses)))
    possible_clauses = set().union(*(coverage.get(key, set()) for key, _ in ranked))
    if not remaining_clauses <= possible_clauses:
        return q.finish("insufficient_evidence", "No executable evidence for every requested operation.", **fields)
    if search_intent == "source_and_tests" and re.search(
        r"\b(?:its\s+(?:own\s+)?tests?|tests?\s+(?:for|of)\s+it)\b", positive_question, re.I,
    ):
        if pair := linked_test_source(q, ranked, coverage, remaining_clauses):
            for ((_, name), source, node), role in zip(pair, ("implementation", "test"), strict=True):
                add_bound_source(q, (name, source, node), role)
            return q.finish(
                "source_evidence", "Committed implementation and test source linked by a static call.",
                **fields,
            )
        return q.finish("insufficient_evidence", "No eligible test statically calls the requested implementation.", **fields)
    conditional_return = bool(re.match(
        r"\s*what\s+(?:does|do)\b[^?;]*?\breturn\s+(?:when|if)\b",
        positive_question,
        re.I,
    )) and not re.search(r"\band\s+(?:what|which|how|where)\b", positive_question, re.I)
    context_subject = None
    if search_intent == "source" and not clauses and not required_symbols:
        target = re.search(r"\bfor\s+([\w ,/-]+?)\s*[.?!]?\s*$", positive_question, re.I)
        if target and not re.search(r"(?<!,)\s+(?:and|or)\s+", target[1], re.I):
            final_word = re.search(r"\w+$", target[1])
            if final_word and (head_terms := words(final_word[0])) and head_terms[0] in topics:
                context_subject = head_terms[0]
    remaining_candidates = list(ranked)
    # A term introduced by a disconnected candidate does not establish
    # another obligation for a single source request. Keep the lexical
    # coverage lane for multi-part requests whose relationships are unresolved.
    allow_lexical_context = search_intent != "source" or len(request_parts) > 1
    named_context = set() if allow_lexical_context else exact_acronym_candidates(positive_question, ranked)
    if positive_fields or typed_parts:
        group = ()
        if positive_fields:
            group = positive_field_group(ranked, *positive_fields.groups())
        elif (typed_parts and "identity" in navigation_terms(typed_parts[0])
                and {"duplicate", "binding"} <= navigation_terms(typed_parts[1])):
            group = typed_collection_group(ranked, *typed_parts)
        if group:
            return finish_bound_source(q, group, fields, include_decorators=True)
    if (search_intent == "source" and not (excluded or clauses or requires_mechanism)
            and (group := bound_stop_predicate(ranked, positive_question))):
        return finish_bound_source(q, group, fields)
    if (search_intent == "source" and not (excluded or clauses or requires_mechanism or guard_subjects)
            and (group := connected_body_pair(ranked, positive_question))):
        answer = finish_bound_source(q, group, fields)
        if answer["status"] != "budget_exceeded":
            return answer
        q.excerpts.clear()
    if guard_subjects := guard_subjects or duplicate_guard_subjects(discovery_clauses):
        return select_duplicate_guards(q, ranked, guard_subjects, fields)
    def fit_required_clauses():
        if search_intent != "source" or required_symbols or property_parents or not 2 <= len(clauses) <= 4:
            return None
        previous = q.excerpts[:]
        q.excerpts.clear()
        if group := clause_budget_group(q, ranked, coverage, len(clauses), fields):
            return finish_bound_source(q, group, fields, include_decorators=True)
        q.excerpts.extend(previous)
        return None

    linked_context = {}
    linked_context_over_budget = False
    linked_followup = False
    indexed_neighbors = {(os.fsdecode(row[0]), row[3]) for row in neighbors}
    priorities = []
    while remaining_candidates and len(selected) < 4:
        if referential_clauses and not remaining_clauses:
            break

        def utility(item):
            (
                (candidate_path, candidate_name),
                (base, _, _, subject_terms, candidate_ops),
            ) = item
            ids = {
                identifier
                for identifier in known_identifiers
                if candidate_name == identifier
                or candidate_name.endswith("." + identifier)
            }
            role = (
                "test"
                if "/tests/" in "/" + candidate_path
                or candidate_path.rsplit("/", 1)[-1].startswith("test_")
                else "implementation"
            )
            diversity = 12 * len(ids - covered_identifiers) + 4 * len(
                (candidate_ops & operations) - covered_ops
            )
            if re.search(r"\b(?:and|also|both)\b", question, re.I):
                diversity += 3 * len(subject_terms - covered_subjects)
            if search_intent == "source_and_tests" and role not in covered_roles:
                diversity += 16
            key = candidate_path, candidate_name
            # Cover required clauses before considering optional context.
            return (len(coverage.get(key, set()) & remaining_clauses),
                    role in (required_roles - covered_roles),
                    key in linked_context,
                    base + diversity)

        # Rejections leave the coverage used by utility untouched.
        if not priorities:
            # A stable descending ordering must preserve the first candidate on ties.
            priorities = sorted(remaining_candidates, key=utility, reverse=True)[::-1]
        item = priorities.pop()
        remaining_candidates.remove(item)
        (path, name), (score, src, node, subject, observed_ops) = item
        if (path, name) in property_parents and not property_parents[path, name] & selected_keys:
            continue
        role = (
            "test"
            if "/tests/" in "/" + path or path.rsplit("/", 1)[-1].startswith("test_")
            else "implementation"
        )
        reference_score = (
            role_scores[role]
            if search_intent == "source_and_tests"
            else ranked[0][1][0]
        )
        ids = {
            identifier
            for identifier in known_identifiers
            if name == identifier or name.endswith("." + identifier)
        }
        required = (ids & required_symbols) - covered_identifiers
        new_clauses = coverage.get((path, name), set()) & remaining_clauses
        contributes_link = (path, name) in linked_context
        if linked_context_over_budget and not contributes_link:
            # Verified alternatives sort first. Disconnected excerpts cannot
            # replace the linked follow-up once those alternatives are exhausted.
            break
        if remaining_clauses and not new_clauses:
            continue
        if (linked_followup and not (required or new_clauses or contributes_link)
                and (path, name) not in relationships
                and not (ids - covered_identifiers or (observed_ops & operations) - covered_ops)
                and not subject & discovery_clauses[0][1]):
            # Once the requested follow-up operation has a cited call edge,
            # stray follow-up terms alone do not justify disconnected context.
            continue
        if (not required and not new_clauses
                and (counts[path] >= 2 or score < reference_score * 0.55 and not contributes_link)):
            continue
        # Words from a condition describe when the return applies. A separate
        # passage matching only those words cannot establish the return value.
        shares_subject = context_subject not in covered_subjects or context_subject in subject
        contributes = (
            ((allow_lexical_context or (path, name) in named_context)
             and not conditional_return and shares_subject and subject - covered_subjects)
            or (observed_ops & operations) - covered_ops
            or ids - covered_identifiers
            or (search_intent == "source_and_tests" and role not in covered_roles)
            or (path, name) in relationships
            or contributes_link
            or (
                name in selected
                and subject >= covered_subjects
                and operations <= observed_ops
            )
        )
        if selected and not contributes and not new_clauses:
            continue
        if src is None:
            score, src, node, subject, observed_ops = materialize((path, name), candidates[(path, name)])
        # Allocate against already retained passages rather than expanding every
        # function independently and then discarding all lower-ranked context.
        remaining = max_bytes - result_size(q.excerpts)
        parameterized = role == "test" and any(
            isinstance(decorator, ast.Call)
            and (dotted(decorator.func).split(".")[-1] == "parametrize"
                 or dotted(decorator.func) == "parameterized.expand")
            for decorator in node.decorator_list
        )
        if required or new_clauses or contributes_link or parameterized or requires_mechanism or mapping_fields is not None:
            lo, hi = node.lineno, node.end_lineno
        else:
            lo, hi = window(
                src, node, topics, operations, remaining,
                prepared=lambda: prepared_window(revision, scope, src, node),
            )
        include_decorators = property_request or parameterized or (field_list and isinstance(node, ast.ClassDef))
        if include_decorators:
            lo = min([lo, *(d.lineno for d in node.decorator_list)])
        role = (
            "test"
            if "/tests/" in "/" + path or path.rsplit("/", 1)[-1].startswith("test_")
            else "implementation"
        )
        q.add(src, lo, role, hi)
        hit = q.excerpts[-1]
        raw = b"\n".join(src.lines[lo - 1 : hi])
        try:
            raw.decode("utf-8")
            encoding = "utf-8"
        except UnicodeDecodeError:
            encoding = "iso-8859-1"
        hit.update(
            anchor_line=lo,
            encoding=encoding,
            symbol=name,
            match_terms=sorted(subject),
            operations=sorted(observed_ops & operations),
            context_truncated=((lo > node.lineno if include_decorators else lo != node.lineno)
                               or hi != node.end_lineno),
        )
        if (path, name) in relationships:
            hit["relationship_hint"] = relationships[(path, name)]
        if contributes_link:
            hit["relationship_hint"] = (
                f"static_call_{linked_context[path, name]}; runtime dispatch unverified"
            )
        if finish_source()["status"] == "budget_exceeded":
            if not selected:
                fallback = fit_required_clauses()
                return fallback if fallback is not None else finish_source()
            q.excerpts.pop()
            if (contributes_link and len(selected) == 1 and len(discovery_clauses) == 2
                    and search_intent == "source" and not (clauses or required_symbols)):
                linked_context_over_budget = True
            over_budget_symbols.update(required)
            over_budget_roles.add(role)
            continue
        linked_context_over_budget = False
        counts[path] += 1
        selected.append(name)
        priorities.clear()
        selected_keys.add((path, name))
        if len(selected) == 1 and indexed_neighbors and not hit["context_truncated"]:
            # Recheck call direction in committed ASTs after ordinary source
            # admission. Annotation edges are useful for discovery only.
            eligible_neighbors = {
                key: candidates[key][1]
                for key in (indexed_neighbors & candidates.keys()) - selected_keys
                if any(
                    facts & candidates[key][3]
                    and (ops & candidates[key][4] or facts & title_name_features(key[1])[0])
                    for ops, facts, _ in discovery_clauses[1:]
                )
            }
            following_neighbors = set(eligible_neighbors)
            previous_operations = set()
            if not clauses and len(discovery_clauses) == 2:
                first_ops, first_subject, first_names = discovery_clauses[0]
                _, second_subject, second_names = discovery_clauses[1]
                anchor_leaf = title_name_features(name.rsplit(".", 1)[-1])[0]
                if (first_ops and first_subject and not (first_names or second_names)
                        and (second_subject - first_subject) & anchor_leaf):
                    previous_operations = {
                        key for key, (_, _, _, terms, supported) in ranked
                        if key in indexed_neighbors and key not in selected_keys
                        and first_ops <= supported and first_subject & terms
                    }
                    eligible_neighbors.update({key: candidates[key][1] for key in previous_operations})
            if eligible_neighbors:
                directions = context_call_direction((path, name), src, eligible_neighbors)
                for key, direction in sorted(directions.items()):
                    if key in constructed_context:
                        if (direction == "calls_anchor" and key[0] == path
                                and key[1].rpartition(".")[0] == name.rpartition(".")[0]
                                and node.name in constructed_context[key]
                                and request_clauses[0][0] & observed_ops):
                            linked_context[key] = direction
                            remaining_candidates.append((key, candidates[key]))
                        continue
                    if key in previous_operations and key not in following_neighbors:
                        if direction == "called_by_anchor":
                            linked_context[key] = direction
                        continue
                    if direction == "called_by_anchor" or any(
                        ops - observed_ops and ops <= candidates[key][4] and facts & candidates[key][3]
                        for ops, facts, _ in discovery_clauses[1:]
                    ):
                        linked_context[key] = direction
        if (contributes_link and linked_context[path, name] == "called_by_anchor"
                and len(discovery_clauses) == 2 and not clauses):
            followup_ops, followup_terms, _ = discovery_clauses[1]
            linked_followup |= bool(
                followup_ops and followup_ops <= operation_words(node.name)
                and discovery_clauses[0][1] & title_name_features(selected[0])[0]
                and followup_terms & set(words(executable_text(src, node, include_nested=False)))
            )
        covered_subjects.update(subject)
        covered_ops.update(observed_ops & operations)
        covered_identifiers.update(
            identifier
            for identifier in known_identifiers
            if name == identifier or name.endswith("." + identifier)
        )
        covered_roles.add(role)
        remaining_clauses -= new_clauses
    if remaining_clauses:
        fallback = fit_required_clauses()
        if fallback is not None:
            return fallback
        q.excerpts.clear()
        return q.finish("budget_exceeded", "Required operation context exceeded the response limits.", **fields)
    missing_roles = required_roles - covered_roles
    if missing_roles:
        q.excerpts.clear()
        return q.finish(
            "budget_exceeded" if missing_roles <= over_budget_roles else "insufficient_evidence",
            "Both implementation and test source are required.",
            **fields,
        )
    missing = required_symbols - covered_identifiers
    if missing:
        q.excerpts.clear()
        return q.finish(
            "budget_exceeded" if missing <= over_budget_symbols else "insufficient_evidence",
            "Required evidence did not fit the budget."
            if missing <= over_budget_symbols
            else "No eligible evidence for every requested definition.",
            **fields,
        )
    if linked_context_over_budget:
        return finish_source()
    if search_intent == "source" and not clauses and not excluded and not requires_mechanism and q.excerpts:
        first = q.excerpts[0]
        root_name = first["symbol"]
        matcher = helper_matcher(positive_question, root_name, identifiers, topics)
        if candidate := candidates.get((first["path"], root_name)):
            _, source, root, _, _ = candidate
            if isinstance(root, (ast.FunctionDef, ast.AsyncFunctionDef)):
                group = local_helper_group(source, root, root_name, matcher) if matcher else []
                if not group and precondition:
                    group = rejection_guard_context(q, precondition["effect"], source, root, root_name)
                if not group and delegated_owner:
                    group = factory_delegate(q, source, root)
                if group:
                    q.excerpts.clear()
                    return finish_bound_source(q, group, fields)
    if search_intent == "source":
        add_owner_context(
            q, ((name, candidates[path, name][1], candidates[path, name][2]) for path, name in selected_keys),
            finish_source,
        )
    return finish_source()
