"""Use the index's SQLite FTS tokenizer for ranking vocabulary, without persisted writes."""
from functools import lru_cache
import sqlite3
import threading

_local = threading.local()


def _terms(text):
    db = getattr(_local, "db", None)
    if db is None:
        db = sqlite3.connect(":memory:")
        db.execute("CREATE VIRTUAL TABLE words USING fts5(body, tokenize='porter unicode61')")
        db.execute("CREATE VIRTUAL TABLE vocabulary USING fts5vocab(words, 'row')")
        _local.db = db
    db.execute("DELETE FROM words")
    db.execute("INSERT INTO words(body) VALUES (?)", (text,))
    result = frozenset(row[0] for row in db.execute("SELECT term FROM vocabulary"))
    db.commit()
    return result


_cached = lru_cache(maxsize=4096)(_terms)


def terms(text):
    return set(_cached(text) if len(text) <= 512 else _terms(text))
