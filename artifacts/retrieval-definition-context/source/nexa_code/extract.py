"""Extract path-independent Python names and searchable source windows."""

import ast
import io
import re
import tokenize
from dataclasses import dataclass
from pathlib import PurePosixPath

from .pairing import bindings, dotted, local_nodes
from .query_intent import source_import_aliases, structural_operations
from .source_operations import contains_guarded_raise, operation_words
from .structural_features import definition_features


@dataclass(frozen=True)
class Span:
    kind: str
    name: str
    start: int
    end: int
    doc: str
    body: str


def module_name(path: str) -> str:
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


_POSSESSIVE = re.compile(r"(?<=\w)'s\b")
_WORD_BOUNDARY = re.compile(r"([a-z0-9])([A-Z])")
_WORD_TOKENS = re.compile(r"[A-Za-z0-9]+")


def words(text):
    if "'s" in text:
        text = _POSSESSIVE.sub("", text)
    if not text.islower():
        text = _WORD_BOUNDARY.sub(r"\1 \2", text)
    tokens = [
        w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w
        for w in _WORD_TOKENS.findall(text.lower())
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


def code_text(src, node, *, include_nested=False, import_tree=None):
    # Docstrings/comments must not manufacture an executable operation match.
    names = []
    aliases = source_import_aliases(import_tree) if import_tree is not None else {}
    loaded = set()
    collect_loads = aliases and not include_nested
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
        elif collect_loads and isinstance(item, ast.Name) and isinstance(item.ctx, ast.Load):
            loaded.add(item.id)
    text = " ".join(names)
    if import_tree is not None:
        if aliases and include_nested:
            # Nested executables are visible to test discovery, but their
            # imports still cannot stand in for the enclosing test's imports.
            loaded = {
                item.id for item in local_nodes(node)
                if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Load)
            }
        text += " " + " ".join(aliases[name] for name in loaded & aliases.keys())
    return text


def call_names(nodes):
    return {
        target.rsplit(".", 1)[-1]
        for node in nodes if isinstance(node, ast.Call) and (target := dotted(node.func))
    }


def window_statements(node):
    return [
        stmt for stmt in node.body
        if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str))
    ]


def statement_feature(stmt):
    calls = [dotted(n.func) for n in local_nodes(ast.Module(body=[stmt], type_ignores=[]))
             if isinstance(n, ast.Call)]
    return calls, ast.unparse(stmt)


class Definitions(ast.NodeVisitor):
    def __init__(self, lines, prepare=False):
        self.lines = lines
        self.parents = []
        self.spans = []
        self.boundaries = {}
        self.prepared = {} if prepare else None

    def definition(self, node):
        name = ".".join([*self.parents, node.name])
        self.spans.append(
            Span(
                "definition",
                name,
                node.lineno,
                node.end_lineno,
                (ast.get_docstring(node) or "")
                .encode("utf-8", "backslashreplace")
                .decode(),
                self.lines[node.lineno - 1],
            )
        )
        # Start a searchable passage at the first executable statement after a docstring.
        first = node.body[0]
        if ast.get_docstring(node) is not None and len(node.body) > 1:
            first = node.body[1]
        self.boundaries[node.lineno] = name
        self.boundaries[first.lineno] = name
        self.boundaries.setdefault(node.end_lineno + 1, ".".join(self.parents))
        if (self.prepared is not None and node.end_lineno - node.lineno >= 40
                and isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))):
            key = (node.lineno, node.end_lineno)
            try:
                self.prepared[key] = [statement_feature(stmt) for stmt in window_statements(node)]
            except RecursionError:
                pass  # Source inventory remains usable for deep syntax.
        self.parents.append(node.name)
        self.generic_visit(node)
        self.parents.pop()

    visit_ClassDef = visit_FunctionDef = visit_AsyncFunctionDef = definition

    def visit_Import(self, node):
        # AST columns are UTF-8 byte offsets and two imports may share a line.
        selected = [
            line.encode("utf-8")
            for line in self.lines[node.lineno - 1 : node.end_lineno]
        ]
        selected[-1] = selected[-1][: node.end_col_offset]
        selected[0] = selected[0][node.col_offset :]
        body = b"\n".join(selected).decode("utf-8")
        self.spans.append(Span("import", "", node.lineno, node.end_lineno, "", body))

    visit_ImportFrom = visit_Import


def direct_definitions(tree):
    definitions = {}

    def collect(nodes, prefix=""):
        for node in nodes:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + node.name
                definitions[name] = node
                collect(node.body, name + ".")

    collect(tree.body)
    return definitions


