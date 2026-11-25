"""Compute ordinary source rank from definition facts that can be built at indexing time."""
from dataclasses import dataclass
import ast
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

from . import source_search as search
from .extract import direct_definitions
from .receivers import replaced_methods


@dataclass(frozen=True)
class DefinitionFacts:
    name: str
    executable: frozenset[str]
    syntax: frozenset[str]
    nested_in_function: bool
    executable_ops: frozenset[str]
    structural_ops: frozenset[str]
    guarded_raise: bool


_STRUCTURAL_OPERATIONS = frozenset({"compute", "load"})


def extract_definition_facts(tree, definitions, *, requested=None, nodes=None):
    if nodes is None:
        nodes = direct_definitions(tree)
    # The inventory covers all operations. Rechecking a committed source
    # candidate needs only the operations that participated in its rank.
    wanted = _STRUCTURAL_OPERATIONS if requested is None else requested & _STRUCTURAL_OPERATIONS
    check_guards = requested is None or "validate" in requested
    owners = {}
    by_name = {}
    by_line = {}
    for name in definitions:
        node = nodes.get(name)
        if node is None or not isinstance(node, search.FUNCTION):
            continue
        root_name = name.split(".", 1)[0] if "." in name else ""
        owner = nodes.get(root_name)
        if isinstance(owner, ast.ClassDef):
            if root_name not in owners:
                methods = {member.name for member in owner.body if isinstance(member, search.FUNCTION)}
                owners[root_name] = not methods.isdisjoint(replaced_methods(tree, float("inf"), root_name))
            if owners[root_name]:
                continue
        body = search.code_text(None, node, import_tree=tree)
        executable = frozenset(search.words(body))
        syntax = frozenset(search.words(ast.unparse(node))) | executable
        nested = any(isinstance(parent, search.FUNCTION) and parent is not node
                     and parent.lineno < node.lineno <= parent.end_lineno for parent in nodes.values())
        structural = (
            search.structural_operations(node, search.local_nodes, search.dotted, wanted)
            if wanted else ()
        )
        fact = DefinitionFacts(name, executable, syntax, nested,
                               frozenset(search.operation_words(body)), frozenset(structural),
                               check_guards and search.contains_guarded_raise(node))
        by_name[name] = fact
        by_line.setdefault(node.lineno, fact)
    return by_name, by_line


def ordinary_score(fact, raw_path, topics, hints, grounded, title_matches, requested):
    leaf = search.words(fact.name.rsplit(".", 1)[-1])
    declared = search.operation_words(leaf[0]) if leaf else set()
    observed = declared | fact.executable_ops | (fact.structural_ops & requested)
    observed.discard("mutate")
    if "validate" in requested and fact.guarded_raise:
        observed.add("validate")
    if requested and not requested & observed:
        return None
    if any(chosen in requested and opposing not in requested
           and opposing in declared and chosen not in declared
           for chosen, opposing in (("load", "save"), ("save", "load"))):
        return None
    symbol = search.title_name_features(fact.name)[0]
    path, secondary = search.title_path_features(raw_path)
    origin = symbol | path
    if grounded and len(grounded & (symbol | fact.syntax)) < 2:
        return None
    covered = topics & (origin | fact.syntax)
    if not covered or (len(covered) < 2 and not topics & origin and not hints & origin):
        return None
    score = (
        6 * title_matches(symbol) + 2 * len(topics & path) + len(covered)
        + 2 * len(topics & fact.executable) + 6 * len(hints & symbol)
        + 2 * len(hints & path) + len(hints & fact.syntax)
        + 5 * len(requested & declared) + 2 * len(requested & observed)
        - 5 * secondary - 4 * fact.nested_in_function
    )
    return score, sorted(covered), observed



def encode_fact(fact):
    return [sorted(fact.executable), sorted(fact.syntax), fact.nested_in_function,
            sorted(fact.executable_ops), sorted(fact.structural_ops), fact.guarded_raise]


