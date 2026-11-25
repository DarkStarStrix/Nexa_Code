"""Join Python declarations to committed annotation and branch uses."""

import ast
import os
import re

from .extract import direct_definitions, module_name, words
from .pairing import bindings, dotted, local_nodes
from .receivers import assigned_value, replaced_method, replaced_methods
from .reference_source import type_candidate_paths
from .retrieval import find_symbol_at, ranked_candidates, revision_snapshot
from .return_context import utc_value


_TYPE = r"`?(?P<name>[A-Z][A-Za-z0-9_]*(?:\.[A-Za-z_]\w*)*)`?"
_COMMAND = r"\s*(?i:show|find|locate|give)\s+(?:(?i:the)\s+)?"


def type_context_request(question):
    population = re.fullmatch(
        _COMMAND + _TYPE
        + r"\s+(?i:schema|declaration)\s+(?i:and (?:the code that )?populates?)\s+"
        r"(?P<fields>[\w` ,]+?)(?:\s+(?i:during)\s+(?P<action>[\w` .-]+?))?[.?!]?\s*",
        question,
    )
    if population:
        roles = tuple(set(words(role)) - {"the", "a", "an"} for role in re.split(
            r",\s*(?:and\s+)?|\band\b", population["fields"], flags=re.I,
        ))
        if 1 <= len(roles) <= 5 and all(roles):
            return population["name"], roles, set(words(population["action"] or "")), "population"
    placement = re.fullmatch(
        _COMMAND
        + r"`?(?P<name>[A-Za-z][A-Za-z0-9_.]*(?:\s+[a-z][a-z0-9_]{1,24}){0,2})`?"
        r"\s+(?i:schema|declaration)\s+(?i:and its placement on)\s+"
        r"(?P<context>[A-Za-z][A-Za-z0-9_ -]{0,55})[.?!]?\s*",
        question,
    )
    if placement:
        context = re.sub(r"\b([a-zA-Z]{2,})ies\b", r"\1y", placement["context"])
        return placement["name"], (), set(words(context)), "placement"
    branches = re.fullmatch(
        _COMMAND
        + _TYPE
        + r"\s+(?P<fields>`?[a-z_]\w*`?(?:\s*,?\s+(?:and\s+)?`?[a-z_]\w*`?){1,4})"
        r"\s+(?i:fields along with the)\s+(?P<context>[a-z][a-z0-9_ -]{0,40})"
        r"\s+(?i:branches that (?:interpret|use|read) them)[.?!]?\s*",
        question,
    )
    if branches:
        fields = tuple(
            dict.fromkeys(
                word.strip("`")
                for word in re.findall(r"`?[a-z_]\w*`?", branches["fields"])
                if word != "and"
            )
        )
        if len(fields) >= 2:
            context = set(words(branches["context"]))
            context.update(
                word[:-3] + "e" for word in tuple(context) if word.endswith("ation")
            )
            context.update(
                word[:-3] + "e" for word in tuple(context) if word.endswith("ing")
            )
            return branches["name"], fields, context, "branches"
    return None


def _fields(owner):
    return {
        node.target.id: node
        for node in owner.body
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
    }


def _class_schema(source, owner):
    if not isinstance(owner, ast.ClassDef) or owner not in source.tree.body:
        return None
    imports, stable, _ = bindings(source.tree, source.path)
    fields = _fields(owner)
    if not fields or owner.name not in stable or owner.keywords:
        return None
    if any(
        imports.get(dotted(dec.func if isinstance(dec, ast.Call) else dec))
        != "dataclasses.dataclass"
        for dec in owner.decorator_list
    ):
        return None
    first = min([owner.lineno, *(dec.lineno for dec in owner.decorator_list)])
    return (
        source,
        first,
        max(field.end_lineno for field in fields.values()),
        owner.lineno,
        owner.name,
    )


def _type_aliases(source, target, leaf, origin):
    imports, stable, _ = bindings(source.tree, source.path)
    aliases = {
        name + target[len(module) :]
        for name, module in imports.items()
        if target == module or target.startswith(module + ".")
    }
    return aliases | (
        {leaf} if str(source.path) == origin and leaf in stable else set()
    )


def _has_annotation(node, aliases):
    if node is None:
        return False
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and len(node.value) <= 256
    ):
        try:
            node = ast.parse(node.value, mode="eval").body
        except (SyntaxError, ValueError):
            return False
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _has_annotation(node.left, aliases) or _has_annotation(
            node.right, aliases
        )
    if isinstance(node, ast.Subscript) and dotted(node.value) in {
        "list",
        "tuple",
        "dict",
        "set",
        "Optional",
        "Union",
        "Sequence",
        "Mapping",
        "typing.Optional",
        "typing.Union",
        "typing.Sequence",
        "typing.Mapping",
    }:
        args = node.slice.elts if isinstance(node.slice, ast.Tuple) else (node.slice,)
        return any(
            _has_annotation(arg, aliases)
            for arg in args
            if not isinstance(arg, ast.Constant)
        )
    return dotted(node) in aliases


