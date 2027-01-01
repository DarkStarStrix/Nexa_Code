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

from experimental.local_storage import check_path, local_db
from nexa_code.config import load_config
from nexa_code.index import identity
from nexa_code.repository import Revision, blob_matches
from nexa_code.workspace import workspace_revision

from .collection import INACTIVE, ownership
from .markdown import labels, passages

VERSION = 4
SLUG = 2
MAX_SIZE = 256 * 1024


def key(rev):
    return sha256(repr((VERSION, identity(rev))).encode()).hexdigest()


def location(root, rev):
    path = Path(root) / (key(rev) + ".sqlite")
    check_path(path, output=True)
    return local_db(path.absolute())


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


def document_status(path, lines):
    history = any(
        part in {"history", "archive", "archives"} for part in Path(path.lower()).parts
    )
    status = "historical" if history else "unknown"
    if not history:
        for line in lines[:6]:
            match = re.match(
                r"^(?:status:\s*)?(accepted|proposed|superseded|deprecated|archived|retired|historical)\b",
                line.strip().lstrip("-* ").replace("**", ""),
                re.I,
            )
            if match:
                status = match[1].lower()
                if status in INACTIVE:
                    break
    return status


def records(path, text, lines):
    if path.endswith(".json"):
        item = observation(path, text)
        yield "evidence", 1, len(lines), item, (), 1
        return
    status = document_status(path, lines)
    for lo, hi, stack in passages(lines):
        numbers = tuple(n for _, n in stack)
        heading = labels(lines, numbers[-1:])[0] if numbers else ""
        for n in range(lo, hi + 1):
            item = dict(status=status, heading=heading, quote=lines[n - 1])
            yield "recall", lo, hi, item, numbers, n


def search_passages(lines, lo, hi, numbers, seen, path):
    """Index wrapped text once and anchor each heading at its first body span."""
    if hi > lo:
        yield False, " ".join(lines[lo - 1 : hi])
    if (
        not numbers
        or numbers[-1] in seen
        or re.match(r"^(?:status:|accepted$|proposed$|[!|]|\[)", lines[lo - 1], re.I)
    ):
        return
    for index, title in zip(numbers, labels(lines, numbers)):
        if index not in seen:
            if not seen:
                # A document slug can preserve terminology omitted in its title.
                slug = [w for w in tokens(Path(path).stem) if not w.isdigit()]
                if len(slug) >= 3:
                    yield SLUG, " ".join(slug)
            seen.add(index)
            yield True, title


def alias_terms(rev, entries, manifest, generation):
    """Approved offline vocabulary hints may route to a line, never supply its text."""
    if manifest is None:
        return {}
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"snapshot", "generation", "hints"}
        or manifest["generation"] != generation
        or manifest["snapshot"] != key(rev)
    ):
        raise ValueError("Wrong alias snapshot")
    hints = manifest["hints"]
    if not isinstance(hints, list) or len(hints) > 1024:
        raise ValueError("Invalid alias list")
    resolved = {}
    targets = {}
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
        phrase = tuple(sorted(tokens(alias)))
        if targets.setdefault(phrase, (p, number)) != (p, number):
            raise ValueError("Ambiguous alias")
        resolved.setdefault((p, number), set()).update(tokens(alias))
    return {site: " ".join(sorted(words)) for site, words in sorted(resolved.items())}


