"""General local source retrieval: lexical discovery, AST context, operation filtering.

This is a source search result, never a behavioral or test proof. No repository
paths, question templates, payload keys or application-specific state layouts
participate in selection. Evidence always comes from policy-eligible Git blobs.
"""

import ast
import copy
import json
from collections import Counter
from itertools import zip_longest
import os
from pathlib import PurePosixPath
import re

from .evidence import result_size
from .extract import module_name
from .prepared_source import PreparedQuery as Query
from .pairing import bindings, dotted, local_nodes
from .retrieval import MEMBERS, SCOPE, find_symbol, ranked_candidates, revision_snapshot
from .receivers import replaced_method
from .navigation import imported, Stop
from .query_intent import (
    identifiers as query_identifiers,
    operation_prose,
    strong_identifier,
    intent,
    structural_operations,
    referenced_imports,
    symbol_clause,
)

# General programming operations. Synonyms guide discovery; they do not imply
# equivalent runtime semantics. The returned code retains its original names.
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
STOP = set(
    "alongside together source including locate test tests assertion assertions both a an the and or of to in on at by for from with without as is are was were be been being do does did how what where which why when if then than rather instead it its this that these those me you your our their can could would should will into through during before after code codebase repository repo function functions routine routines operation operations method methods class classes defined definition definitions located find show tell explain describe work works happens get gets set sets used uses use using requested required only".split()
)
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


def words(text):
    text = re.sub(r"(?<=\w)'s\b", "", text)
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    tokens = [
        w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w
        for w in re.findall(r"[A-Za-z0-9]+", text.lower())
    ]
    variants = []
    for token in tokens:
        variants.append(token)
        if len(token) >= 8 and token.endswith("ing"):
            stem = token[:-3]
            variants.append(stem)
            if len(stem) > 2 and stem[-1] == stem[-2]:
                variants.append(stem[:-1])
        if len(token) >= 8 and token.endswith("ness"):
            variants.append(token[:-4])
    return list(dict.fromkeys(variants))


# Apply the same morphology to query grammar and query text. Otherwise a
# discarded word such as 'including' leaves its generated 'includ' variant as
# a nonexistent mandatory subject in small repositories.
STOP = {token for word in STOP for token in words(word)}
DESCRIPTORS = {token for word in DESCRIPTORS for token in words(word)}


def operation_words(text):
    # Include unstemmed tokens to keep plurals and grammatical variants explicit.
    raw = re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower())
    return {ALIASES[w] for w in raw if w in ALIASES}


def request(question):
    positive, *negative = re.split(
        r"\b(?:rather than|instead of|but not|not|without)\b",
        question,
        flags=re.I,
        maxsplit=1,
    )
    operations = operation_words(operation_prose(positive))
    excluded = operation_words(operation_prose(negative[0])) if negative else set()
    topics = set(words(positive)) - STOP - DESCRIPTORS - set(ALIASES) - set(OPERATIONS)
    # Canonicalize operation inflections after tokenization as well.
    topics = {w for w in topics if not operation_words(w)}
    identifiers = query_identifiers(positive)
    return operations - excluded, excluded, topics, identifiers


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
        if not ids or not operation_words(operation_prose(clause)):
            continue
        facets.append(ids)
    return facets if len(facets) >= 2 else []


def definitions(tree):
    cached = getattr(tree, "_source_definitions", None)
    if cached is not None:
        return cached
    result = {}

    def visit(nodes, prefix=""):
        for node in nodes:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + node.name
                result[name] = node
                visit(node.body, name + ".")

    visit(tree.body)
    tree._source_definitions = result
    return result


