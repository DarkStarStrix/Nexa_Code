"""Local committed context. Prepare explicitly, never during a tool call."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time

from experimental.local_storage import check_path
from nexa_code.config import load_config
from nexa_code.index import identity
from nexa_code.repository import Revision, blob_matches
from nexa_code.workspace import workspace_revision

VERSION = 2
MAX_SIZE = 256 * 1024


def key(rev):
    return sha256(repr((VERSION, identity(rev))).encode()).hexdigest()


def location(root, rev):
    return check_path(Path(root) / (key(rev) + ".sqlite"), output=True)


def tokens(text):
    return list(dict.fromkeys(re.findall(r"[^\W_]{2,}", text.casefold())))[:256]


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate receipt field")
    return result


def observation(path, text):
    """Keep observations explicitly tied to the producer's declared scope."""
    d = json.loads(text, object_pairs_hook=unique)
    if not isinstance(d, dict):
        raise ValueError("Expected receipt object")
    schema = d.get("schema")
    if schema == "nexacfd-runtime-preflight-receipt/v1":
        limits = d.get("limitations")
        if (
            not isinstance(limits, list)
            or not limits
            or not all(isinstance(v, str) and v.strip() for v in limits)
        ):
            raise ValueError("Missing preflight limits")
        data = dict(kind="runtime_preflight", status=d.get("status"), limits=limits)
    elif path.endswith("/gate_summary.json") and "stop_decision" in d:
        stop = d["stop_decision"]
        if (
            not isinstance(stop, dict)
            or type(stop.get("should_stop")) is not bool
            or not isinstance(stop.get("reason"), str)
        ):
            raise ValueError("Invalid decision")
        data = dict(
            kind="campaign_decision",
            status="stop" if stop["should_stop"] else "continue",
            reason=stop["reason"],
            generation=d.get("generation"),
        )
    elif schema == "nexa.observation.v1":
        data = {
            k: d.get(k)
            for k in (
                "subject",
                "backend",
                "run",
                "attempt",
                "check",
                "status",
                "tested_sha",
                "synthetic",
            )
        }
        if (
            not all(
                isinstance(data[k], str) and 0 < len(data[k].strip()) <= 160
                for k in ("subject", "backend", "run", "attempt", "check")
            )
            or type(data["synthetic"]) is not bool
            or not isinstance(data["tested_sha"], str)
            or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", data["tested_sha"])
        ):
            raise ValueError("Invalid observation")
        data["kind"] = "observation"
    else:
        raise ValueError("Unsupported evidence record")
    if data["kind"] != "campaign_decision" and data["status"] not in (
        "passed",
        "failed",
        "interrupted",
        "unknown",
    ):
        raise ValueError("Invalid observation status")
    data.setdefault("tested_sha", None)
    return data


def records(path, raw):
    text = raw.decode("utf-8")
    if path.endswith(".json"):
        item = observation(path, text)
        yield "evidence", 1, len(text.splitlines()), item
        return
    if not path.endswith(".md"):
        raise ValueError("Select Markdown or supported JSON records")
    lines = text.splitlines()
    history = any(
        part in {"history", "archive", "archives"} for part in Path(path.lower()).parts
    )
    status = "historical" if history else "unknown"
    if not history:
        for line in lines[:6]:
            match = re.match(
                r"^(?:status:\s*)?(accepted|proposed|superseded|deprecated)\b",
                line.strip(),
                re.I,
            )
            if match:
                status = match[1].lower()
                if status in {"deprecated", "superseded"}:
                    break
    heading = ""
    for i, line in enumerate(lines):
        if line.startswith("#"):
            heading = line.lstrip("# ").strip()[:120]
        if not line.strip() or line.startswith("#"):
            continue
        yield "recall", i + 1, i + 1, dict(status=status, heading=heading, quote=line)


