from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .config import LabMemoryConfig
from .graph import extract_graph
from .storage import KnowledgeStore


@dataclass(frozen=True)
class IngestResult:
    indexed: int
    skipped: int
    errors: int


def reindex(config: LabMemoryConfig, store: KnowledgeStore, scope: str | None = None) -> IngestResult:
    roots = [_allowed_scope(config, scope)] if scope else [p.resolve() for p in config.roots]
    indexed = skipped = errors = 0
    for root in roots:
        store.clear_ingest_errors_under(root)
        if not root.exists():
            store.record_ingest_error(root, "Root does not exist")
            errors += 1
            continue
        for path in iter_files(root, config):
            try:
                if should_skip_file(path, config):
                    skipped += 1
                    continue
                text = extract_text(path)
                if not text.strip():
                    skipped += 1
                    continue
                stat = path.stat()
                title = title_for(path, text)
                chunks = chunk_text(text, chunk_chars=config.chunk_chars)
                entities, edges = extract_graph(path, title, text)
                store.upsert_source(
                    path=path,
                    source_type=source_type_for(path),
                    title=title,
                    sha256=sha256_file(path),
                    size_bytes=stat.st_size,
                    modified_at=stat.st_mtime,
                    chunks=chunks,
                    entities=entities,
                    edges=edges,
                )
                indexed += 1
            except Exception as exc:  # noqa: BLE001 - persisted for operator review.
                store.record_ingest_error(path, str(exc))
                errors += 1
    return IngestResult(indexed=indexed, skipped=skipped, errors=errors)


def _allowed_scope(config: LabMemoryConfig, scope: str) -> Path:
    requested = Path(scope).expanduser().resolve()
    allowed_roots = [root.expanduser().resolve() for root in config.roots]
    for root in allowed_roots:
        if requested == root or root in requested.parents:
            return requested
    raise ValueError(f"Scope is outside configured roots: {requested}")


def iter_files(root: Path, config: LabMemoryConfig) -> Iterable[Path]:
    for path in root.rglob("*"):
        if path.is_dir():
            continue
        parts = set(path.parts)
        if parts.intersection(config.ignore_dirs):
            continue
        yield path


def should_skip_file(path: Path, config: LabMemoryConfig) -> bool:
    name = path.name
    ext = path.suffix.lower()
    if name in config.ignore_names:
        return True
    if ext in config.ignore_exts:
        return True
    if ext not in config.supported_exts:
        return True
    try:
        if path.stat().st_size > config.max_file_bytes:
            return True
    except OSError:
        return True
    return False


def extract_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".md", ".markdown", ".txt", ".rst", ".yaml", ".yml"}:
        return path.read_text(encoding="utf-8", errors="replace")
    if ext == ".json":
        return _json_text(path)
    if ext == ".ipynb":
        return _ipynb_text(path)
    if ext == ".pdf":
        return _pdf_text(path)
    return path.read_text(encoding="utf-8", errors="replace")


def _json_text(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    try:
        return json.dumps(json.loads(raw), indent=2, sort_keys=True)
    except json.JSONDecodeError:
        return raw


def _ipynb_text(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    pieces: list[str] = []
    for cell in data.get("cells", []):
        source = cell.get("source", "")
        if isinstance(source, list):
            source = "".join(source)
        if source:
            pieces.append(str(source))
    return "\n\n".join(pieces)


def _pdf_text(path: Path) -> str:
    for module_name in ("pypdf", "PyPDF2"):
        try:
            module = __import__(module_name)
            reader = module.PdfReader(str(path))
            return "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception:
            pass
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        result = subprocess.run(
            [pdftotext, "-layout", str(path), "-"],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        return result.stdout
    raise RuntimeError("PDF extraction needs pypdf, PyPDF2, or pdftotext installed")


def chunk_text(text: str, *, chunk_chars: int) -> list[tuple[str, str, int]]:
    sections: list[tuple[str, str]] = []
    current_heading = "Document"
    current: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^(#{1,6})\s+(.+)$", line)
        if match and current:
            sections.append((current_heading, "\n".join(current).strip()))
            current = []
            current_heading = match.group(2).strip()
        elif match:
            current_heading = match.group(2).strip()
        current.append(line)
    if current:
        sections.append((current_heading, "\n".join(current).strip()))

    chunks: list[tuple[str, str, int]] = []
    for heading, section in sections:
        if not section:
            continue
        start = 0
        while start < len(section):
            end = min(len(section), start + chunk_chars)
            if end < len(section):
                newline = section.rfind("\n", start, end)
                if newline > start + chunk_chars // 2:
                    end = newline
            chunk = section[start:end].strip()
            if chunk:
                chunks.append((heading, chunk, max(1, len(chunk.split()))))
            start = end
    return chunks


def title_for(path: Path, text: str) -> str:
    for line in text.splitlines()[:40]:
        match = re.match(r"^#\s+(.+)$", line.strip())
        if match:
            return match.group(1).strip()[:240]
    return path.stem.replace("_", " ").replace("-", " ").strip()[:240] or path.name


def source_type_for(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return "paper"
    if ext in {".md", ".markdown", ".rst"}:
        return "doc"
    if ext in {".json", ".yaml", ".yml", ".ipynb"}:
        return "structured"
    return "text"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
