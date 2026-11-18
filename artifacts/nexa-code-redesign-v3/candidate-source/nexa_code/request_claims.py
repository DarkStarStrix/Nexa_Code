"""Conservative request-to-contract parsing, independent of retrieved vocabulary.

This is a bounded grammar for two witnessed contracts, not an English entailment
engine. Every phrase must be consumed; unknown adjuncts and claims abstain.
Retrieval provides evidence only after the request has a supported typed claim.
"""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class RelationshipRequest:
    kind: str
    subject: str
    condition: str
    outcome: str
    exit_code: int | None = None


# Request framing is grammatical, not evidence. Consume it separately so it
# cannot grant support for a technical claim merely by occurring in source text.
FRAME = re.compile(
    r"\b(?:show|find|locate|identify|point)(?:\s+me)?(?:\s+to)?\b|"
    r"\b(?:which|what|where|how|why)\b|"
    r"\b(?:regression\s+)?(?:tests?|assertions?|regressions?|implementation|proof)\b|"
    r"\b(?:check(?:s|ed|ing)?|prov(?:e|es|ed|ing)|confirm(?:s|ed|ing)?|verif(?:y|ies|ied|ying)|demonstrat(?:e|es|ed|ing)|report(?:s|ed|ing)?|ensur(?:e|es|ed|ing))\b",
    re.I,
)
# Function words only; technical nouns/verbs must belong to a contract slot.
FUNCTION = re.compile(r"\b(?:a|an|the|that|this|does|do|is|are|be|been|has|have|of|for|and|with|it)\b", re.I)


def take(text, pattern):
    """Consume a whole phrase and record whether that semantic slot occurred."""
    return re.subn(r"\b(?:" + pattern + r")\b", " ", text, flags=re.I)


def parse_relationship_request(query):
    text = query.lower().strip().rstrip('?.')
    # Polarity, quantification, alternatives and new constraints are never
    # discarded as framing. They change the proposition being requested.
    if re.search(r"\b(?:not|never|always|all|every|twice|or|without|successful|successfully|accept\w*)\b|n't", text):
        return None
    text = FRAME.sub(' ', text)
    exit_code = None
    code = re.search(r"\b(?:exit(?:s|ed)?\s+(?:with\s+)?code|code)\s+(\d+)\b", text)
    if code:
        exit_code = int(code[1])
        text = text[:code.start()] + ' ' + text[code.end():]
        if exit_code != 2:
            return None
    if re.search(r'\d', text):
        return None
    if re.search(r'\bcheckpoint\b', text):
        if exit_code is not None:
            return None
        text, failure = take(text, r'(?:serialization|serializing|serialize)\s+(?:fail(?:s|ed|ure)?|errors?)|fail(?:ed|ing)\s+(?:serialization|save)|fail(?:ed|ing)\s+checkpoint|serialization\s+(?:raises|errors?)')
        if not failure:
            # A second clause may refer to the sole named failure event:
            # "replacement after serialization ... bytes after failure".
            # Other events/qualifiers remain unconsumed and cannot gain proof.
            remainder, event = take(text, r'serialization')
            remainder, failed = take(remainder, r'failure|fails|failed')
            if event == 1 and failed == 1:
                text, failure = remainder, 1
        text, subject = take(text, r'checkpoints?')
        text, preservation = take(text, r'preserv(?:e|es|ed|ing|ation)|unchanged|intact|readable|retain(?:s|ed)?|surviv(?:e|es|ed)|guard(?:ed|s)?')
        text, previous = take(text, r'previous|old|existing|saved')
        text, content = take(text, r'bytes?|contents?|files?|destination|replacement')
        # Asking for an assertion about previous bytes after a failed save is
        # a byte-preservation request even without an extra synonym for it.
        if not failure or not (preservation or (previous and content)):
            return None
        text, _ = take(text, r'sav(?:e|es|ed|ing)|remain(?:s|ed)?|stay(?:s|ed)?|leav(?:e|es)|keeps?|reads?')
        request = RelationshipRequest('checkpoint_byte_preservation','checkpoint','serialization_failure','previous_bytes_unchanged')
    else:
        text, subject = take(text, r'launcher')
        text, inspection = take(text, r'inspection|inspect(?:ion)?|inspect-args')
        text, backend = take(text, r'hf|unsupported\s+(?:backends?)?|non[ -]?unsloth|only\s+(?:for\s+)?unsloth')
        text, rejection = take(text, r'reject(?:s|ed|ion)?|refus(?:e|es|ed|al)|unsupported|fail(?:s|ed|ure)?|errors?')
        text, diagnostic = take(text, r'stderr|diagnostic|messages?')
        if not inspection or not backend or not (rejection or diagnostic or exit_code is not None):
            return None
        text, _ = take(text, r'backends?|actual|exits?|guard(?:ed|s)?')
        request = RelationshipRequest('launcher_inspection_diagnostic','hf_inspection','unsupported_backend','parser_error',exit_code)
    text, _ = take(text, r'after|when|following')
    text = FUNCTION.sub(' ', text)
    if text.strip(' ,:;-'):
        return None
    return request