def _used_in_branches(function, parent, field_names):
    hits = set()
    for node in local_nodes(function):
        if not isinstance(node, (ast.If, ast.IfExp, ast.While)):
            continue
        for item in ast.walk(node.test):
            if (
                isinstance(item, ast.Attribute)
                and dotted(item.value) == parent
                and item.attr in field_names
            ):
                hits.add(item.attr)
    return hits


def _branch_context(source, aliases, field_names, terms):
    _, stable, _ = bindings(source.tree, source.path)
    for function in source.tree.body:
        if (
            not isinstance(function, ast.FunctionDef)
            or function.decorator_list
            or function.name not in stable
            or not terms & set(words(function.name))
        ):
            continue
        _, locally_stable, local_names = bindings(function, source.path)
        receivers = [
            arg.arg
            for arg in (
                *function.args.args,
                *function.args.posonlyargs,
                *function.args.kwonlyargs,
            )
            if arg.arg in locally_stable
            and _has_annotation(
                arg.annotation,
                {
                    alias
                    for alias in aliases
                    if alias.partition(".")[0] not in local_names
                },
            )
        ]
        if len(receivers) != 1:
            continue
        (receiver,) = receivers
        if any(
            isinstance(node, (ast.Global, ast.Nonlocal))
            for node in local_nodes(function)
        ):
            continue
        called = {
            dotted(node.func)
            for node in local_nodes(function)
            if isinstance(node, ast.Call)
        }
        controls = []
        covered = set()
        for statement in function.body:
            if isinstance(statement, ast.If):
                found = set()
                branch = statement
                while isinstance(branch, ast.If):
                    found.update(
                        item.attr
                        for item in ast.walk(branch.test)
                        if isinstance(item, ast.Attribute)
                        and dotted(item.value) == receiver
                        and item.attr in field_names
                    )
                    branch = branch.orelse[0] if len(branch.orelse) == 1 else None
            elif (
                isinstance(statement, ast.FunctionDef)
                and not statement.decorator_list
                and statement.name in locally_stable & called
                and receiver not in bindings(statement, source.path)[2]
                and not any(
                    isinstance(node, (ast.Global, ast.Nonlocal))
                    for node in local_nodes(statement)
                )
            ):
                found = _used_in_branches(statement, receiver, field_names)
            else:
                continue
            if found:
                controls.append(statement)
                covered.update(found)
        if covered != field_names:
            continue
        dependencies = {
            dotted(node.func)
            for block in controls
            if isinstance(block, ast.If)
            for node in ast.walk(block)
            if isinstance(node, ast.Call)
        }
        helper_starts = [
            statement.lineno
            for statement in function.body
            if isinstance(statement, ast.FunctionDef)
            and not statement.decorator_list
            and statement.name in dependencies & locally_stable
            and statement.lineno < controls[0].lineno
        ]
        start = min([controls[0].lineno, *helper_starts])
        end = max(node.end_lineno for node in controls)
        first_body = function.body[0].lineno
        passages = [(source, start, end, start, function.name)]
        if first_body > function.lineno and first_body < start:
            passages.insert(
                0,
                (
                    source,
                    function.lineno,
                    first_body - 1,
                    function.lineno,
                    function.name,
                ),
            )
        yield passages


def _placement_context(source, aliases, terms, declared):
    for owner in source.tree.body:
        if (
            not isinstance(owner, ast.ClassDef)
            or owner is declared
            or not terms <= set(words(owner.name))
        ):
            continue
        if not (span := _class_schema(source, owner)):
            continue
        local_names = bindings(owner, source.path)[2]
        usable = {
            alias for alias in aliases if alias.partition(".")[0] not in local_names
        }
        if any(
            _has_annotation(field.annotation, usable)
            for field in _fields(owner).values()
        ):
            yield [span]


def _populated_fields(roles, values, imported_target):
    matches = []
    for role in roles:
        available = []
        for field, value in values.items():
            labels = set(words(field))
            if field in {"created_by", "createdBy", "creator"}:
                labels.update(("creator", "author"))
            if field in {"created_at", "createdAt", "creation_time", "created_on"}:
                labels.update(("creation", "time", "timestamp"))
            if "utc" in role:
                labels.discard("utc")
                if utc_value(value, imported_target):
                    labels.add("utc")
            if role <= labels:
                available.append(field)
        if len(available) != 1:
            return False
        matches.extend(available)
    return len(set(matches)) == len(matches)


