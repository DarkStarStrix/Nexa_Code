"""Interpret supported behavior claims separately from their source witnesses."""

import re

from .request_claims import FRAME, FUNCTION, take


def _consume(text, required, detail=""):
    for slot in required:
        text, count = take(text, slot)
        if not count:
            return False
    if detail:
        text, _ = take(text, detail)
    return not FUNCTION.sub(" ", text).strip(" ,")


_OVERRIDE = r"overrides?"
_FAILURE = r"fail(?:s|ed|ure)?|rais(?:e|es|ed|ing)|reject(?:s|ed|ion|ing)?|error"
_SEPARATOR_MISSING = (
    r"(?:without|lacks?|missing|has no)\s+(?:(?:an?|the)\s+)?"
    r"(?:(?:equals\s+)?(?:sign|separator|delimiter)|equals)"
)
_SPACE_SHORTAGE = r"(?:low|insufficient|too little|a shortage of)\s+(?:destination\s+)?(?:free\s+)?(?:disk\s+)?space"
_ARTIFACT = r"local\s+(?:input\s+)?(?:artifact|manifest-listed file)"


def direct_claim(question):
    """Require subject, behavior and condition. Unsupported details abstain."""
    if not re.search(r"\b(?:tests?|regression|assertions?)\b", question, re.I):
        return None
    text = FRAME.sub(" ", question.strip().rstrip("?.")).lower()
    text = " ".join(text.split())
    text, _ = take(text, r"shows?")

    if _consume(text, (_OVERRIDE, _SEPARATOR_MISSING, _FAILURE),
                r"parser|when|valueerror|error"):
        return "missing_override_separator"

    # The outcome is preservation of the value, with either an explicit
    # extra delimiter or the single-split operation as its condition.
    if _consume(
        text,
        (_OVERRIDE, r"values?", r"retain(?:s|ed)?|keep(?:s|ing)?|kept|preserv(?:e|es|ed)|stay(?:s|ed)?",
         r"(?:extra|additional)\s+equals\s+(?:signs?|characters?|delimiters?)|splitting"),
        r"once|rest|in|its|verifies|shows",
    ):
        if "splitting" not in text or re.search(r"\bsplitting\b.*\bonce\b", text):
            return "extra_equals_in_value"

    # Bound the exceptional condition to space and the expected outcome
    # to the storage error. Timing, retries, platforms and other modifiers
    # stay in the residual text.
    if _consume(text, (_SPACE_SHORTAGE, r"storage\s*error|storage\s+exception"),
                r"simulat(?:e|es|ed)|forces?|models?|expects?|rais(?:e|es|ed)|free space|code"):
        return "low_destination_space"

    if _consume(
        text,
        (_ARTIFACT, r"(?:changed|different)\s+(?:size|byte count)|(?:size|byte count)\s+changed",
         r"reject(?:s|ed|ion|ing)?|rais(?:e|es|ed)|fail(?:s|ed)?"),
        r"mutates?\s+the\s+input\s+before\s+loading\s+its\s+manifest|"
        r"when\s+its\s+manifest\s+is\s+loaded",
    ):
        return "changed_local_artifact_size"
    if _consume(
        text,
        (r"spectral (?:loader|loading|checkpoint)", r"(?:unknown|unregistered|unrecognized) (?:model )?architecture", _FAILURE),
        r"(?:shared )?registry(?: branch)?|when|asks? for|propagat(?:e|es|ed)|keyerror|error|by",
    ):
        return "unknown_spectral_architecture"
    if _consume(
        text,
        (r"embedding(?: adapter)?", r"(?:wrong batch shape|shape error)", r"reject(?:s|ed)?",
         r"two inputs|two"),
        r"output|sends?|(?:a )?(?:single vector output|vector-output model)|inputs?|to",
    ):
        return "embedding_batch_shape"
    if _consume(
        text,
        (r"rate(?: reducer)?", r"bootstrap(?: resampling)?", r"observation weights?",
         r"reuse(?:s)?|keep(?:s)?|preserve(?:s)?", r"weighted (?:point )?estimate"),
        r"during",
    ):
        return "weighted_rate_bootstrap"
    if _consume(
        text,
        (r"(?:releasing (?:an )?old lease|(?:stale|late) lease release)",
         r"avoid revoking|leaves?|preserves?",
         r"replacement", r"(?:both remaining lease ids|other lease active|other lease)"),
        r"active|its",
    ):
        return "late_lease_release"
    if _consume(text, (r"unknown lease id", r"leaves?|preserves?", r"reservation active")):
        return "unknown_lease_release"
    if _consume(
        text,
        (r"(?:bounded|capped) (?:sync )?outbox batch",
         r"priority artifacts ahead of ordinary (?:history|backlog)|ordinary (?:history|backlog) alongside priority artifacts",
         r"reserve room|keeping room|keeps room"),
        r"puts?|while|both|order",
    ):
        return "bounded_outbox_order"
    return None