def definition_facts(tree, *, include_operations):
    """Conservative facts for the direct definitions used by source search."""
    for name, node in direct_definitions(tree).items():
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        try:
            executable = code_text(None, node, import_tree=tree)
            terms = set(words(ast.unparse(node))) | set(words(executable))
            operations = set()
            if include_operations:
                name_words = words(node.name)
                operations = operation_words(executable)
                if name_words:
                    operations.update(operation_words(name_words[0]))
                operations.update(structural_operations(node, local_nodes, dotted, {"compute", "load"}))
                if contains_guarded_raise(node):
                    operations.add("validate")
                # Mutation includes a query-dependent keyword witness.
                operations.add("mutate")
        except RecursionError:
            continue
        if len(terms) <= 4096:
            yield name, (sorted(terms), sorted(operations))


def source_links(tree, *, only=None):
    """Index direct calls and annotation references as discovery hints."""
    definitions = direct_definitions(tree)
    # Absolute imports and local definitions are independent of the blob's path.
    path = PurePosixPath("module.py")
    imports, stable, _ = bindings(tree, path)
    absolute_imports = {
        alias.asname or alias.name.split(".")[0]
        for stmt in tree.body
        if isinstance(stmt, ast.Import) or isinstance(stmt, ast.ImportFrom) and stmt.level == 0
        for alias in stmt.names
    }
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    for name, node in definitions.items():
        if only is not None and name != only:
            continue
        owner_name, _, _ = name.rpartition(".")
        owner = definitions.get(owner_name)
        if owner is not None and not isinstance(owner, ast.ClassDef):
            continue
        if name.split(".")[0] not in stable:
            continue
        _, local_stable, locally_bound = bindings(node, path)
        receiver = ""
        annotations = []
        used = []
        if isinstance(node, functions):
            params = node.args.posonlyargs + node.args.args
            if owner is not None and params and params[0].arg in local_stable and not node.decorator_list:
                receiver = params[0].arg
            annotations = [arg.annotation for arg in (*params, *node.args.kwonlyargs)]
            annotations.append(node.returns)
            # Signature names resolve in the enclosing scope, not among parameters.
            used = [(dotted(item.func), "call", locally_bound) for item in local_nodes(node)
                    if isinstance(item, ast.Call)]
        elif isinstance(node, ast.ClassDef):
            annotations = [item.annotation for item in node.body if isinstance(item, ast.AnnAssign)]
        used.extend((dotted(part), "type", set()) for annotation in annotations if annotation is not None
                    for part in ast.walk(annotation) if isinstance(part, (ast.Name, ast.Attribute)))
        for target, kind, shadowed in used:
            head, dot, tail = target.partition(".")
            if kind == "call" and receiver and head == receiver and tail:
                local = owner_name + "." + tail
                if local in definitions and local != name and isinstance(definitions[local], functions):
                    yield name, kind, "", local
            elif head not in shadowed:
                if not dot and head in stable and head in definitions and head != name:
                    yield name, kind, "", head
                elif head in imports and head in absolute_imports:
                    yield name, kind, "absolute", imports[head] + dot + tail


def extract(data: bytes, language: str, statement_rows=None, term_rows=None, *, source_facts=None,
            call_sites=None, structures=None, links=None):
    if b"\0" in data:
        return [], "binary", ""
    error = ""
    text = data.decode("utf-8", "replace")
    if language == "python":
        try:
            encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
            text = data.decode(encoding)
            if "\r" in text.replace("\r\n", ""):
                raise ValueError(
                    "Bare CR line endings do not have Git line coordinates"
                )
            tree = ast.parse(text)
        except (SyntaxError, ValueError, LookupError, RecursionError) as exc:
            error = str(exc)
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    spans = []
    boundaries = {}
    if language == "python" and not error:
        visitor = Definitions(lines, prepare=statement_rows is not None)
        try:
            if structures is not None:
                structures.extend(definition_features(direct_definitions(tree)))
            visitor.visit(tree)
            spans.extend(visitor.spans)
            boundaries = visitor.boundaries
            if statement_rows is not None:
                statement_rows.update(visitor.prepared)
            if term_rows is not None or source_facts is not None:
                facts = dict(definition_facts(tree, include_operations=source_facts is not None))
                if term_rows is not None:
                    term_rows.update((name, terms) for name, (terms, _) in facts.items())
                if source_facts is not None:
                    source_facts.update(facts)
            if call_sites is not None:
                call_sites.update(
                    (name, target)
                    for name, node in direct_definitions(tree).items()
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    for target in call_names(local_nodes(node))
                )
            if links is not None:
                links.update(source_links(tree))
        except (RecursionError, IndexError) as exc:
            error = str(exc)
    cuts = sorted({0, len(lines), *(line - 1 for line in boundaries)})
    owner = ""
    for left, right in zip(cuts, cuts[1:]):
        owner = boundaries.get(left + 1, owner)
        for start in range(left, right, 8):
            end = min(start + 8, right)
            spans.append(
                Span("text", owner, start + 1, end, "", "\n".join(lines[start:end]))
            )
    return spans, "parse_error" if error else "ok", error