def prepare_manifest(root, rev, source, *, aliases=None):
    """Expand a pinned collection without silently dropping previous inputs."""
    source = check_path(source)
    if not source.is_file() or source.stat().st_size > MAX_SIZE:
        raise ValueError("Invalid collection manifest")
    data = json.loads(source.read_bytes(), object_pairs_hook=unique)
    if (
        not isinstance(data, dict)
        or set(data) - {"registry", "history"}
        != {"repo", "sha", "documents", "receipts"}
        or data["repo"] != rev.repo
        or data["sha"] != rev.sha
    ):
        raise ValueError("Collection must match the repository and commit")
    for field, suffix in (("documents", ".md"), ("receipts", ".json")):
        paths = data[field]
        if (
            not isinstance(paths, list)
            or any(not isinstance(p, str) or not p.endswith(suffix) for p in paths)
            or len(set(paths)) != len(paths)
        ):
            raise ValueError(f"Invalid collection {field}")
    if not data["documents"]:
        raise ValueError("No shared documents")
    paths = data["documents"] + data["receipts"]
    dest = location(root, rev)
    if dest.exists():
        with closing(
            sqlite3.connect(dest.as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as db:
            previous = {row[0] for row in db.execute("SELECT DISTINCT path FROM docs")}
        if not previous.issubset(paths):
            raise ValueError("Collection would remove indexed documents or receipts")
    return prepare(
        root,
        rev,
        paths,
        aliases=aliases,
        registry=data.get("registry"),
        history=data.get("history", {}),
    )


def prepare(root, rev, paths, *, aliases=None, registry=None, history=None):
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
    policy = ownership(rev, paths, registry, {} if history is None else history)
    stamp = (key(rev), [(p, entries[p].oid) for p in paths], policy)
    hints = alias_terms(rev, entries, aliases, sha256(repr(stamp).encode()).hexdigest())
    generation = sha256(repr((stamp, hints) if hints else stamp).encode()).hexdigest()
    if dest.is_file():
        try:
            with closing(
                sqlite3.connect(dest.as_uri() + "?mode=ro&immutable=1", uri=True)
            ) as prior:
                if prior.execute("SELECT snapshot,generation FROM meta").fetchone() == (
                    key(rev),
                    generation,
                ):
                    prior.execute("SELECT path FROM provenance LIMIT 1").fetchone()
                    prior.execute("SELECT path FROM docs LIMIT 1").fetchone()
                    return generation
        except sqlite3.DatabaseError:
            # Rebuild unreadable derived state through the same atomic publish.
            pass
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "context.sqlite"
        with closing(sqlite3.connect(stage)) as db, db, rev.reader() as read:
            db.execute("CREATE TABLE provenance(path TEXT PRIMARY KEY,status,project)")
            db.execute("CREATE TABLE meta(snapshot,generation)")
            db.execute("INSERT INTO meta VALUES(?,?)", (key(rev), generation))
            db.execute(
                "CREATE VIRTUAL TABLE docs USING fts5(terms,source,kind UNINDEXED,path UNINDEXED,blob UNINDEXED,lo UNINDEXED,hi UNINDEXED,headings UNINDEXED,status UNINDEXED,backend UNINDEXED, project UNINDEXED)"
            )
            db.execute(
                "CREATE VIRTUAL TABLE passages USING fts5(words, is_title UNINDEXED, path UNINDEXED, blob UNINDEXED, lo UNINDEXED, hi UNINDEXED, headings UNINDEXED, status UNINDEXED, project UNINDEXED)"
            )
            for path in paths:
                entry = entries[path]
                raw = read(entry)
                if not blob_matches(entry, raw):
                    raise ValueError("Invalid blob")
                project, restriction = policy.get(path, ("", ""))
                seen = set()
                text = raw.decode("utf-8")
                lines = text.splitlines()
                if path in policy:
                    db.execute(
                        "INSERT INTO provenance VALUES(?,?,?)",
                        (path, restriction or document_status(path, lines), project),
                    )
                for kind, lo, hi, item, numbers, n in records(path, text, lines):
                    if restriction:
                        item["status"] = restriction
                    headings = ",".join(map(str, numbers))
                    if kind == "recall" and n == lo:
                        for title, words in search_passages(
                            lines, lo, hi, numbers, seen, path
                        ):
                            db.execute(
                                "INSERT INTO passages VALUES(?,?,?,?,?,?,?,?,?)",
                                (
                                    " ".join(tokens(words)),
                                    title,
                                    path,
                                    entry.oid,
                                    lo,
                                    hi,
                                    headings,
                                    item["status"],
                                    project,
                                ),
                            )
                    if kind == "recall" and re.match(
                        r"^[-* ]*date\**:", item["quote"], re.I
                    ):
                        # A bare date should match a date lookup, not every term in its heading.
                        item["heading"] = ""
                    words = " ".join(tokens(" ".join(map(str, item.values()))))
                    extra = hints.pop((path, n), "")
                    db.execute(
                        "INSERT INTO docs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            words,
                            " ".join(tokens(path)) + (" " + extra if extra else ""),
                            kind,
                            path,
                            entry.oid,
                            lo,
                            hi,
                            headings,
                            "historical"
                            if {"history", "archive", "archives"}.intersection(
                                Path(path.lower()).parts
                            )
                            else item["status"],
                            item.get("backend"),
                            project,
                        ),
                    )
            if hints:
                raise ValueError("Unresolved alias source line")
        stage.chmod(0o600)
        os.replace(stage, dest)
    return generation


def topic_terms(topic):
    ignored = set(
        "the and what is in does how why for of from to on are it with when which".split()
    )
    return [word for word in tokens(topic) if word not in ignored][:16]


def passage_match(db, terms, prefix, history, strongest, project=""):
    """Prefer unique heading matches or stronger support across wrapped lines."""
    if len(terms) < 3:
        return None
    query = " OR ".join(f'"{term}"' for term in sorted(terms))
    rows = db.execute(
        """SELECT words,is_title,path,blob,lo,hi,headings FROM passages
        WHERE passages MATCH ? AND substr(path,1,length(?))=?
        AND project IN ('',?) AND (? OR status NOT IN ('historical','superseded','deprecated','retired','archived','report'))
        ORDER BY rank,path,lo LIMIT 32""",
        (query, prefix, prefix, project, history),
    )
    matches = []
    for title, is_title, *row in rows:
        words = title.split()
        if not words:
            continue
        count = len(terms.intersection(words))
        if not is_title:
            if count >= max(4, strongest + 1) and count >= 0.5 * len(terms):
                matches.append(((count, 0), ("recall", *row)))
        elif is_title == SLUG:
            if count == len(words) and 5 * count >= 3 * len(terms):
                matches.append(((count, 0.5), ("recall", *row)))
        elif count >= 3 and count >= 0.6 * len(words) and count >= 0.5 * len(terms):
            matches.append(((count, count / len(words)), ("recall", *row)))
    if matches:
        best = max(score for score, _ in matches)
        leaders = [row for score, row in matches if score == best]
        if len({row[1] for row in leaders}) == 1:
            return leaders[0], best[1] > 0
    return None


def lookup(root, rev, scope, kinds, args, deadline):
    """Search prepared terms, then verify each returned record against Git."""
    path = location(root, rev)
    terms = topic_terms(args["topic"])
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
        project = args.get("project", "")
        if (
            project
            and not db.execute(
                "SELECT 1 FROM provenance WHERE project=? LIMIT 1", (project,)
            ).fetchone()
        ):
            raise ValueError("Unknown project")
        for kind in kinds:
            backend = args.get("backend") if kind == "evidence" else None
            prefix = scope + "/" if scope else ""
            rows = db.execute(
                """SELECT path,blob,lo,hi,headings,terms,source FROM docs WHERE docs MATCH ?
                AND kind=? AND substr(path,1,length(?))=?
                AND project IN ('',?) AND (? OR status NOT IN ('historical','superseded','deprecated','retired','archived','report'))
                AND (? IS NULL OR backend=?)
                ORDER BY bm25(docs, 4.0, 0.35),path,lo LIMIT ?""",
                (
                    query,
                    kind,
                    prefix,
                    prefix,
                    project,
                    kind == "recall" and args.get("history", False),
                    backend,
                    backend,
                    24,
                ),
            )
            # Do not let an incidental single word crowd out a precise match.
            # Retain weaker matches when the caller has only a vague lead.
            hits = []
            meaningful = set(terms) - {
                "an",
                "can",
                "after",
                "should",
                "before",
                "do",
                "must",
            }
            line_support = 0
            for p, oid, lo, hi, headings, body, source in rows:
                line_support = max(
                    line_support, len(meaningful.intersection(body.split()))
                )
                covered = len(set(terms).intersection((body + " " + source).split()))
                hits.append((covered, (kind, p, oid, lo, hi, headings)))
            strongest = max((score for score, _ in hits), default=0)
            threshold = max(1, (strongest + 1) // 2)
            candidates = [row for score, row in hits if score >= threshold]
            candidates = list(dict.fromkeys(candidates))
            if kind == "recall":
                match = passage_match(
                    db,
                    meaningful,
                    prefix,
                    args.get("history", False),
                    line_support,
                    project,
                )
                if match:
                    lead, is_title = match
                    if is_title and candidates and candidates[0][1] == lead[1]:
                        lead = candidates[0]
                    elif is_title:
                        # An exact heading can also match every metadata row under
                        # it. Prefer a relevant paragraph to dates or index links.
                        lead = next(
                            (
                                r
                                for r in candidates
                                if r[1] == lead[1]
                                and r[4] > r[3]
                                and r[5].split(",")[0] == lead[5].split(",")[0]
                            ),
                            lead,
                        )
                    candidates = [lead] + [r for r in candidates if r != lead]
            selected.extend(candidates[: args.get("limit", 2) + 1])
        provenance = {
            p: db.execute(
                "SELECT status,project FROM provenance WHERE path=?", (p,)
            ).fetchone()
            for p in {row[1] for row in selected if row[0] == "recall"}
        }
    result = {k: [] for k in kinds}
    if selected:
        if time.monotonic() >= deadline:
            raise TimeoutError
        paths = sorted({row[1] for row in selected})
        entries = {e.path: e for e in rev.entries(*paths)}
        cache = {}
        with rev.reader() as read:
            for kind, p, oid, lo, hi, headings in selected:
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
                    text = raw.decode("utf-8")
                    cache[p] = (text, text.splitlines())
                text, lines = cache[p]
                if not 1 <= lo <= hi <= len(lines):
                    raise ValueError("Invalid passage")
                if kind == "recall":
                    status, owner = provenance[p]
                    if owner and owner != project:
                        raise ValueError("Excluded project")
                    if (
                        status in INACTIVE or document_status(p, lines) in INACTIVE
                    ) and not args.get("history"):
                        raise ValueError("Excluded guidance")
                    numbers = [int(n) for n in headings.split(",") if n]
                    if any(not 1 <= n < lo for n in numbers):
                        raise ValueError("Invalid heading")
                    item = dict(
                        status=status,
                        **({"project": owner} if owner else {}),
                        heading=" / ".join(labels(lines, numbers)),
                        quote="\n".join(lines[lo - 1 : hi]),
                    )
                else:
                    item = observation(p, text)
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
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args()
    if bool(args.paths) == bool(args.manifest):
        parser.error("Provide either explicit paths or --manifest")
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
    generation = (
        prepare_manifest(args.root, rev, args.manifest, aliases=aliases)
        if args.manifest
        else prepare(args.root, rev, args.paths, aliases=aliases)
    )
    print(rev.sha, key(rev), generation)