def _population_context(source, aliases, roles, terms, declared_fields):
    definitions = direct_definitions(source.tree)
    imports, stable, _ = bindings(source.tree, source.path)
    for name, function in definitions.items():
        if (not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef))
                or function.decorator_list or not terms <= set(words(name))):
            continue
        owner_name, _, _ = name.rpartition(".")
        if owner_name:
            owner = definitions[owner_name]
            if (not isinstance(owner, ast.ClassDef) or owner not in source.tree.body
                    or owner.name not in stable or owner.decorator_list
                    or function.name not in bindings(owner, source.path)[1]
                    or replaced_method(source.tree, function.name, float("inf"), owner.name)):
                continue
        elif function.name not in stable:
            continue
        local_imports, _, locals_ = bindings(function, source.path)
        if any(isinstance(item, (ast.Global, ast.Nonlocal)) for item in local_nodes(function)):
            continue
        returned = next((statement for statement in function.body
                         if isinstance(statement, (ast.Return, ast.Raise))), None)
        if not isinstance(returned, ast.Return):
            continue
        construction = returned.value
        if isinstance(construction, ast.Name):
            if declared_fields & set(replaced_methods(function, returned.lineno, construction.id)):
                continue
            construction = assigned_value(function, construction.id, returned.lineno, source.path)
        if not isinstance(construction, ast.Call) or construction.args:
            continue
        target = dotted(construction.func)
        if target not in aliases or target.partition(".")[0] in locals_:
            continue
        fields = {keyword.arg: keyword.value for keyword in construction.keywords}
        if len(fields) != len(construction.keywords) or not fields.keys() <= declared_fields:
            continue
        values = {}
        for field, value in fields.items():
            if isinstance(value, ast.Name):
                if origin := assigned_value(function, value.id, construction.lineno, source.path):
                    value = origin
            values[field] = value
        visible_imports = {
            alias.asname or alias.name.split(".")[0]: statement.end_lineno
            for statement in function.body
            if isinstance(statement, (ast.Import, ast.ImportFrom))
            for alias in statement.names
        }

        def imported_target(value):
            head, dot, suffix = dotted(value).partition(".")
            origin = imports.get(head)
            if head in locals_:
                start = visible_imports.get(head, float("inf"))
                origin = local_imports.get(head) if start < value.lineno else None
            return origin + dot + suffix if origin else ""

        if _populated_fields(roles, values, imported_target):
            # Cite the producer's exact span, including local imports and the return.
            yield [(source, function.lineno, function.end_lineno, construction.lineno, name)]


def _joined_spans(declaration, usage):
    if len(usage) == 1:
        other, first, last, _, _ = usage[0]
        source, left, right, anchor, name = declaration
        # Preserve one source interval when adjacent class declarations jointly
        # describe the relationship. Only whitespace may occur between them.
        if str(source.path) == str(other.path) and right < first:
            if all(not line.strip() for line in source.lines[right : first - 1]):
                return [(source, left, last, anchor, name)]
    return [declaration, *usage]


def _named_schema(query, name):
    revision, scope = query.rev, query.scope
    if " " not in name:
        found = find_symbol_at(revision, name, scope=scope, limit=2)
        if found["truncated"] or len(found["matches"]) != 1:
            return None
        (hit,) = found["matches"]
        candidates = [
            (hit["path"], hit["blob"], name.rsplit(".", 1)[-1], hit["start_line"])
        ]
    else:
        requested = words(name)
        with revision_snapshot(revision, scope, 1, include_failures=False) as (
            db,
            params,
            _,
        ):
            rows = ranked_candidates(
                db,
                params,
                f'name : "{requested[0]}"*',
                32,
                "definition",
                role="implementation",
                unique_symbols=True,
                include_body=False,
            )
        candidates = []
        for raw_path, oid, _, local, start, _, _ in rows:
            actual = words(local)
            if (
                "." not in local
                and len(actual) == len(requested)
                and all(
                    got == wanted or len(got) >= 3 and wanted.startswith(got)
                    for got, wanted in zip(actual, requested, strict=True)
                )
            ):
                candidates.append((os.fsdecode(raw_path), oid, local, start))
    matches = []
    for path, oid, leaf, start in candidates:
        source = query.load(path)
        if not source or not source.tree or source.entry.oid != oid:
            continue
        owner = direct_definitions(source.tree).get(leaf)
        declaration = _class_schema(source, owner)
        if declaration and owner.lineno == start:
            matches.append((path, leaf, owner, declaration))
    return matches[0] if len(matches) == 1 else None


def type_context_group(query, plan):
    name, fields, terms, mode = plan
    revision, scope = query.rev, query.scope
    resolved = _named_schema(query, name)
    if not resolved:
        return []
    origin, leaf, owner, declaration = resolved
    declared_fields = _fields(owner).keys()
    if mode == "branches" and not set(fields) <= declared_fields:
        return []
    paths = type_candidate_paths(revision, scope, leaf, origin)
    query.prepare(paths)
    target = ".".join((module_name(origin), leaf))
    result = []
    for path in paths:
        source = query.load(path)
        if (
            not source
            or not source.tree
            or not (aliases := _type_aliases(source, target, leaf, origin))
        ):
            continue
        if mode == "population":
            candidates = _population_context(source, aliases, fields, terms, declared_fields)
        elif mode == "branches":
            candidates = _branch_context(source, aliases, set(fields), terms)
        else:
            candidates = _placement_context(source, aliases, terms, owner)
        for use in candidates:
            if result:
                return []
            result = _joined_spans(declaration, use)
    return result
