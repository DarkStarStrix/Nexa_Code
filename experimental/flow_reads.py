"""Optional client policy for compact discovery, flow and inspection.

Keep the returned order to map compact inspection indices to source paths.
The agent can override any choice. These are read priorities, never proof.
"""

import re
from pathlib import PurePosixPath


def _test(path):
    p = PurePosixPath(path)
    return (
        "tests" in p.parts or p.name.startswith("test_") or p.name.endswith("_test.py")
    )


def window_request(discovery, *, radius=14):
    """Build one dev8 compact inspection, preserving the discovery input order."""
    if type(radius) is not int or radius < 0:
        raise ValueError("Expected a nonnegative line radius")
    rows = discovery["items"]
    if not rows:
        return None
    if len(rows) > 16 or discovery.get("columns", [])[:6] != [
        "path",
        "ref",
        "start",
        "end",
        "name",
        "line",
    ]:
        raise ValueError("Expected up to 16 compact discovery previews")
    refs = [
        dict(ref=ref, start=max(start, line - radius), end=min(end, line + radius))
        for _, ref, start, end, _, line, *_ in rows
    ]
    return dict(session=discovery["session"], refs=refs, compact=True, expand="flow")


def flow_request(question, discovery):
    """Plan one optional follow call after an eight-candidate compact discovery."""
    rows = discovery["items"]
    if not rows or not (
        all(_test(x[0]) for x in rows)
        or re.search(r"\b(before|after|if|guard)\b", question, re.I)
    ):
        return None
    return dict(
        session=discovery["session"],
        refs=[x[1] for x in rows[:6]],
        direction="flow",
        budget=1100,
        compact=True,
        limit=4,
    )


def inspect_order(discovery, follow=None):
    """Return (path, ref) pairs, preferring the code behind tests and local guards."""
    rows = discovery["items"]
    if follow is not None:
        if (
            any(discovery[k] != follow[k] for k in ("session", "repo", "sha", "scope"))
            or follow.get("coverage") != "lexical_candidates_only"
        ):
            raise ValueError("Expected a flow page from this discovery session")
        leads = follow["items"]
        if all(_test(x[0]) for x in rows):
            # Leave space to read the assertion alongside its implementation.
            linked = [x for x in leads if x[7] - x[6] < 80 and not _test(x[4])]
            sources = {rows[x[0]][0] for x in linked}
            rows = sorted(
                rows,
                key=lambda x: (
                    x[0] not in sources,
                    not x[4].startswith("test_"),
                    x[3] - x[2],
                ),
            )
            extra = [x[4:6] for x in linked]
            rows = extra[:1] + rows + extra[1:]
        elif rows:
            rows = rows[:1] + [x[4:6] for x in leads if x[4] == rows[0][0]] + rows[1:]
    return list(dict.fromkeys((row[0], row[1]) for row in rows))[:16]
