from __future__ import annotations

import json
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


@dataclass(frozen=True)
class Chunk:
    source_id: int
    chunk_id: int
    path: str
    source_type: str
    title: str
    heading: str
    text: str
    rank: float | None = None


@dataclass(frozen=True)
class NoteSearchResult:
    note_id: int
    title: str
    body: str
    tags: list[str]
    links: list[str]
    author: str
    created_at: float
    rank: float | None = None


class KnowledgeStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.init_schema()

    def close(self) -> None:
        self.conn.close()

    def init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sources (
                id INTEGER PRIMARY KEY,
                path TEXT NOT NULL UNIQUE,
                source_type TEXT NOT NULL,
                title TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                modified_at REAL NOT NULL,
                indexed_at REAL NOT NULL,
                error TEXT
            );

            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY,
                source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                chunk_index INTEGER NOT NULL,
                heading TEXT NOT NULL,
                text TEXT NOT NULL,
                token_estimate INTEGER NOT NULL,
                UNIQUE(source_id, chunk_index)
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                source_id UNINDEXED,
                chunk_id UNINDEXED,
                title,
                heading,
                text,
                tokenize='porter unicode61'
            );

            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                tags TEXT NOT NULL,
                links TEXT NOT NULL,
                author TEXT NOT NULL,
                created_at REAL NOT NULL
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
                note_id UNINDEXED,
                title,
                body,
                tags,
                tokenize='porter unicode61'
            );

            CREATE TABLE IF NOT EXISTS entities (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL COLLATE NOCASE,
                kind TEXT NOT NULL,
                UNIQUE(name, kind)
            );

            CREATE TABLE IF NOT EXISTS edges (
                id INTEGER PRIMARY KEY,
                from_entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                to_entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                relation TEXT NOT NULL,
                source_id INTEGER REFERENCES sources(id) ON DELETE SET NULL,
                note_id INTEGER REFERENCES notes(id) ON DELETE SET NULL,
                evidence TEXT NOT NULL,
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ingest_errors (
                id INTEGER PRIMARY KEY,
                path TEXT NOT NULL,
                error TEXT NOT NULL,
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY,
                event_type TEXT NOT NULL,
                payload TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            """
        )
        self.conn.commit()

    def upsert_source(
        self,
        *,
        path: Path,
        source_type: str,
        title: str,
        sha256: str,
        size_bytes: int,
        modified_at: float,
        chunks: list[tuple[str, str, int]],
        entities: Iterable[tuple[str, str]],
        edges: Iterable[tuple[str, str, str, str]],
    ) -> int:
        now = time.time()
        path_str = str(path)
        with self.conn:
            row = self.conn.execute("SELECT id, sha256 FROM sources WHERE path = ?", (path_str,)).fetchone()
            if row and row["sha256"] == sha256:
                return int(row["id"])

            if row:
                source_id = int(row["id"])
                self.conn.execute(
                    """
                    UPDATE sources
                    SET source_type=?, title=?, sha256=?, size_bytes=?, modified_at=?, indexed_at=?, error=NULL
                    WHERE id=?
                    """,
                    (source_type, title, sha256, size_bytes, modified_at, now, source_id),
                )
                self.conn.execute("DELETE FROM chunks WHERE source_id = ?", (source_id,))
                self.conn.execute("DELETE FROM chunks_fts WHERE source_id = ?", (source_id,))
                self.conn.execute("DELETE FROM edges WHERE source_id = ?", (source_id,))
            else:
                cur = self.conn.execute(
                    """
                    INSERT INTO sources(path, source_type, title, sha256, size_bytes, modified_at, indexed_at, error)
                    VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
                    """,
                    (path_str, source_type, title, sha256, size_bytes, modified_at, now),
                )
                source_id = int(cur.lastrowid)

            for chunk_index, (heading, text, token_estimate) in enumerate(chunks):
                cur = self.conn.execute(
                    """
                    INSERT INTO chunks(source_id, chunk_index, heading, text, token_estimate)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (source_id, chunk_index, heading, text, token_estimate),
                )
                chunk_id = int(cur.lastrowid)
                self.conn.execute(
                    """
                    INSERT INTO chunks_fts(source_id, chunk_id, title, heading, text)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (source_id, chunk_id, title, heading, text),
                )

            entity_ids: dict[tuple[str, str], int] = {}
            for name, kind in entities:
                entity_ids[(name.lower(), kind)] = self._entity_id(name, kind)
            for from_name, to_name, relation, evidence in edges:
                from_id = entity_ids.get((from_name.lower(), "concept")) or self._entity_id(from_name, "concept")
                to_id = entity_ids.get((to_name.lower(), "concept")) or self._entity_id(to_name, "concept")
                self.conn.execute(
                    """
                    INSERT INTO edges(from_entity_id, to_entity_id, relation, source_id, evidence, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (from_id, to_id, relation, source_id, evidence[:500], now),
                )

            self._audit("source_indexed", {"path": path_str, "chunks": len(chunks)})
        return source_id

    def record_ingest_error(self, path: Path, error: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO ingest_errors(path, error, created_at) VALUES (?, ?, ?)",
                (str(path), error, time.time()),
            )

    def clear_ingest_errors_under(self, root: Path) -> None:
        root_str = str(root)
        like = root_str.rstrip("/") + "/%"
        with self.conn:
            self.conn.execute("DELETE FROM ingest_errors WHERE path = ? OR path LIKE ?", (root_str, like))

    def search(self, query: str, *, limit: int = 10, source_type: str | None = None) -> list[Chunk]:
        query = query.strip()
        if not query:
            return []
        fts_query = _fts_query(query)
        params: list[Any] = [fts_query]
        type_clause = ""
        if source_type:
            type_clause = " AND s.source_type = ?"
            params.append(source_type)
        params.append(limit)
        rows = self.conn.execute(
            f"""
            SELECT
                c.id AS chunk_id,
                s.id AS source_id,
                s.path,
                s.source_type,
                s.title,
                c.heading,
                c.text,
                bm25(chunks_fts) AS rank
            FROM chunks_fts
            JOIN chunks c ON c.id = chunks_fts.chunk_id
            JOIN sources s ON s.id = c.source_id
            WHERE chunks_fts MATCH ? {type_clause}
            ORDER BY rank
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [
            Chunk(
                source_id=int(r["source_id"]),
                chunk_id=int(r["chunk_id"]),
                path=str(r["path"]),
                source_type=str(r["source_type"]),
                title=str(r["title"]),
                heading=str(r["heading"]),
                text=str(r["text"]),
                rank=float(r["rank"]),
            )
            for r in rows
        ]

    def search_notes(self, query: str, *, limit: int = 10) -> list[NoteSearchResult]:
        query = query.strip()
        if not query:
            return []
        rows = self.conn.execute(
            """
            SELECT
                n.id AS note_id,
                n.title,
                n.body,
                n.tags,
                n.links,
                n.author,
                n.created_at,
                bm25(notes_fts) AS rank
            FROM notes_fts
            JOIN notes n ON n.id = notes_fts.note_id
            WHERE notes_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (_fts_query(query), limit),
        ).fetchall()
        return [
            NoteSearchResult(
                note_id=int(r["note_id"]),
                title=str(r["title"]),
                body=str(r["body"]),
                tags=json.loads(r["tags"]),
                links=json.loads(r["links"]),
                author=str(r["author"]),
                created_at=float(r["created_at"]),
                rank=float(r["rank"]),
            )
            for r in rows
        ]

    def read_source(self, source_id: int, chunk_start: int | None = None, chunk_end: int | None = None) -> dict[str, Any]:
        source = self.conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
        if not source:
            raise KeyError(f"Unknown source_id: {source_id}")
        params: list[Any] = [source_id]
        range_clause = ""
        if chunk_start is not None:
            range_clause += " AND chunk_index >= ?"
            params.append(chunk_start)
        if chunk_end is not None:
            range_clause += " AND chunk_index <= ?"
            params.append(chunk_end)
        chunks = self.conn.execute(
            f"""
            SELECT id, chunk_index, heading, text, token_estimate
            FROM chunks
            WHERE source_id = ? {range_clause}
            ORDER BY chunk_index
            """,
            params,
        ).fetchall()
        return {
            "source": dict(source),
            "chunks": [dict(c) for c in chunks],
        }

    def list_sources(self, *, limit: int = 200, source_type: str | None = None) -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ""
        if source_type:
            where = "WHERE source_type = ?"
            params.append(source_type)
        params.append(limit)
        rows = self.conn.execute(
            f"""
            SELECT s.*, COUNT(c.id) AS chunk_count
            FROM sources s
            LEFT JOIN chunks c ON c.source_id = s.id
            {where}
            GROUP BY s.id
            ORDER BY s.indexed_at DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]

    def append_note(
        self,
        *,
        title: str,
        body: str,
        tags: list[str] | None = None,
        links: list[str] | None = None,
        author: str = "agent",
    ) -> int:
        tags = tags or []
        links = links or []
        now = time.time()
        with self.conn:
            cur = self.conn.execute(
                """
                INSERT INTO notes(title, body, tags, links, author, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (title, body, json.dumps(tags), json.dumps(links), author, now),
            )
            note_id = int(cur.lastrowid)
            self.conn.execute(
                "INSERT INTO notes_fts(note_id, title, body, tags) VALUES (?, ?, ?, ?)",
                (note_id, title, body, " ".join(tags)),
            )
            note_entity = self._entity_id(title, "note")
            for link in links:
                target = self._entity_id(link, "concept")
                self.conn.execute(
                    """
                    INSERT INTO edges(from_entity_id, to_entity_id, relation, note_id, evidence, created_at)
                    VALUES (?, ?, 'agent_note_about', ?, ?, ?)
                    """,
                    (note_entity, target, note_id, body[:500], now),
                )
            self._audit("note_appended", {"note_id": note_id, "title": title})
        return note_id

    def map_topic(self, topic: str, *, depth: int = 1, limit: int = 80) -> dict[str, Any]:
        topic_like = f"%{topic.strip()}%"
        rows = self.conn.execute(
            """
            SELECT
                e.id,
                e.name,
                e.kind,
                COUNT(ed.id) AS edge_count
            FROM entities e
            LEFT JOIN edges ed ON ed.from_entity_id = e.id OR ed.to_entity_id = e.id
            WHERE e.name LIKE ?
            GROUP BY e.id
            ORDER BY edge_count DESC, e.name
            LIMIT ?
            """,
            (topic_like, max(1, limit // 4)),
        ).fetchall()
        seed_ids = [int(r["id"]) for r in rows]
        if not seed_ids:
            chunks = self.search(topic, limit=10)
            for chunk in chunks:
                seed_ids.append(self._entity_id(chunk.title, "source"))
        seen = set(seed_ids)
        frontier = set(seed_ids)
        edge_rows: list[sqlite3.Row] = []
        for _ in range(max(1, depth)):
            if not frontier:
                break
            placeholders = ",".join("?" for _ in frontier)
            found = self.conn.execute(
                f"""
                SELECT
                    ed.id,
                    ed.relation,
                    ed.evidence,
                    fe.id AS from_id,
                    fe.name AS from_name,
                    fe.kind AS from_kind,
                    te.id AS to_id,
                    te.name AS to_name,
                    te.kind AS to_kind,
                    s.path AS source_path,
                    n.title AS note_title
                FROM edges ed
                JOIN entities fe ON fe.id = ed.from_entity_id
                JOIN entities te ON te.id = ed.to_entity_id
                LEFT JOIN sources s ON s.id = ed.source_id
                LEFT JOIN notes n ON n.id = ed.note_id
                WHERE ed.from_entity_id IN ({placeholders}) OR ed.to_entity_id IN ({placeholders})
                LIMIT ?
                """,
                [*frontier, *frontier, limit],
            ).fetchall()
            edge_rows.extend(found)
            next_frontier: set[int] = set()
            for row in found:
                for key in ("from_id", "to_id"):
                    value = int(row[key])
                    if value not in seen:
                        seen.add(value)
                        next_frontier.add(value)
            frontier = next_frontier

        nodes: dict[int, dict[str, Any]] = {}
        edges: list[dict[str, Any]] = []
        for row in edge_rows:
            nodes[int(row["from_id"])] = {
                "id": int(row["from_id"]),
                "label": row["from_name"],
                "type": row["from_kind"],
            }
            nodes[int(row["to_id"])] = {
                "id": int(row["to_id"]),
                "label": row["to_name"],
                "type": row["to_kind"],
            }
            edges.append(
                {
                    "id": int(row["id"]),
                    "source": int(row["from_id"]),
                    "target": int(row["to_id"]),
                    "relation": row["relation"],
                    "evidence": row["evidence"],
                    "source_path": row["source_path"],
                    "note_title": row["note_title"],
                }
            )
        return {
            "topic": topic,
            "nodes": list(nodes.values()),
            "edges": edges,
        }

    def stats(self) -> dict[str, Any]:
        keys = {
            "sources": "SELECT COUNT(*) FROM sources",
            "chunks": "SELECT COUNT(*) FROM chunks",
            "notes": "SELECT COUNT(*) FROM notes",
            "entities": "SELECT COUNT(*) FROM entities",
            "edges": "SELECT COUNT(*) FROM edges",
            "ingest_errors": "SELECT COUNT(*) FROM ingest_errors",
        }
        return {key: int(self.conn.execute(sql).fetchone()[0]) for key, sql in keys.items()}

    def recent_activity(self, *, limit: int = 20) -> dict[str, Any]:
        limit = max(1, min(int(limit), 100))
        events = self.conn.execute(
            """
            SELECT event_type, payload, created_at
            FROM audit_events
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        errors = self.conn.execute(
            """
            SELECT path, error, created_at
            FROM ingest_errors
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return {
            "events": [
                {
                    "event_type": str(row["event_type"]),
                    "payload": json.loads(str(row["payload"])),
                    "created_at": float(row["created_at"]),
                }
                for row in events
            ],
            "ingest_errors": [dict(row) for row in errors],
        }

    def _entity_id(self, name: str, kind: str) -> int:
        name = " ".join(str(name).split())[:240]
        kind = kind[:80]
        self.conn.execute(
            "INSERT OR IGNORE INTO entities(name, kind) VALUES (?, ?)",
            (name, kind),
        )
        row = self.conn.execute("SELECT id FROM entities WHERE name = ? AND kind = ?", (name, kind)).fetchone()
        return int(row["id"])

    def _audit(self, event_type: str, payload: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO audit_events(event_type, payload, created_at) VALUES (?, ?, ?)",
            (event_type, json.dumps(payload, sort_keys=True), time.time()),
        )


def _fts_query(query: str) -> str:
    terms = re.findall(r"[A-Za-z0-9_./:-]+", query)
    if not terms:
        return '""'
    return " OR ".join(f'"{term}"' for term in terms)
