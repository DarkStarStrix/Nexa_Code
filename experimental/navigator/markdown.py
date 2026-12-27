"""Prepare heading paths and inclusive source ranges without rewriting Git text."""

import re

_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+)")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_ITEM = re.compile(r"^\s*(?:[-+*]|\d+[.)])\s")
_STATUS = re.compile(
    r"^(?:status:\s*)?(accepted|proposed|deprecated|superseded)\b", re.I
)


def passages(lines):
    """Yield one span per paragraph or list item. Keep table and code rows isolated."""
    stack = []
    fence = ""
    start = None
    for n, line in enumerate(lines, 1):
        heading = None if fence else _HEADING.match(line)
        marker = _FENCE.match(line)
        single = (
            fence
            or marker
            or line.lstrip().startswith("|")
            or (n <= 6 and _STATUS.match(line.strip()))
        )
        if start and (heading or single or not line.strip() or _ITEM.match(line)):
            yield start, n - 1, tuple(stack)
            start = None
        if heading:
            depth = len(heading[1])
            while stack and stack[-1][0] >= depth:
                stack.pop()
            stack.append((depth, n))
        elif marker and not fence:
            fence = marker[1]
        elif (
            fence
            and line.strip().startswith(fence)
            and not line.strip().strip(fence[0])
        ):
            fence = ""
        elif line.strip():
            if single:
                yield n, n, tuple(stack)
            elif not start:
                start = n
    if start:
        yield start, len(lines), tuple(stack)


def labels(lines, numbers):
    return [lines[n - 1].lstrip(" #\t").strip()[:120] for n in numbers]
