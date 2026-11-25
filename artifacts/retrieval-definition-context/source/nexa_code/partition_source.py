"""Static navigation for complementary literal slices."""

import ast
from dataclasses import dataclass
import os
import re

from .extract import words
from .index import STRUCTURE_FACTS_TABLE, STRUCTURE_INVENTORY_TABLE
from .structural_features import returned_partition
from .pairing import bindings, dotted
from .retrieval import MEMBERS, SCOPE, python_source_predicate, revision_snapshot
from .test_source_scenarios import SMALL_COUNTS

_SPLIT = re.compile(
    r"\s*(?:(?:show|find|locate|where\s+is)\s+(?:the\s+|a\s+)?"
    r"(?:(?P<qualifier>[a-zA-Z_]\w*)\s+)?(?:helper|method|routine|function|code)\s+that\s+)?"
    r"(?:splits?|partitions?)\s+(?:a\s+|an\s+|the\s+)?"
    r"`?(?P<operand>[a-zA-Z_]\w*)`?\s+(?:into|at)\s+"
    r"(?:a\s+|an\s+|the\s+)?(?P<count>[1-9]\d{0,3}|" + "|".join(SMALL_COUNTS)
    + r")[- ](?P<unit>characters?|bytes?|items?|elements?)"
    r"(?:\s+(?P<prefix>shard\s+directory|directory|folder|prefix|header|part))?"
    r"\s+and\s+(?:the\s+)?(?:remaining|remainder|suffix|rest|tail)"
    r"(?:\s+(?P<suffix>file\s+name|filename|directory|folder|bytes|characters|items|elements|part|payload))?"
    r"\s*[.?!]?\s*",
    re.I,
)
_PATH_ROLES = {"shard directory", "directory", "folder", "file name", "filename"}
_UNIT_TYPES = {"character": {"str"}, "byte": {"bytes", "bytearray"},
               "item": {"list", "tuple"}, "element": {"list", "tuple"}}


@dataclass(frozen=True)
class PartitionRequest:
    operand: frozenset[str]
    count: int
    unit: str
    path_required: bool
    qualifier: frozenset[str]


def partition_request(question):
    match = _SPLIT.fullmatch(question)
    if not match:
        return None
    count = match["count"].lower()
    roles = {" ".join((match[name] or "").lower().split()) for name in ("prefix", "suffix")}
    unit = match["unit"].lower().removesuffix("s")
    suffix_unit = (match["suffix"] or "").lower().removesuffix("s")
    path_required = bool(_PATH_ROLES & roles)
    if (suffix_unit in _UNIT_TYPES and suffix_unit != unit
            or path_required and unit != "character"):
        return None
    return PartitionRequest(
        operand=frozenset(words(match["operand"])),
        count=SMALL_COUNTS.get(count) or int(count),
        unit=unit,
        path_required=path_required,
        qualifier=frozenset(words(match["qualifier"] or "")),
    )


def matches_partition(source, node, name, request):
    evidence = returned_partition(node)
    if (not evidence or evidence[1] != request.count
            or not request.operand <= set(words(evidence[0]))
            or (request.path_required and evidence[2] != "path")):
        return False
    arguments = (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
    argument = next(arg for arg in arguments if arg.arg == evidence[0])
    annotation = argument.annotation
    if isinstance(annotation, ast.Subscript) and request.unit in {"item", "element"}:
        annotation = annotation.value
    imports, _, bound = bindings(source.tree, source.path)
    if (not isinstance(annotation, ast.Name) or annotation.id not in _UNIT_TYPES[request.unit]
            or {annotation.id, "*"} & bound):
        return False
    if request.qualifier:
        context = words(" ".join((str(source.path), name,
                                  ast.get_docstring(source.tree) or "",
                                  ast.get_docstring(node) or "")))
        if not request.qualifier <= set(context):
            return False
    if request.path_required:
        annotation = dotted(node.returns)
        head, *tail = annotation.split(".")
        resolved = ".".join((imports.get(head, ""), *tail))
        return resolved in {"pathlib.Path", "pathlib.PurePath", "pathlib.PosixPath",
                            "pathlib.PurePosixPath", "pathlib.WindowsPath", "pathlib.PureWindowsPath"}
    return True


def partition_group(query, scope, request, definitions):
    with revision_snapshot(query.rev, scope, 1, include_failures=False) as (db, params, _):
        tables, = db.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN (?,?)",
            (STRUCTURE_FACTS_TABLE, STRUCTURE_INVENTORY_TABLE),
        ).fetchone()
        if tables != 2:
            return None
        eligible, role_params = python_source_predicate(db, "implementation")
        incomplete = db.execute(
            f"""SELECT 1 FROM variants v {MEMBERS}
                WHERE {SCOPE} AND {eligible} AND NOT EXISTS
                    (SELECT 1 FROM {STRUCTURE_INVENTORY_TABLE} i WHERE i.key=v.key)
                LIMIT 1""",
            (*params, *role_params),
        ).fetchone()
        if incomplete:
            return None
        rows = db.execute(
            f"""SELECT DISTINCT v.path,v.oid,f.name,f.operand
                FROM {STRUCTURE_FACTS_TABLE} f JOIN variants v ON v.key=f.key
                {MEMBERS} WHERE {SCOPE} AND {eligible}
                AND f.kind='partition' AND f.offset=? AND (NOT ? OR f.shape='path') LIMIT 129""",
            (*params, *role_params, request.count, request.path_required),
        ).fetchall()
    if len(rows) > 128:
        return []
    rows = [(os.fsdecode(path), oid, name) for path, oid, name, label in rows
            if request.operand <= set(words(label))]
    query.prepare(path for path, _, _ in rows)
    matches = []
    for path, oid, name in rows:
        source = query.load(path)
        if not source or not source.tree or source.entry.oid != oid:
            return None
        node = definitions(source.tree).get(name)
        if matches_partition(source, node, name, request):
            matches.append((name, source, node))
    return matches if len(matches) == 1 else []
