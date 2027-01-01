"""Check proposed coordinates against one managed session's delivered source."""

from experimental.claims import _blocks
from experimental.contract_search import valid_path
from experimental.decision_context import _merge, _runs

from .managed_read import source_range


def _proposal(row, scope):
    if not isinstance(row, list) or len(row) != 3:
        raise ValueError("Expected a [path, first, last] citation")
    path, first, last = row
    if (
        not valid_path(path)
        or len(path) > 2048
        or (scope and not path.startswith(scope + "/"))
        or type(first) is not int
        or type(last) is not int
        or not 1 <= first <= last <= min(first + 199, 2**31)
    ):
        raise ValueError("Invalid or out-of-scope citation")
    return path, first, last


def _partition(session, opened, path, first, last):
    visible = {}
    absent = {}
    for n in range(first, last + 1):
        key = path, n
        if key in opened:
            visible[key] = opened[key]
        else:
            absent[key] = ""

    # Only a gap bounded on both sides by delivered lines can be a separator.
    # Never query an unopened path or treat a leading/trailing omission as blank.
    runs = list(_runs(visible))
    blanks = {}
    if len(runs) > 1:
        start, end = runs[0][1], runs[-1][2]
        try:
            raw = source_range(session, path, start, end)[3]
        except UnicodeDecodeError:
            # A decoder error can expose bytes from an unread line.
            raise ValueError("Cannot verify separators as UTF-8") from None
        for n, line in enumerate(raw.split("\n"), start):
            key = path, n
            if key in visible:
                if visible[key] != line:
                    raise ValueError(
                        "Delivered source differs from the pinned revision"
                    )
            elif not line.removesuffix("\r").strip(" \t"):
                blanks[key] = absent.pop(key)

    spans = [(p, a, b) for p, a, b, text in runs if text.strip()]
    if not spans and not absent:
        raise ValueError("Blank citation")
    return spans, absent, blanks


def plan_ranges(session, ranges):
    """Withhold a proposal in full if any required line is still unread."""
    if not hasattr(session, "required_outcomes"):
        raise ValueError("Use a managed investigation")
    if not isinstance(ranges, list) or not 1 <= len(ranges) <= 16:
        raise ValueError("Expected one to sixteen citations")
    proposals = [_proposal(row, session.scope) for row in ranges]
    opened = {}
    _merge(opened, session.opened_rows, session.scope)
    accepted = []
    missing = {}
    skipped = {}
    for proposal in proposals:
        session.check_time()
        spans, absent, blanks = _partition(session, opened, *proposal)
        if not absent:
            accepted.extend(spans)
        missing.update(absent)
        skipped.update(blanks)

    # Distinct adjacent citations can belong to different claims. Share only
    # overlap, preserving the order in which the caller proposed the evidence.
    blocks = _blocks(accepted)
    unique = {}
    for span in accepted:
        block = blocks[span]
        # A larger union would be invalid on resubmission. Keep its original
        # ranges rather than splitting a statement or creating blank proof.
        unique[block if block[2] - block[1] < 200 else span] = None
    for key in missing:
        skipped.pop(key, None)
    result = dict(
        citation_status="missing" if missing else "ready",
        support_status="not_assessed",
        citations=[list(span) for span in unique],
        missing=[
            [p, n, min(n + 199, b)]
            for p, a, b, _ in _runs(missing)
            for n in range(a, b + 1, 200)
        ],
        skipped_blank=[row[:3] for row in _runs(skipped)],
    )
    if missing:
        result["next_step"] = (
            "Use investigate in this session with a question and each missing "
            "[path, start, end], then recheck the proposed citations."
        )
    session.check_time()
    return result