def alias_terms(rev, entries, manifest):
    """Approved offline vocabulary hints may route to a line, never supply its text."""
    if manifest is None:
        return {}
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"snapshot", "hints"}
        or manifest["snapshot"] != key(rev)
    ):
        raise ValueError("Wrong alias snapshot")
    hints = manifest["hints"]
    if not isinstance(hints, list) or len(hints) > 1024:
        raise ValueError("Invalid alias list")
    resolved = {}
    for hint in hints:
        if not isinstance(hint, dict) or set(hint) != {"path", "blob", "line", "alias"}:
            raise ValueError("Invalid hint fields")
        p, number, alias = hint["path"], hint["line"], hint["alias"]
        if (
            not isinstance(p, str)
            or not p.endswith(".md")
            or p not in entries
            or hint["blob"] != entries[p].oid
            or type(number) is not int
            or number < 1
            or not isinstance(alias, str)
            or not 0 < len(alias) <= 96
            or not tokens(alias)
        ):
            raise ValueError("Invalid alias source")
        resolved.setdefault((p, number), set()).update(tokens(alias))
    return {site: " ".join(sorted(words)) for site, words in sorted(resolved.items())}


def prepare(root, rev, paths, *, aliases=None):
    paths = sorted(set(paths))
    if (
        not paths
        or len(paths) > 2000
        or any(
            Path(p).is_absolute()
            or ".." in Path(p).parts
            or not p.endswith((".md", ".json"))
            for p in paths
        )
    ):
        raise ValueError("Provide explicit committed document paths")
    entries = {e.path: e for e in rev.entries(*paths)}
    if set(entries) != set(paths) or any(e.size > MAX_SIZE for e in entries.values()):
        raise ValueError("Unapproved, absent or oversized input")
    if sum(e.size for e in entries.values()) > 32 * 1024 * 1024:
        raise ValueError("Context input exceeds 32 MiB")
    dest = location(root, rev)
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    hints = alias_terms(rev, entries, aliases)
    stamp = (key(rev), [(p, entries[p].oid) for p in paths])
    generation = sha256(repr((stamp, hints) if hints else stamp).encode()).hexdigest()
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "context.sqlite"
        with closing(sqlite3.connect(stage)) as db, db, rev.reader() as read:
            db.execute("CREATE TABLE meta(snapshot,generation)")
            db.execute("INSERT INTO meta VALUES(?,?)", (key(rev), generation))
            db.execute(
                "CREATE VIRTUAL TABLE docs USING fts5(terms,source,kind UNINDEXED,path UNINDEXED,blob UNINDEXED,lo UNINDEXED,hi UNINDEXED,status UNINDEXED,backend UNINDEXED)"
            )
            for path in paths:
                entry = entries[path]
                raw = read(entry)
                if not blob_matches(entry, raw):
                    raise ValueError("Invalid blob")
                for kind, lo, hi, item in records(path, raw):
                    words = " ".join(tokens(" ".join(map(str, item.values()))))
                    extra = hints.pop((path, lo), "")
                    db.execute(
                        "INSERT INTO docs VALUES(?,?,?,?,?,?,?,?,?)",
                        (
                            words,
                            " ".join(tokens(path)) + (" " + extra if extra else ""),
                            kind,
                            path,
                            entry.oid,
                            lo,
                            hi,
                            "historical"
                            if {"history", "archive", "archives"}.intersection(
                                Path(path.lower()).parts
                            )
                            else item["status"],
                            item.get("backend"),
                        ),
                    )
            if hints:
                raise ValueError("Unresolved alias source line")
        stage.chmod(0o600)
        os.replace(stage, dest)
    return generation


