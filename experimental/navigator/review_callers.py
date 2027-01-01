"""Verified Python callers of changed definitions on a single review side."""

import sqlite3
import subprocess

from nexa_code.index import MissingIndex, db_path
from nexa_code.retrieval import is_test_path, open_revision_index

from .maintenance import local_db
from .projection import path_for
from .references import References, reverse
from .search import Catalog
from .session import Session


def _targets(session, side, result):
    for item in result["changes"]:
        path = item["path"]
        rows = [h[side] for h in item["hunks"] if side in h]
        if not rows or not path.endswith(".py"):
            continue
        targets = set()
        for row in rows:
            touched = {
                node
                for node in session.catalog.by_path.get(path, ())
                if node.start <= row["end_line"] and row["start_line"] <= node.end
            }
            if not touched:
                result["gaps"].append(f"{side}:unmapped_change")
            targets.update(touched)
        for loc in sorted(targets, key=lambda x: (x.start, x.end, x.name)):
            if loc.blob != item[side + "_blob"]:
                raise ValueError("Catalog target disagrees with committed source")
            yield loc


def callers(rev, side, result):
    paths = {
        item["path"]
        for item in result["changes"]
        if any(side in h for h in item["hunks"])
    }
    if any(not path.endswith(".py") for path in paths):
        result["gaps"].append(f"{side}:unsupported_language")
    if not any(path.endswith(".py") for path in paths):
        return
    try:
        local_db(db_path(rev.config))
        if not local_db(path_for(rev)).is_file():
            with open_revision_index(rev, ranking=False):
                result["gaps"].append(f"{side}:missing_navigation")
            return
        catalog = Catalog(rev, require_prepared=True)
        session = Session(
            rev.config,
            repo=rev.repo,
            sha=rev.sha,
            scope=result["scope"],
            catalog=catalog,
            seconds=5,
        )
        catalog.validate(session.rev)
        # No ranking is needed. Even a concurrent projection removal must not
        # trigger an inline fallback build of the lexical corpus.
        with open_revision_index(rev, ranking=False) as (db, snapshot):
            catalog._references = References(db, snapshot, catalog.nodes)
        prefix = session.scope + "/" if session.scope else ""
        if any(p.startswith(prefix) for p in catalog.references.incomplete):
            result["gaps"].append(f"{side}:partial_index")
        edges = []
        for i, loc in enumerate(_targets(session, side, result)):
            if i >= 16 or len(edges) >= 16:
                result["gaps"].append(f"{side}:caller_limit")
                result["truncated"] = True
                break
            for edge, caller in reverse(session, session._handle(loc), loc):
                if len(edges) >= 16:
                    result["gaps"].append(f"{side}:caller_limit")
                    result["truncated"] = True
                    break
                role = "test" if is_test_path(caller.path) else "consumer"
                quote = session._read(caller).cite(edge["line"], role)
                if len(quote["text"]) > 65536:
                    result["gaps"].append(f"{side}:caller_line_limit")
                    result["truncated"] = True
                    continue
                edges.append(
                    dict(
                        side=side,
                        sha=rev.sha,
                        target=[loc.path, loc.start, loc.end, loc.name],
                        **quote,
                    )
                )
        catalog.validate(rev)
        result["callers"].extend(edges)
    except MissingIndex:
        result["gaps"].append(f"{side}:missing_index")
    except (ValueError, OSError, sqlite3.Error, subprocess.CalledProcessError):
        result["gaps"].append(f"{side}:navigation_unavailable")
