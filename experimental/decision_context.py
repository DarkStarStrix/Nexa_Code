"""Build a single decision from opened, pinned source. No model or network."""

from dataclasses import dataclass
import json
import re

from nexa_code.repository import valid_scope
from .contract_search import lookup, needs_contract, valid_path
from .decision_answer import FORMAT, normalize
from .source_refs import SourceRefs


@dataclass(frozen=True)
class DecisionContext:
    payload: str
    refs: SourceRefs
    blank: frozenset
    contract: str
    added: tuple
    continuation: str

    @property
    def prompt(self):
        return FORMAT + "\n" + self.payload

    def required_facts(self):
        """Plan and answer once from this same opened evidence."""
        from .required_facts import RequiredFacts

        return RequiredFacts(self)

    def decision_proof(self):
        """Plan proof for all required outcomes before writing the answer."""
        from .decision_proof import DecisionProof

        return DecisionProof(self)

    def checked_decision(self):
        """Separate counterexamples from the proof of each requested result."""
        from .checked_decision import CheckedDecision

        return CheckedDecision(self)

    def inline_filter(self):
        """Review relevance before stating facts on the same checked packet."""
        from .filter import InlineFilter

        return InlineFilter(self)

    def filter(self, raw, *, follow_up=None):
        """Prepare optional citation review of a checked decision."""
        from .filter import Filter

        return Filter.prepare(self, raw, follow_up=follow_up)

    def submit(self, raw):
        decision, audit = normalize(self.refs, raw)
        # Validate each original proof, even if an overlapping block contains text.
        for _, links in audit["links"]:
            for _, label in links:
                path, first, last = self.refs.resolve(label)
                if all((path, i) in self.blank for i in range(first, last + 1)):
                    raise ValueError("Blank proof")
        return decision, audit


def _merge(lines, rows, scope):
    for path, a, b, raw in rows:
        if (
            not valid_path(path)
            or (scope and not path.startswith(scope + "/"))
            or type(a) is not int
            or type(b) is not int
            or a < 1
            or not isinstance(raw, str)
            or raw.count("\n") != b - a
        ):
            raise ValueError("Invalid or out-of-scope source")
        for n, line in enumerate(raw.split("\n"), a):
            if lines.setdefault((path, n), line) != line:
                raise ValueError("Conflicting lines at the same pin")


def _runs(lines):
    # Preserve file order. Never bridge a gap even if a single line is missing.
    files = {}
    for path, n in lines:
        files.setdefault(path, []).append(n)
    for path, numbers in files.items():
        first = last = 0
        block = []
        for n in sorted(numbers):
            if block and n != last + 1:
                yield [path, first, last, "\n".join(block)]
                block = []
            if not block:
                first = n
            last = n
            block.append(lines[path, n])
        yield [path, first, last, "\n".join(block)]


def _pack(meta, lines, budget):
    refs = SourceRefs()
    rows = list(refs.mark(_runs(lines)))
    value = json.dumps(
        dict(**meta, source=rows), ensure_ascii=False, separators=(",", ":")
    )
    left = budget - len(value.encode()) - len(',"left":"00000"')
    if left < 0:
        return None
    for row in rows:
        refs.accept(row)
    return value[:-1] + ',"left":"%05d"}' % left, refs


def prepare(
    question,
    rows,
    *,
    repo,
    root,
    sha,
    scope="",
    git="git",
    max_bytes=16384,
    opened_only=False,
):
    """Consume verified opened rows from one investigation, never menu previews.

    The byte limit covers the complete UTF-8 evidence payload. Caller retains
    the navigation ledger separately. Only contract and flow requests open Git.
    """
    valid_scope(scope)
    if (
        not isinstance(question, str)
        or not question.strip()
        or len(question) > 4096
        or not isinstance(repo, str)
        or not repo.strip()
        or not isinstance(sha, str)
        or not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", sha)
        or type(max_bytes) is not int
        or not 1 <= max_bytes <= (65536 if opened_only is True else 16384)
    ):
        raise ValueError("Invalid decision request")
    meta = dict(question=question, repo=repo, sha=sha)
    if scope:
        meta["scope"] = scope
    lines = {}
    _merge(lines, rows, scope)
    packet = _pack(meta, lines, max_bytes)
    if packet is None:
        raise ValueError("Opened evidence exceeds decision budget")
    added = []
    state = "not_requested"
    if not opened_only and needs_contract(question):
        leads = lookup(
            question, git=git, root=root, sha=sha, scope=scope, visible=lines, limit=1
        )
        state = "no_unread_match" if not leads else "no_room"
        for row in leads:
            trial = lines.copy()
            _merge(trial, [row], scope)
            packed = _pack(meta, trial, max_bytes)
            if packed and len(trial) > len(lines):
                state = "supplemented"
                lines, packet = trial, packed
                added.append(row[:3])
    continuation = "not_requested"
    if not opened_only and re.search(
        r"\b(trace|follow|through|flow|downstream|propagates?|end.to.end)\b",
        question,
        re.I,
    ):
        from .source_completion import lookup as complete

        extra = complete(
            question,
            _runs(lines),
            git=git,
            root=root,
            sha=sha,
            scope=scope,
            allow_leads=True,
        )
        continuation = "no_match"
        if extra:
            trial = lines.copy()
            _merge(trial, extra, scope)
            if len(extra) > 1:
                meta["unverified_binding"] = dict(
                    candidate=extra[-1][:3],
                    note="The package has dynamic exports. Treat this definition as a lead. Runtime binding is unverified.",
                )
            packed = _pack(meta, trial, max_bytes)
            continuation = "no_room"
            if packed and len(trial) > len(lines):
                lines, packet = trial, packed
                added.extend(row[:3] for row in extra)
                continuation = "lead" if len(extra) > 1 else "supplemented"
    blank = frozenset(k for k, v in lines.items() if not v.strip())
    return DecisionContext(*packet, blank, state, tuple(added), continuation)
