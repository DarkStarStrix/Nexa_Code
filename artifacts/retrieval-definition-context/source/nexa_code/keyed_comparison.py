"""Compare keyed registration policies using writes in committed definitions."""

import ast
import os
from pathlib import PurePosixPath
import re

from .extract import module_name, words
from .pairing import bindings, dotted
from .receivers import replaced_method
from .retrieval import find_symbols_at, is_test_path


_REPLACE = r"(?:replac(?:e|es|ing)|overwrit(?:e|es|ing))"
_REGISTER = r"(?:register(?:s|ing)?|add(?:s|ing)?|insert(?:s|ing)?)"
_COMPARISON = re.compile(
    rf"\s*(?:what\s+is\s+the\s+difference\s+between\s+|compare\s+)?"
    rf"{_REPLACE}\s+(?:(?:a|an|the)\s+)?(?P<subject>[\w -]+?)\s+"
    rf"(?:and|versus|vs\.?|with)\s+{_REGISTER}\s+(?:one|it)\s+"
    r"(?:in|under)\s+`?(?P<package>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)`?[.?]?\s*$",
    re.I,
)


def keyed_comparison_request(question):
    match = _COMPARISON.fullmatch(question)
    if not match:
        return None
    subject = set(words(match["subject"]))
    terms = subject - {"callable"}
    return (terms, "callable" in subject, match["package"].replace(".", "/")) if 1 <= len(terms) <= 3 else None


def callable_annotation(source, node, annotation):
    imports, stable, _ = bindings(source.tree, source.path)
    if isinstance(annotation, ast.Name) and annotation.id in stable and annotation.id not in imports:
        declaration = next(
            (stmt for stmt in source.tree.body if isinstance(stmt, ast.Assign)
             and len(stmt.targets) == 1 and dotted(stmt.targets[0]) == annotation.id
             and stmt.end_lineno < node.lineno),
            None,
        )
        if declaration is None:
            return False
        annotation = declaration.value
    base = annotation.value if isinstance(annotation, ast.Subscript) else annotation
    head, rest, tail = dotted(base).partition(".")
    return head in stable and imports.get(head, "") + rest + tail in {
        "typing.Callable", "collections.abc.Callable",
    }


def write_policy(source, name, node, require_callable):
    owner_name, sep, method = name.rpartition(".")
    if not sep or "." in owner_name or not isinstance(node, ast.FunctionDef) or node.decorator_list:
        return None
    owner = next((cls for cls in source.tree.body if isinstance(cls, ast.ClassDef) and cls.name == owner_name), None)
    if (owner is None or node not in owner.body or owner.bases or owner.keywords or owner.decorator_list
            or owner_name not in bindings(source.tree, source.path)[1]
            or method not in bindings(owner, source.path)[1]
            or replaced_method(source.tree, method, float("inf"), owner_name)):
        return None
    args = node.args
    parameters = [*args.posonlyargs, *args.args]
    if (len(parameters) != 3 or args.kwonlyargs or args.vararg or args.kwarg
            or require_callable and not callable_annotation(source, node, parameters[2].annotation)):
        return None
    receiver, key, value = (argument.arg for argument in parameters)
    statements = node.body[int(ast.get_docstring(node) is not None):]
    if len(statements) not in (1, 2):
        return None
    store = statements[-1]
    if not (isinstance(store, ast.Assign) and len(store.targets) == 1
            and isinstance(target := store.targets[0], ast.Subscript)
            and isinstance(target.value, ast.Attribute) and dotted(target.value.value) == receiver
            and dotted(target.slice) == key and dotted(store.value) == value):
        return None
    if len(statements) == 1:
        return "unconditional"
    guard = statements[0]
    if (isinstance(guard, ast.If) and not guard.orelse and len(guard.body) == 1
            and isinstance(guard.body[0], ast.Raise) and guard.body[0].exc is not None
            and isinstance(test := guard.test, ast.Compare) and len(test.ops) == 1
            and isinstance(test.ops[0], ast.In) and dotted(test.left) == key
            and dotted(test.comparators[0]) == dotted(target.value)):
        return "reject_existing"
    return None


def keyed_comparison_group(query, plan, verify):
    terms, require_callable, package = plan
    scope = query.scope
    package_prefix = PurePosixPath(package)
    if scope and not package_prefix.is_relative_to(scope):
        return ()
    scoped = find_symbols_at(query.rev, ("register", "add", "insert"), package, limit=48)
    names = set()
    for result in scoped.values():
        if result["truncated"]:
            return ()
        for hit in result["matches"]:
            name = hit["qualified_name"].removeprefix(module_name(hit["path"]) + ".")
            if name.count(".") == 1 and terms <= set(words(name)):
                names.add(name)
    if len(names) > 16:
        return ()
    results = find_symbols_at(query.rev, sorted(names), scope, limit=12)
    candidates = {}
    for name, result in results.items():
        if result["truncated"]:
            return ()
        for hit in result["matches"]:
            path = hit["path"]
            if not is_test_path(os.fsencode(path)) and path.endswith(".py"):
                candidates.setdefault(name, []).append(hit)
    query.prepare(hit["path"] for hits in candidates.values() for hit in hits)
    pairs = []
    for name, hits in candidates.items():
        sides = {"unconditional": [], "reject_existing": []}
        for hit in hits:
            entry = verify(query, hit)
            if entry is None or entry[0] != name:
                continue
            policy = write_policy(entry[1], name, entry[2], require_callable)
            inside = PurePosixPath(hit["path"]).is_relative_to(package_prefix)
            if policy == ("reject_existing" if inside else "unconditional"):
                sides[policy].append(entry)
        if all(len(side) == 1 for side in sides.values()):
            pairs.append(tuple(side[0] for side in sides.values()))
        elif all(sides.values()):
            return ()
    return pairs[0] if len(pairs) == 1 else ()
