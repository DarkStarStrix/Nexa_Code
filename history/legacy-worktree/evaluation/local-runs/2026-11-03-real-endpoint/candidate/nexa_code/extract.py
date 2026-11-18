"""Extract path-independent Python names and searchable source windows."""

import ast
import io
import tokenize
from dataclasses import dataclass
from pathlib import PurePosixPath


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


class Definitions(ast.NodeVisitor):
    def __init__(self, lines):
        self.lines = lines
        self.parents = []
        self.spans = []
        self.boundaries = {}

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


def extract(data: bytes, language: str):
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
        visitor = Definitions(lines)
        try:
            visitor.visit(tree)
            spans.extend(visitor.spans)
            boundaries = visitor.boundaries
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