def referenced_identifiers(src, node, resolved):
    """Known declarations reached by statically bound direct calls in this body.

    This is a source-reference identity check, not proof of runtime dispatch.
    Assignment targets, comments, docstrings and shadowed call names cannot
    manufacture a reference to a known definition.
    """
    if any(isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef))
           and parent is not node and parent.lineno < node.lineno <= parent.end_lineno
           for parent in definitions(src.tree).values()):
        return set()  # Enclosing closure bindings are not resolved here.
    targets = set()
    call_lines = {}
    for item in local_nodes(node):
        if isinstance(item, ast.Call) and (name := dotted(item.func)):
            call_lines.setdefault(name, []).append(item.lineno)
    for name, lines in call_lines.items():
        receiver, dot, member = name.rpartition(".")
        if dot and any(replaced_method(frame, member, float("inf"), receiver)
                       for frame in (node, src.tree)):
            continue
        try:
            target, statement = imported(src, node, name)
        except Stop:
            continue
        if statement in node.body and not any(statement.end_lineno < line for line in lines):
            continue
        if target is None:
            if not any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                       and n.name == name for n in src.tree.body):
                continue
            target = module_name(str(src.path)) + "." + name
        targets.add(target)
    return {identifier for identifier, result in resolved.items()
            if any(hit["qualified_name"] in targets for hit in result["matches"])}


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


def merge_discovery(*pools, limit=80):
    """Reserve candidate capacity for every discovery channel, by symbol."""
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
            if len(result) == limit:
                return result
    return result


def code_text(src, node, *, include_nested=False):
    # Docstrings/comments must not manufacture an executable operation match.
    names = []
    for item in ast.walk(node) if include_nested else local_nodes(node):
        if isinstance(item, ast.Call):
            names.append(dotted(item.func))
        elif isinstance(item, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            names.extend(
                dotted(target)
                for target in (
                    item.targets if isinstance(item, ast.Assign) else [item.target]
                )
            )
    return " ".join(names)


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


def window(src, node, topics, operations, max_bytes):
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

    statements = [
        stmt
        for stmt in node.body
        if not (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, str)
        )
    ]
    scores = []
    for stmt in statements:
        # Count executable calls individually: a restoration sequence should
        # outrank a lone early read. Never split a controlling block or literal.
        calls = [
            n
            for n in local_nodes(ast.Module(body=[stmt], type_ignores=[]))
            if isinstance(n, ast.Call)
        ]
        score = sum(
            4 * len(operation_words(dotted(call.func)) & operations) for call in calls
        )
        score += 2 * len(set(words(ast.unparse(stmt))) & topics)
        scores.append(score)
    best = None
    for start, first in enumerate(statements):
        score = 0
        for end in range(start, len(statements)):
            last = statements[end]
            # Include the declaration when the selected run starts at the first
            # statement, keeping multiline signatures intact as well.
            lo = node.lineno if start == 0 else first.lineno
            hi = last.end_lineno
            if size(lo, hi) > allowance:
                break
            score += scores[end]
            key = (score, -(hi - lo), -lo)
            if score and (best is None or key > best[0]):
                best = (key, lo, hi)
    if best is None:
        return node.lineno, node.end_lineno
    return best[1], best[2]