def decode_fact(name, payload, requested):
    data = json.loads(payload)
    if not isinstance(data, list):
        return None
    if len(data) == 3 and not requested:
        data = [*data, [], [], False]
    if len(data) != 6:
        return None
    executable, syntax, nested, lexical_ops, structural_ops, guarded = data
    if type(nested) is not bool or type(guarded) is not bool:
        return None
    lists = executable, syntax, lexical_ops, structural_ops
    if not all(isinstance(items, list) and all(isinstance(item, str) for item in items)
               for items in lists):
        return None
    return DefinitionFacts(name, frozenset(executable), frozenset(syntax), nested,
                           frozenset(lexical_ops), frozenset(structural_ops), guarded)


class PreparedRankMismatch(Exception):
    """Metadata cannot reproduce ranking from the committed definition."""


def prepared_candidates(query, rows, topics, hints, grounded, title_matches, requested):
    database = os.environ.get("NEXA_CODE_PREPARED_RANK_DB")
    paths = {os.fsdecode(row[0]) for row in rows}
    if not database or len(paths) < 8:
        return {}, {}
    keys = [(i, os.fsdecode(row[0]),row[1],row[3],row[4]) for i,row in enumerate(rows)]
    placeholders = ",".join("(?,?,?,?,?)" for _ in keys)
    sql = f"""WITH wanted(i,path,oid,name,line) AS (VALUES {placeholders}),
        requested_modules AS (SELECT DISTINCT path,oid FROM wanted),
        checked_modules AS MATERIALIZED (
            SELECT m.path,m.oid FROM requested_modules r
            JOIN modules m ON (m.path,m.oid)=(r.path,r.oid)
            WHERE m.definition_count=(
                SELECT count(*) FROM definitions d WHERE (d.path,d.oid)=(m.path,m.oid)
            ) AND m.fact_count=(
                SELECT count(*) FROM facts f WHERE (f.path,f.oid)=(m.path,m.oid)
            )
        )
        SELECT w.i,m.oid,f.name,f.payload FROM wanted w
        LEFT JOIN checked_modules m ON (m.path,m.oid)=(w.path,w.oid)
        LEFT JOIN definitions d ON (d.path,d.oid,d.name)=(w.path,w.oid,w.name)
        LEFT JOIN facts f ON (f.path,f.oid,f.name)=(w.path,w.oid,
            coalesce(d.name,
                (SELECT other.name FROM definitions other
                 WHERE (other.path,other.oid,other.line)=(w.path,w.oid,w.line)
                 ORDER BY other.ordinal LIMIT 1)))
        ORDER BY w.i"""
    pending = {}
    needs_verification = {}
    try:
        uri = Path(database).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            values = db.execute(sql, tuple(value for key in keys for value in key)).fetchall()
        if len(values) != len(keys) or any(oid is None for _,oid,_,_ in values):
            return {}, {}
        query.locate(*sorted(paths))
        for (i, oid, name, payload), (_, path, expected, _, _) in zip(values, keys, strict=True):
            entry = query.entries.get(path)
            if entry is None or entry.oid != expected or oid != expected:
                return {}, {}
            if payload is None:
                continue
            fact = decode_fact(name, payload, requested)
            if fact is None:
                return {}, {}
            if result := ordinary_score(fact, rows[i][0], topics, hints, grounded, title_matches, requested):
                score, subject, observed = result
                key = path, name
                pending.setdefault(key, (score, None, None, set(subject), observed))
                needs_verification.setdefault(key, oid)
    except (sqlite3.Error, OSError, TypeError, ValueError):
        return {}, {}
    return pending, needs_verification


def hydrate_candidate(query, key, candidate, expected, topics, hints, grounded, title_matches, requested):
    path, name = key
    score, _, _, subject, operations = candidate
    source = query.load(path)
    if not source or source.entry.oid != expected or source.tree is None:
        raise PreparedRankMismatch(key)
    nodes = search.definitions(source.tree)
    facts, _ = extract_definition_facts(source.tree, (name,), requested=requested, nodes=nodes)
    fact = facts.get(name)
    actual = ordinary_score(fact, os.fsencode(path), topics, hints, grounded, title_matches, requested) if fact else None
    if actual is None or actual[:2] != (score, sorted(subject)) or (requested and actual[2] != operations):
        raise PreparedRankMismatch(key)
    return score, source, nodes[name], subject, operations
