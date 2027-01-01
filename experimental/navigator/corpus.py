"""One FTS5 corpus per repository, policy and commit. The shared index stays read-only."""

from contextvars import ContextVar
import sqlite3
import time

from nexa_code.index import RANKED_CORPUS_TABLE, TOKENIZER


# A managed request must never replace a raced publication with an inline build.
require_publication = ContextVar("require_publication", default=False)


def build(db, snapshot, *, background):
    """Keep source rowids for deterministic ties. Store postings and join keys only."""
    schema, source = ("main", "src") if background else ("temp", "main")
    options = (
        ",content='',contentless_delete=1,contentless_unindexed=1"
        if sqlite3.sqlite_version_info >= (3, 50, 0)
        else ""
    )
    db.execute(f"""CREATE VIRTUAL TABLE {schema}.ranked USING fts5(
        path,name,doc,body,variant UNINDEXED,span UNINDEXED,tokenize='{TOKENIZER}'{options})""")
    (high,) = db.execute(f"SELECT max(id) FROM {source}.ranked_docsize").fetchone()
    for offset in range(0, high or 0, 2000):
        start = time.monotonic()
        db.execute(
            f"""INSERT INTO {schema}.ranked(rowid,path,name,doc,body,variant,span)
            SELECT a.rowid,a.path,a.name,a.doc,a.body,a.variant,a.span
            FROM {source}.ranked a CROSS JOIN {source}.members m
            ON m.snapshot=? AND m.variant=a.variant
            WHERE a.rowid>? AND a.rowid<=? ORDER BY a.rowid""",
            (snapshot, offset, offset + 2000),
        )
        if background:
            time.sleep(2 * (time.monotonic() - start))
    db.execute(f"""CREATE TABLE {schema}.{RANKED_CORPUS_TABLE} AS
        SELECT 1 singleton,max(id) last_rowid,count(*) documents FROM {schema}.ranked_docsize""")


def bind(db, rev, snapshot):
    """Shadow every unqualified ranking lookup, including direct MATCH probes."""
    from .projection import prepared_for

    prepared = prepared_for(rev, db, snapshot)
    if prepared:
        db.execute("ATTACH DATABASE ? AS pin", (prepared.uri,))
        if db.execute("SELECT stamp FROM pin.meta").fetchone() != (prepared.key,):
            raise ValueError("Projection changed. Start a fresh discovery.")
        db.execute(
            "CREATE TEMP VIEW ranked AS SELECT rowid,ranked,rank,variant,span FROM pin.ranked"
        )
        db.execute(
            "CREATE TEMP VIEW ranked_docsize AS SELECT id FROM pin.ranked_docsize"
        )
        db.execute(
            f"CREATE TEMP VIEW {RANKED_CORPUS_TABLE} AS SELECT * FROM pin.{RANKED_CORPUS_TABLE}"
        )
        schema = "pin"
    elif require_publication.get():
        raise ValueError("Navigation changed during the request")
    elif db.execute(
        "SELECT 1 FROM snapshots WHERE id<>? LIMIT 1", (snapshot,)
    ).fetchone():
        # A read may race the first refresh. Never substitute the shared IDF.
        build(db, snapshot, background=False)
        schema = "temp"
    else:
        return
    db.execute(
        f"CREATE VIRTUAL TABLE temp.term_frequency USING fts5vocab({schema}, ranked, row)"
    )


def reader_key(rev, ranking):
    from .projection import path_for
    from .search import generation
    from nexa_code.index import identity

    try:
        info = path_for(rev).stat()
        publication = info.st_dev, info.st_ino, info.st_mtime_ns
    except FileNotFoundError:
        publication = None
    return identity(rev), ranking, generation(rev), publication