def source_search(revision, question, scope, max_bytes):
    operations, excluded, topics, identifiers = request(question)
    facets = identifier_facets(question)
    positive_question = re.split(
        r"\b(?:rather than|instead of|but not|not|without)\b",
        question,
        flags=re.I,
        maxsplit=1,
    )[0]
    declaration_request = bool(
        re.search(
            r"\b(?:fields?|types?|schemas?|enums?|strings?|names|values|record)\b",
            positive_question,
            re.I,
        )
    )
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
    search_intent = intent(question)
    test_search = search_intent in ("test_source", "source_and_tests")
    only_tests = search_intent == "test_source"
    q = Query(
        revision.config,
        revision.repo,
        revision.sha,
        scope,
        max_bytes,
        revision=revision,
    )
    fields = {
        "link": None,
        "server_version": "0.5.5.dev6",
        "retrieval_route": "source_search_v3",
        "search_intent": search_intent,
        "source_mode": "committed_snapshot",
        "runtime_verified": False,
        "test_relationship_verified": False,
        "coverage_complete": False,
    }
    if not topics and not identifiers:
        return q.finish(
            "insufficient_evidence", "No searchable subject was specified.", **fields
        )
    # Exact definition lookup is generic across functions and classes.
    definition_question = bool(
        re.search(r"\b(?:defined|definition|located)\b", question, re.I)
    )
    if definition_question and len(identifiers) == 1:
        exact = find_symbol(
            revision.config,
            revision.repo,
            revision.sha,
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
    if re.search(r"\bfields?\b", positive_question, re.I) and not operations:
        # A qualified field is an owner/member conjunction, not a text phrase.
        # A string in a different class must not manufacture that binding.
        for identifier in tuple(identifiers):
            owner, dot, field = identifier.rpartition(".")
            if not dot:
                continue
            exact = find_symbol(
                revision.config,
                revision.repo,
                revision.sha,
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
            found = find_symbol(
                revision.config,
                revision.repo,
                revision.sha,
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
    expanded = set(topics)
    for operation in operations:
        expanded.update(OPERATIONS[operation])
    expanded.update(identifiers)
    ordered = [w for w in words(question) if w in topics]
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
    resolved = {
        identifier: find_symbol(
            revision.config,
            revision.repo,
            revision.sha,
            identifier,
            scope=scope,
            limit=20,
        )
        for identifier in identifiers
    }
    resolved_names = {
        h["qualified_name"].removeprefix(module_name(h["path"]) + ".")
        for result in resolved.values()
        for h in result["matches"]
    }
    match = " OR ".join('"' + term + '"' for term in sorted(expanded))
    with revision_snapshot(revision, scope, 1) as (db, params, _):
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
        names = sorted((topics - weak_discovery_terms) | set(identifiers))
        if resolved_names and not test_search:
            names = sorted(resolved_names)
            predicates = " OR ".join("(s.name=? OR s.name LIKE ?)" for _ in names)
            name_params = tuple(
                value for name in names for value in (name, name + ".%")
            )
        else:
            predicates = " OR ".join("s.name LIKE ?" for _ in names)
            name_params = tuple("%" + name + "%" for name in names)
        title_rows = db.execute(
            f"SELECT v.path,v.oid,s.kind,s.name,s.start,s.end,s.body FROM variants v {MEMBERS} JOIN spans s ON s.key=v.key WHERE {SCOPE} AND s.kind='definition' AND ({predicates})",
            (*params, *name_params),
        ).fetchall()

        if only_tests:
            title_rows = [
                row
                for row in title_rows
                if (
                    "/tests/" in "/" + os.fsdecode(row[0])
                    or os.fsdecode(row[0]).rsplit("/", 1)[-1].startswith("test_")
                )
                and row[3].rsplit(".", 1)[-1].startswith("test_")
            ]

        def title_score(row):
            title = set(words(row[3]))
            path = set(words(os.fsdecode(row[0])))
            declared = operation_words(row[3].split(".")[-1])
            score = (
                6 * len(title & topics)
                + 2 * len(path & topics)
                + 5 * len(declared & operations)
            )
            if set(os.fsdecode(row[0]).split("/")) & {
                "scripts",
                "projects",
                "examples",
                "benchmarks",
            }:
                score -= 5
            return score

        title_rows = sorted(
            title_rows, key=lambda row: (-title_score(row), row[0], row[4])
        )[:64]
        lexical_pools = []
        if not resolved_names or test_search or not definition_question:
            roles = (
                ("test",)
                if only_tests
                else ("implementation", "test")
                if test_search
                else ("implementation",)
            )
            for role in roles:
                lexical_pools.append(
                    ranked_candidates(
                        db, params, match, 48, role=role, unique_symbols=True
                    )
                )
        rows = merge_discovery(title_rows, *lexical_pools)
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
    unknown_roots = {
        term
        for term in unknown_roots
        if not any(
            term != original and term in words(original) for original in unknown_roots
        )
    }
    if len(unknown_roots) >= 2:
        return q.finish(
            "insufficient_evidence",
            "Multiple requested subject terms are absent from the source index: "
            + ", ".join(unknown),
            **fields,
        )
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
        with revision_snapshot(revision, scope, 1) as (db, params, _):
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
        with revision_snapshot(revision, scope, 1) as (db, params, _):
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
    candidates = {}
    expanded_rows = []
    for row in rows:
        if row[3] and (row[0], row[3]) not in {(r[0], r[3]) for r in expanded_rows}:
            expanded_rows.append(row)
    # Verification is bounded; metadata rank cannot force unbounded AST parsing.
    expanded_rows = expanded_rows[:80]
    q.prepare(
        [
            os.fsdecode(row[0])
            for row in expanded_rows
            if row[3]
            and os.fsdecode(row[0]).endswith(".py")
            and (
                test_search
                or (
                    "/tests/" not in "/" + os.fsdecode(row[0])
                    and not os.fsdecode(row[0]).rsplit("/", 1)[-1].startswith("test_")
                )
            )
        ]
    )
    for row in expanded_rows:
        path = os.fsdecode(row[0])
        name = row[3]
        is_test = "/tests/" in "/" + path or path.rsplit("/", 1)[-1].startswith("test_")
        if (only_tests and not is_test) or (is_test and not test_search):
            continue
        if not name or not path.endswith(".py"):
            continue
        key = (path, name)
        if key in candidates:
            continue
        src = q.load(path)
        if not src or src.tree is None:
            continue
        defs = definitions(src.tree)
        node = defs.get(name) or next(
            (n for n in defs.values() if n.lineno == row[4]), None
        )
        if node is not None:
            name = next((local for local, n in defs.items() if n is node), name)
        if node is None:
            continue
        is_declaration = (
            isinstance(node, ast.ClassDef) and declaration_request and not test_search
        )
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
            if not members:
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
        if isinstance(owner, ast.ClassDef) and any(
            replaced_method(src.tree, m.name, float("inf"), owner.name)
            for m in owner.body
            if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
        ):
            continue
        if is_test and not node.name.startswith("test_"):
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
        executable = (
            code_text(src, node, include_nested=is_test)
            + " "
            + referenced_imports(src.tree, node, local_nodes)
        )
        declared_ops = (
            operation_words(words(node.name)[0]) if words(node.name) else set()
        )
        observed_ops = (
            declared_ops
            | operation_words(executable)
            | structural_operations(node, local_nodes, dotted)
        )
        mutation = any(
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
        if any(
            isinstance(n, ast.If)
            and any(isinstance(child, ast.Raise) for child in ast.walk(n))
            for n in ast.walk(node)
        ):
            observed_ops.add("validate")
        if is_test and (
            any(isinstance(n, ast.Assert) for n in ast.walk(node))
            or "raises" in executable
        ):
            observed_ops.add("validate")
        # A function whose declared purpose is the opposite requested operation
        # cannot be admitted on incidental loads/saves in its body.
        exact_subjects = [
            identifier
            for identifier in known_identifiers
            if name == identifier or name.endswith("." + identifier)
        ]
        local_operations = (
            set().union(
                *(
                    operation_words(
                        operation_prose(symbol_clause(question, identifier))
                    )
                    for identifier in exact_subjects
                )
            )
            if exact_subjects
            else operations
        )
        if is_declaration:
            local_operations = set()
        if local_operations and not (local_operations & observed_ops):
            continue
        if (
            "load" in operations
            and "save" in declared_ops
            and "load" not in declared_ops
        ):
            continue
        if (
            "save" in operations
            and "load" in declared_ops
            and "save" not in declared_ops
        ):
            continue
        if excluded & declared_ops and not (operations & declared_ops):
            continue
        symbol_terms = set(words(name))
        path_terms = set(words(path))
        body_terms = set(words(ast.unparse(node))) | set(words(executable))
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
        subject = topics & (symbol_terms | path_terms | body_terms)
        if not subject:
            continue
        identifier_terms = symbol_terms | (set(words(executable)) if is_test else set())
        if known_identifiers and not any(
            set(words(identifier)) <= identifier_terms for identifier in known_identifiers
        ):
            if is_test or not referenced_identifiers(src, node, resolved):
                continue
        if (
            identifiers
            and not known_identifiers
            and not any(
                all(set(words(identifier)) <= body_terms for identifier in group)
                for group in (
                    facets
                    or [
                        {
                            identifier
                            for identifier in identifiers
                            if strong_identifier(identifier, question)
                        }
                    ]
                )
            )
        ):
            continue
        if (
            not (topics & (symbol_terms | path_terms))
            and len(subject) < 2
            and not (
                is_test
                and known_identifiers
                and any(
                    set(words(identifier)) <= set(words(executable))
                    for identifier in known_identifiers
                )
            )
        ):
            continue
        score = (
            6 * len(topics & symbol_terms)
            + 2 * len(topics & path_terms)
            + len(subject)
            + 2 * len(topics & set(words(executable)))
            + 5 * len(operations & declared_ops)
            + 2 * len(operations & observed_ops)
        )
        if is_declaration:
            score += 12

        if is_test:
            assertion_terms = set()
            for item in ast.walk(node):
                if isinstance(item, ast.Assert):
                    assertion_terms.update(words(ast.unparse(item.test)))
                elif isinstance(item, ast.Call) and dotted(item.func).rsplit(".", 1)[
                    -1
                ].lstrip("_").startswith("assert"):
                    assertion_terms.update(words(ast.unparse(item)))
            score += 8 * len(topics & assertion_terms)
        score += 10 * sum(
            name == identifier or name.endswith("." + identifier)
            for identifier in known_identifiers
        )

        # Preserve distinctions within a synonym family in the ranking. Reading
        # bytes is related to restoration, but a restore/resume entrypoint is
        # the better context for a restoration request.
        def subtype(text):
            raw = words(text)
            return {
                "restore"
                if w.startswith(("restor", "resum", "recover"))
                else "save"
                if w.startswith(("sav", "persist", "serializ"))
                else w
                for w in raw
            }

        score += 8 * len(subtype(question) & subtype(node.name) & {"restore", "save"})
        if {"atomic", "atomically"} & set(words(question)) and any(
            dotted(n.func).endswith("replace")
            for n in ast.walk(node)
            if isinstance(n, ast.Call)
        ):
            score += 8
        if set(path.split("/")) & {"scripts", "projects", "examples", "benchmarks"}:
            score -= 5
        if any(
            isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef))
            and parent is not node
            and parent.lineno < node.lineno <= parent.end_lineno
            for parent in defs.values()
        ):
            score -= 4
        candidates[key] = (score, src, node, subject, observed_ops)
    # One bounded source-context hop: a method writes a field which another
    # method of the same class reads while performing the requested operation.
    # This is a navigation hint, not proof of dispatch, call order or behavior.
    relationships = {}
    property_parents = {}
    roots = sorted(candidates.items(), key=lambda item: (-item[1][0], item[0]))[:4]
    for (path, name), (score, src, node, subject, observed_ops) in roots:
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
    ranked = sorted(candidates.items(), key=lambda item: (-item[1][0], item[0]))
    if not ranked:
        return q.finish(
            "insufficient_evidence",
            "No eligible source function matches the requested subject and operation.",
            **fields,
        )

    def finish_source():
        return q.finish(
            "source_evidence",
            "Relevant source passages, not a complete behavioral answer or test proof. Multiple API variants may differ; inspect the cited conditions and callers.",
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
    counts = Counter()
    selected = []
    selected_keys = set()
    covered_subjects, covered_ops, covered_identifiers, covered_roles = (
        set(),
        set(),
        set(),
        set(),
    )
    remaining_candidates = list(ranked)
    while remaining_candidates and len(selected) < 4:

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
            return base + diversity

        item = max(remaining_candidates, key=utility)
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
        if score < reference_score * 0.55 or counts[path] >= 2:
            continue
        ids = {
            identifier
            for identifier in known_identifiers
            if name == identifier or name.endswith("." + identifier)
        }
        # Score alone cannot justify an extra passage. It must add a requested
        # subject, operation, explicit symbol, required source/test role, or a
        # modeled source-context relationship.
        contributes = (
            subject - covered_subjects
            or (observed_ops & operations) - covered_ops
            or ids - covered_identifiers
            or (search_intent == "source_and_tests" and role not in covered_roles)
            or (path, name) in relationships
            or (
                name in selected
                and subject >= covered_subjects
                and operations <= observed_ops
            )
        )
        if selected and not contributes:
            continue
        # Allocate against already retained passages rather than expanding every
        # function independently and then discarding all lower-ranked context.
        remaining = max_bytes - result_size(q.excerpts)
        lo, hi = window(src, node, topics, operations, remaining)
        if property_request:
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
            context_truncated=(lo != node.lineno or hi != node.end_lineno),
        )
        if (path, name) in relationships:
            hit["relationship_hint"] = relationships[(path, name)]
        if finish_source()["status"] == "budget_exceeded":
            if not selected:
                return finish_source()
            q.excerpts.pop()
            continue
        counts[path] += 1
        selected.append(name)
        selected_keys.add((path, name))
        covered_subjects.update(subject)
        covered_ops.update(observed_ops & operations)
        covered_identifiers.update(
            identifier
            for identifier in known_identifiers
            if name == identifier or name.endswith("." + identifier)
        )
        covered_roles.add(role)
    return finish_source()