def lookup(root, rev, scope, kinds, args, deadline):
    """Search prepared terms, then verify each returned record against Git."""
    path = location(root, rev)
    terms = [
        t
        for t in tokens(args["topic"])
        if t
        not in {
            "the",
            "and",
            "what",
            "is",
            "in",
            "does",
            "how",
            "why",
            "for",
            "of",
            "from",
            "to",
            "on",
            "are",
            "it",
            "with",
            "when",
            "which",
        }
    ][:16]
    if time.monotonic() >= deadline:
        raise TimeoutError
    if not terms or not path.is_file():
        raise ValueError("Missing topic or projection")
    query = " OR ".join('"' + t + '"' for t in terms)
    selected = []
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0)
    ) as db:
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 500)
        snapshot, generation = db.execute("SELECT * FROM meta").fetchone()
        if snapshot != key(rev):
            raise ValueError("Invalid projection")
        for kind in kinds:
            backend = args.get("backend") if kind == "evidence" else None
            prefix = scope + "/" if scope else ""
            rows = db.execute(
                """SELECT path,blob,lo,hi,terms,source FROM docs WHERE docs MATCH ?
                AND kind=? AND substr(path,1,length(?))=?
                AND (? OR status NOT IN ('historical','superseded','deprecated'))
                AND (? IS NULL OR backend=?)
                ORDER BY bm25(docs, 4.0, 0.35),path,lo LIMIT ?""",
                (
                    query,
                    kind,
                    prefix,
                    prefix,
                    kind == "recall" and args.get("history", False),
                    backend,
                    backend,
                    24,
                ),
            )
            # Do not let an incidental single word crowd out a precise match.
            # Retain weaker matches when the caller has only a vague lead.
            hits = []
            for p, oid, lo, hi, body, source in rows:
                covered = len(set(terms).intersection((body + " " + source).split()))
                hits.append((covered, (kind, p, oid, lo, hi)))
            strongest = max((score for score, _ in hits), default=0)
            threshold = max(1, (strongest + 1) // 2)
            candidates = [row for score, row in hits if score >= threshold]
            selected.extend(candidates[: args.get("limit", 2) + 1])
    result = {k: [] for k in kinds}
    if selected:
        if time.monotonic() >= deadline:
            raise TimeoutError
        paths = sorted({row[1] for row in selected})
        entries = {e.path: e for e in rev.entries(*paths)}
        cache = {}
        with rev.reader() as read:
            for kind, p, oid, lo, hi in selected:
                if time.monotonic() >= deadline:
                    raise TimeoutError
                e = entries.get(p)
                if (
                    not e
                    or e.oid != oid
                    or e.size > MAX_SIZE
                    or (scope and not p.startswith(scope + "/"))
                ):
                    raise ValueError("Invalid reference")
                if p not in cache:
                    raw = read(e)
                    if not blob_matches(e, raw):
                        raise ValueError("Invalid source")
                    cache[p] = {(k, a, b): item for k, a, b, item in records(p, raw)}
                item = cache[p][kind, lo, hi]
                if kind == "evidence":
                    item = dict(
                        item,
                        revision_match=item["tested_sha"] == rev.sha
                        if item["tested_sha"]
                        else None,
                    )
                result[kind].append(dict(path=p, blob=oid, lines=[lo, hi], **item))
    return generation, result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("root", "workspace", "repo"):
        parser.add_argument("--" + option, required=True)
    parser.add_argument("--sha")
    parser.add_argument("--aliases", type=Path)
    parser.add_argument("paths", nargs="+")
    args = parser.parse_args()
    cfg = load_config()
    repo, head = workspace_revision(cfg, args.repo, args.workspace)
    rev = (
        Revision(cfg, repo, args.sha or head)
        if args.sha or head
        else Revision.at_head(cfg, repo)
    )
    aliases = None
    if args.aliases:
        source = check_path(args.aliases)
        if not source.is_file() or source.stat().st_size > MAX_SIZE:
            raise ValueError("Invalid alias manifest")
        aliases = json.loads(source.read_bytes(), object_pairs_hook=unique)
    print(rev.sha, key(rev), prepare(args.root, rev, args.paths, aliases=aliases))
