"""General local source retrieval: lexical discovery, AST context, operation filtering.

This is a source search result, never a behavioral or test proof. No repository
paths, question templates, payload keys or application-specific state layouts
participate in selection. Evidence always comes from policy-eligible Git blobs.
"""

import ast
import json
from collections import Counter
import os
import re

from .evidence import result_size
from .prepared_source import PreparedQuery as Query
from .pairing import dotted, local_nodes
from .retrieval import MEMBERS, SCOPE, find_symbol, ranked_candidates, revision_snapshot
from .receivers import replaced_method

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
}
ALIASES = {word: operation for operation, words in OPERATIONS.items() for word in words}
STOP = set(
    "a an the and or of to in on at by for from with without as is are was were be been being do does did how what where which why when if then than rather instead it its this that these those me you your our their can could would should will into through during before after code codebase repository repo function functions method methods class classes defined definition definitions located find show tell explain describe work works happens get gets set sets used uses use using requested required".split()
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
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return [
        w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w
        for w in re.findall(r"[A-Za-z0-9]+", text.lower())
    ]


def operation_words(text):
    # Include unstemmed tokens to keep plurals and grammatical variants explicit.
    raw = re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower())
    return {ALIASES[w] for w in raw if w in ALIASES}


def request(question):
    positive, *negative = re.split(
        r"\b(?:rather than|instead of|but not|not)\b", question, flags=re.I, maxsplit=1
    )
    operations = operation_words(positive)
    excluded = operation_words(negative[0]) if negative else set()
    topics = set(words(positive)) - STOP - DESCRIPTORS - set(ALIASES) - set(OPERATIONS)
    # Canonicalize operation inflections after tokenization as well.
    topics = {w for w in topics if not operation_words(w)}
    identifiers = re.findall(
        r"\b[A-Za-z_]\w*(?:\.\w+)+\b|\b[A-Za-z]+_\w+\b|\b[A-Z][a-z]+[A-Z]\w*\b",
        positive,
    )
    return operations - excluded, excluded, topics, identifiers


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


def code_text(src, node):
    # Docstrings/comments must not manufacture an executable operation match.
    names = []
    for item in local_nodes(node):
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


def source_search(revision, question, scope, max_bytes, *, semantic=None):
    operations, excluded, topics, identifiers = request(question)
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
        "server_version": "0.5.0",
        "retrieval_route": "source_search_v2_hybrid"
        if semantic is not None
        else "source_search_v2_structural",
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
    if definition_question and identifiers:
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
    match = " OR ".join('"' + term + '"' for term in sorted(expanded))
    with revision_snapshot(revision, scope, 1) as (db, params, _):
        # A bounded lexical pool is independent of assertion/test routing.
        # Normalize symbol metadata before opening source files. FTS tokenization
        # does not split CamelCase; title discovery must still find class methods.
        names = sorted(topics | set(identifiers))
        predicates = " OR ".join("s.name LIKE ?" for _ in names)
        title_rows = db.execute(
            f"SELECT v.path,v.oid,s.kind,s.name,s.start,s.end,s.body FROM variants v {MEMBERS} JOIN spans s ON s.key=v.key WHERE {SCOPE} AND s.kind='definition' AND ({predicates})",
            (*params, *("%" + name + "%" for name in names)),
        ).fetchall()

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

        rows = sorted(title_rows, key=lambda row: (-title_score(row), row[0], row[4]))[
            :64
        ]
        rows += ranked_candidates(db, params, match, 48)
        unknown = []
        for term in sorted(topics):
            exists = db.execute(
                "SELECT 1 FROM ranked WHERE ranked MATCH ? LIMIT 1", ('"' + term + '"',)
            ).fetchone()
            if exists is None:
                unknown.append(term)
    if len(unknown) >= 2:
        return q.finish(
            "insufficient_evidence",
            "Multiple requested subject terms are absent from the source index: "
            + ", ".join(unknown),
            **fields,
        )
    known_identifiers = []
    for identifier in identifiers:
        exact = find_symbol(
            revision.config,
            revision.repo,
            revision.sha,
            identifier,
            scope=scope,
            limit=20,
        )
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
    semantic_scores = {}
    if semantic is not None:
        additions, semantic_scores = semantic(revision, question, scope)
        rows = rows[:64] + additions + rows[64:]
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
            and "/tests/" not in "/" + os.fsdecode(row[0])
            and not os.fsdecode(row[0]).rsplit("/", 1)[-1].startswith("test_")
        ]
    )
    for row in expanded_rows:
        path = os.fsdecode(row[0])
        name = row[3]
        if (
            not name
            or not path.endswith(".py")
            or "/tests/" in "/" + path
            or path.rsplit("/", 1)[-1].startswith("test_")
        ):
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
        if node is None or not isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            continue
        owner_name = name.split(".")[0] if "." in name else None
        owner = defs.get(owner_name) if owner_name else None
        if isinstance(owner, ast.ClassDef) and any(
            replaced_method(src.tree, m.name, float("inf"), owner.name)
            for m in owner.body
            if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
        ):
            continue
        executable = code_text(src, node)
        declared_ops = (
            operation_words(words(node.name)[0]) if words(node.name) else set()
        )
        observed_ops = declared_ops | operation_words(executable)
        if any(
            isinstance(n, ast.If)
            and any(isinstance(child, ast.Raise) for child in ast.walk(n))
            for n in ast.walk(node)
        ):
            observed_ops.add("validate")
        # A function whose declared purpose is the opposite requested operation
        # cannot be admitted on incidental loads/saves in its body.
        if operations and not (operations & observed_ops):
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
        body_terms = set(words(ast.unparse(node)))
        subject = topics & (symbol_terms | path_terms | body_terms)
        if not subject:
            continue
        if known_identifiers and not any(
            set(words(identifier)) <= symbol_terms for identifier in known_identifiers
        ):
            continue
        if (
            identifiers
            and not known_identifiers
            and not all(
                set(words(identifier)) <= body_terms for identifier in identifiers
            )
        ):
            continue
        if not (topics & (symbol_terms | path_terms)) and len(subject) < 2:
            continue
        score = (
            6 * len(topics & symbol_terms)
            + 2 * len(topics & path_terms)
            + len(subject)
            + 5 * len(operations & declared_ops)
            + 2 * len(operations & observed_ops)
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
        if semantic is not None:
            score += 6.0 * max(0.0, semantic_scores.get((path, name), 0.0))
        candidates[key] = (score, src, node, subject, observed_ops)
    # One bounded source-context hop: a method writes a field which another
    # method of the same class reads while performing the requested operation.
    # This is a navigation hint, not proof of dispatch, call order or behavior.
    relationships = {}
    roots = sorted(candidates.items(), key=lambda item: (-item[1][0], item[0]))[:4]
    for (path, name), (score, src, node, subject, observed_ops) in roots:
        defs = definitions(src.tree)
        prefix = name.rpartition(".")[0]
        owner = defs.get(prefix)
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

    counts = Counter()
    selected = []
    for (path, name), (score, src, node, subject, observed_ops) in ranked:
        if len(selected) == 4:
            break
        if score < ranked[0][1][0] * 0.55 or counts[path] >= 2:
            continue
        # Allocate against already retained passages rather than expanding every
        # function independently and then discarding all lower-ranked context.
        remaining = max_bytes - result_size(q.excerpts)
        lo, hi = window(src, node, topics, operations, remaining)
        q.add(src, lo, "implementation", hi)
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
    return finish_source()
