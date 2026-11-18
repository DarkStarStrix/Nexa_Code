from __future__ import annotations

import re
from pathlib import Path


WIKI_LINK_RE = re.compile(r"\[\[([^\]]+)\]\]")
MD_LINK_RE = re.compile(r"\[([^\]]{2,120})\]\(([^)]+)\)")
TAG_RE = re.compile(r"(?<!\w)#([A-Za-z][A-Za-z0-9_-]{2,60})")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)
METHOD_HINT_RE = re.compile(
    r"\b(neural operator|operator learning|transformer|diffusion|pde|surrogate|benchmark|dataset|inference|training|pipeline|gpu|cuda|slurm|kubernetes|docker)\b",
    re.IGNORECASE,
)


def extract_graph(path: Path, title: str, text: str) -> tuple[list[tuple[str, str]], list[tuple[str, str, str, str]]]:
    entities: set[tuple[str, str]] = {(title, "source")}
    edges: set[tuple[str, str, str, str]] = set()

    parent = path.parent.name
    if parent:
        entities.add((parent, "project"))
        edges.add((title, parent, "belongs_to_project", str(path)))

    for _, heading in HEADING_RE.findall(text):
        clean = _clean(heading)
        if clean:
            entities.add((clean, "concept"))
            edges.add((title, clean, "contains_heading", clean))

    for match in WIKI_LINK_RE.findall(text):
        clean = _clean(match)
        if clean:
            entities.add((clean, "concept"))
            edges.add((title, clean, "references", clean))

    for label, target in MD_LINK_RE.findall(text):
        clean = _clean(label)
        if clean:
            entities.add((clean, "concept"))
            edges.add((title, clean, "references", target[:240]))

    for tag in TAG_RE.findall(text):
        entities.add((tag, "tag"))
        edges.add((title, tag, "tagged", f"#{tag}"))

    for match in METHOD_HINT_RE.findall(text):
        clean = _clean(match)
        entities.add((clean, "concept"))
        edges.add((title, clean, "mentions", clean))

    return sorted(entities), sorted(edges)


def _clean(value: str) -> str:
    value = re.sub(r"\s+", " ", value.strip())
    value = value.strip("#`*_-. ")
    return value[:180]
