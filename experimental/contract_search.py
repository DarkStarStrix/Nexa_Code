"""Bounded, local Git leads for written rules. No worktree or recall index reads."""

from heapq import nsmallest
from pathlib import Path
import re
from shutil import which

from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.repository import Revision, blob_matches, valid_scope
from .evaluation_policy import ARCHIVES, HARNESS
from .navigator.collection import INACTIVE
from .navigator.context_index import MAX_SIZE, document_status, tokens, topic_terms
from .navigator.markdown import passages

_REQUEST = re.compile(
    r"\b(readme|spec|rules?|exceptions?|requirements?|requires?|required|must|"
    r"should|permitted|allowed|guarantees?|promises?|intended)\b",
    re.I,
)
_CONDITION = re.compile(
    r"\b(if|unless|except|only|until|before|after|between|during|once|while|"
    r"already|prior|otherwise|never|instead|without|late|earlier|later|when)\b",
    re.I,
)
_EXCLUDED = (
    ARCHIVES
    | INACTIVE
    | {
        "private",
        "archives",
        "projects",
        "reports",
        "keys",
        "answers",
        "scorecard",
        "research",
    }
)


_INTENT = re.compile(
    r"\b(docs?|documentation|documented|guide|contracts?|polic(?:y|ies)|"
    r"specification|manual|invariants?|readme|spec|rules?(?! out)|exceptions?|"
    r"requirements?|guarantees?|promises?|lifecycle|state[ -]machine)\b"
    r"|(?<!\.)\barchitecture\b",
    re.I,
)


def needs_contract(question):
    return bool(_INTENT.search(question))


def valid_path(path):
    return (
        isinstance(path, str)
        and path.isprintable()
        and ":" not in path
        and all(part and not part.startswith(".") for part in path.split("/"))
    )


def _approved(path):
    parts = path.casefold().split("/")
    return (
        path.endswith(".md")
        and valid_path(path)
        and (parts[-1] == "readme.md" or path.split("/")[-1] not in HARNESS)
        and len(path.encode()) <= 512
        and not _EXCLUDED.intersection(re.split(r"[/._ -]", path.casefold()))
        and not re.search(r"\banswer[_. -]?key", path, re.I)
        and (
            "docs" in parts[:-1]
            or parts[-1] in {"readme.md", "contract.md", "architecture.md"}
        )
    )


def _terms(text):
    return {
        w.removesuffix("s").removesuffix("ship") if len(w) > 4 else w
        for w in tokens(text)
    }


def _documents(rev, scope, terms):
    # Inventory names only. Check mode and size at the same pin before reading.
    args = ["--", scope] if scope else []
    names = rev.git(
        "--literal-pathspecs", "ls-tree", "-rz", "--name-only", rev.sha, *args
    )
    paths = (name.decode("utf-8", "surrogateescape") for name in names.split(b"\0"))
    chosen = nsmallest(
        48,
        (p for p in paths if _approved(p) and (not scope or p.startswith(scope + "/"))),
        key=lambda p: (-len(_terms(p) & terms), p.count("/"), p),
    )
    if not chosen:
        return
    entries = dict(rev.tree_entries(rev.sha, *chosen, exact=True))
    left = 512 * 1024
    with rev.reader() as read:
        for path in chosen:
            entry = entries.get(path)
            if entry is None or entry.size > left:
                continue
            raw = read(entry)
            left -= entry.size
            if not blob_matches(entry, raw):
                raise OSError("Contract blob mismatch")
            try:
                lines = raw.decode().split("\n")
            except UnicodeDecodeError:
                continue
            if b"\0" not in raw and document_status(path, lines) not in INACTIVE | {
                "proposed"
            }:
                yield path, lines


def _matches(lines, terms, *, supplement=False):
    headings = {}
    for first, last, stack in passages(lines):
        if last - first >= 12:
            continue
        body = "\n".join(lines[first - 1 : last])
        if len(body.encode()) > 1024:
            continue
        hits = terms & _terms(body)
        if not hits:
            continue
        context = set()
        for _, n in stack:
            if n not in headings:
                headings[n] = terms & _terms(lines[n - 1])
            context.update(headings[n])
        if len(hits | context) < min(3 if supplement else 2, len(terms)):
            continue
        # A rule or exception can use fewer of the question's words than an overview.
        score = 3 * len(hits) + min(2, len(context - hits))
        score += 5 * bool(_CONDITION.search(body)) + 2 * bool(_REQUEST.search(body))
        # A matching field name is stronger evidence than a passing mention.
        label, sep, _ = body.partition(":")
        field = sep and re.fullmatch(r"[\w *#-]{1,40}", label) and _terms(label) & terms
        if field:
            score += 6
        condition = any(_CONDITION.fullmatch(w) for w in hits)
        if body.startswith("|") and condition:
            score += 4
        # When prose is already visible, another topic match costs context
        # without necessarily resolving the missing condition.
        if supplement and not (
            field
            or condition
            and len(hits) >= 3
            and (
                body.startswith("|")
                or re.search(r"\b(must|only|unless|except|never)\b", body, re.I)
            )
        ):
            continue
        yield score, first, last, body


def lookup(question, *, git, root, sha, scope="", limit=2, visible=()):
    """Return short candidate passages with inclusive, exact Git coordinates."""
    valid_scope(scope)
    if scope and (
        not valid_path(scope) or _EXCLUDED.intersection(scope.casefold().split("/"))
    ):
        raise ValueError("Invalid contract scope")
    if type(limit) is not int or not 1 <= limit <= 4:
        raise ValueError("Invalid contract limit")
    if not isinstance(question, str) or not 0 < len(question) <= 4096:
        raise ValueError("Invalid contract question")
    cfg = CodeConfig(
        sources=[RegistrySource("local", Path(root))], max_file_bytes=MAX_SIZE
    )
    rev = Revision(cfg, "local", sha)
    if which(str(git)) != which(rev.executable):
        raise ValueError("Git executable differs from the active pin")
    words = [
        w
        for w in topic_terms(question)
        if not _REQUEST.fullmatch(w)
        and w
        not in {
            "an",
            "if",
            "or",
            "can",
            "do",
            "be",
            "may",
            "at",
            "as",
            "by",
            "but",
            "that",
            "another",
            "same",
            "reconcile",
            "trace",
            "compare",
        }
    ]
    terms = _terms(" ".join(words))
    if not terms:
        return []
    # Prefer one new rule per document over multiple hits in the same overview.
    seen = set(visible)
    supplement = any(path.endswith(".md") for path, _ in seen)
    ranked = []
    for path, lines in _documents(rev, scope, terms):
        matches = (
            (-score, path, a, b, body)
            for score, a, b, body in _matches(lines, terms, supplement=supplement)
            if any((path, n) not in seen for n in range(a, b + 1))
        )
        for rank, (score, p, a, b, body) in enumerate(nsmallest(limit, matches)):
            ranked.append((rank, score, p, a, b, body))
    return [[p, a, b, body] for _, _, p, a, b, body in nsmallest(limit, ranked)]
