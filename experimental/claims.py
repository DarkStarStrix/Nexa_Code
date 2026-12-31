"""Build a decision from explicit claims and already visible source labels.

Labels come from the investigation's SourceRefs. The caller judges relevance.
This module checks the map and never fetches source or infers semantic proof.
"""

from dataclasses import dataclass, field

from .source_refs import SourceRefs


CLAIM_FORMAT = """Write only the facts needed to answer the question. Each fact must be a complete sentence that will appear verbatim in the answer. State the decisive result, then any essential links, in reading order. Follow values through actual bindings to the last relevant effect. Preserve identities, conditions and exceptions that change the outcome. For a requested regression include the stimulus, invocation and assertion. For a requested contract distinguish the written rule from its implementation. Do not claim a test ran.
Give each fact its own proof, a list of [source label, specific contribution] pairs. Use the shortest complete statement or contiguous block proving each link. Reuse a label if one statement proves multiple facts. Do not cite every check you performed. Omit setup, examples, adjacent behavior and helper internals unless essential to the question. Put missing requested facts in gaps. Never invent source.
Return JSON with this shape: {"claims":[{"fact":"...","proof":[["A3-A5","..."]]}],"gaps":[]}."""

REVIEW_FORMAT = """Finally review every distinct proof label once. Ask what requested fact or essential binding would lose support if that range disappeared. Keep the range only if you can name that loss. Drop background and verification-only references. Never remove the only proof of a fact. If the entire fact is incidental, omit it before reviewing. Check the question again for missing identities, terminal effects and failure behavior. Include an additional "review" array of [label,"keep" or "drop",specific reason] entries in your JSON, one for every distinct proposed label."""


@dataclass(frozen=True)
class Decision:
    answer: str
    citations: list
    # Claim text and indices into the final, deduplicated citation list.
    links: list
    gaps: list
    dropped: list
    # For shared blocks, preserve the original [fact, link, first, last].
    subranges: list = field(default_factory=list)

    def submission(self):
        """Expose only prose and ranges to a blind reviewer."""
        return {"answer": self.answer, "citations": self.citations}


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected nonempty text")
    return value.strip()


def _items(value):
    if not isinstance(value, list):
        raise ValueError("Expected a list")
    return value


def _record(value, length):
    if len(_items(value)) != length:
        raise ValueError("Malformed evidence record")
    return tuple(map(_text, value))


def _span(refs, label):
    span = refs.resolve(label)
    if span is None:
        raise ValueError("Proof must use opened source labels")
    return tuple(span)


def _blocks(spans):
    """Share overlapping source, without joining adjacent facts or filling gaps."""
    groups = {}
    block = None
    for span in sorted(spans):
        path, first, last = span
        if block is None or path != block[0] or first > block[2]:
            block = [path, first, last]
        else:
            block[2] = max(block[2], last)
        groups[span] = block
    return {span: tuple(block) for span, block in groups.items()}


def select(refs: SourceRefs, body: dict, *, review=False) -> Decision:
    """Validate a claim map before applying an explicit necessity review.

    Every proposed range, even a rejected one, must be visible. Apply review
    before sharing source, so a dropped range can never connect two proofs.
    """
    required = {"claims", "gaps"} | ({"review"} if review else set())
    if not isinstance(body, dict) or set(body) != required:
        raise ValueError("Unexpected decision fields")
    gaps = [_text(gap) for gap in _items(body["gaps"])]
    ranges = set()
    facts = []
    for item in _items(body["claims"]):
        if not isinstance(item, dict) or set(item) != {"fact", "proof"}:
            raise ValueError("Expected fact with proof")
        proof = []
        for pair in _items(item["proof"]):
            label, reason = _record(pair, 2)
            span = _span(refs, label)
            ranges.add(span)
            proof.append((span, reason))
        facts.append((_text(item["fact"]), proof))
    if not facts and not gaps:
        raise ValueError("Empty decision")

    dropped = {}
    if review:
        seen = set()
        for row in _items(body["review"]):
            label, action, why = _record(row, 3)
            # A3, A3-3 and A3-A3 all refer to the same proof.
            span = _span(refs, label)
            if span in seen or span not in ranges or action not in {"keep", "drop"}:
                raise ValueError("Unexpected or duplicate review")
            seen.add(span)
            if action == "drop":
                dropped[span] = (label, why)
        if seen != ranges:
            raise ValueError("Review did not cover all proposed citations")

    blocks = _blocks(ranges - dropped.keys())
    positions = {}
    links = []
    subranges = []
    for fact, proof in facts:
        support = []
        for span, why in proof:
            if span not in dropped:
                block = blocks[span]
                idx = positions.setdefault(block, len(positions))
                if block != span:
                    subranges.append([len(links), len(support), span[1], span[2]])
                support.append((idx, why))
        if not support:
            raise ValueError("Every stated fact needs retained proof")
        links.append((fact, support))

    sentences = [fact for fact, _ in facts]
    sentences.extend("Missing evidence for " + gap for gap in gaps)
    return Decision(
        " ".join(sentences),
        [list(span) for span in positions],
        links,
        gaps,
        list(dropped.values()),
        subranges,
    )
