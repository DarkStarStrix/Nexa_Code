"""Investigation-local references. Only complete, delivered lines are addressable."""

import json
import re

_ID = re.compile(r"([A-Z]+)([1-9][0-9]{0,9})(?:-([A-Z]*)([1-9][0-9]{0,9}))?")


def _label(number):
    name = ""
    while number:
        number, digit = divmod(number - 1, 26)
        name = chr(65 + digit) + name
    return name


class SourceRefs:
    def __init__(self):
        self.files = {}
        self.visible = {}

    def mark(self, rows):
        """Tentative labels are private until the corresponding payload fits."""
        files = self.files.copy()
        for path, start, end, raw in rows:
            tag = files.setdefault(path, _label(len(files) + 1))
            text = "\n".join(
                f"{tag}{i}|{line}" for i, line in enumerate(raw.split("\n"), start)
            )
            yield [path, start, end, text]

    def accept(self, row):
        path, start, end, encoded = row
        tag = self.files.setdefault(path, _label(len(self.files) + 1))
        lines = []
        for n, line in enumerate(encoded.split("\n"), start):
            prefix = f"{tag}{n}|"
            if not line.startswith(prefix):
                raise ValueError("Reference does not match delivered coordinates")
            lines.append(line[len(prefix) :])
        if not 1 <= start <= end or len(lines) != end - start + 1:
            raise ValueError("Invalid marked range")
        self.visible.setdefault(tag, set()).update(range(start, end + 1))
        return [path, start, end, "\n".join(lines)]

    def resolve(self, ref):
        """Keep invalid references as null entries for grading."""
        match = _ID.fullmatch(ref) if isinstance(ref, str) else None
        if not match:
            return None
        tag, first, other, last = match.groups()
        a, b = int(first), int(last or first)
        seen = self.visible.get(tag, ())
        if (other and other != tag) or not 1 <= b - a + 1 <= len(seen):
            return None
        if any(i not in seen for i in range(a, b + 1)):
            return None
        return [next(p for p, t in self.files.items() if t == tag), a, b]

    def submission(self, raw):
        try:
            obj = json.loads(
                raw.strip()
                .removeprefix("```json")
                .removeprefix("```")
                .removesuffix("```")
            )
        except ValueError:
            return raw
        if not isinstance(obj, dict) or not isinstance(obj.get("citations"), list):
            return raw
        obj["citations"] = [self.resolve(ref) for ref in obj["citations"]]
        return json.dumps(obj, ensure_ascii=False)
