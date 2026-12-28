"""Client side of source-first navigation. Only returned text can be cited."""

from nexa_code.evidence import result_size


class Investigation:
    def __init__(self, call, record, question, *, max_bytes, **pin):
        self._call = call
        self._record = record
        self.remaining = max_bytes
        self.excerpts = []
        self.closed = False
        initial = call(
            "discover",
            dict(pin, question=question, read="seed", max_bytes=max_bytes, context=[]),
        )
        self.pin = {key: initial[key] for key in ("session", "sha", "scope", "repo")}
        self.suggestions = initial.get("suggestions", [])
        self._accept(initial, "seed")

    def _accept(self, reply, mode):
        if (
            any(reply.get(k) != v for k, v in self.pin.items())
            or reply.get("read") != mode
            or reply.get("operation") != "discover"
        ):
            raise ValueError("Response outside the pinned investigation")
        charge = result_size(reply)
        if charge > self.remaining:
            raise ValueError("Response outside the session budget")
        rows = []
        for path, start, end, text in reply["items"]:
            if (
                type(start) is not int
                or type(end) is not int
                or start < 1
                or end - start != text.count("\n")
            ):
                raise ValueError("Invalid returned source range")
            rows.append((path, start, end, text))
        self.remaining -= charge
        self.excerpts.extend(rows)
        return rows

    def decide(self, question, *, read=None, **options):
        """Persist intent before a follow-up. A failed request closes this client."""
        if self.closed or not isinstance(question, str) or not question.strip():
            raise ValueError("An open investigation and a specific reason are required")
        if options.keys() - {
            "symbols",
            "literal",
            "at",
            "limit",
            "budget",
        } or read not in (None, "before", "after", "code", "test", "find"):
            raise ValueError("Unsupported navigation request")
        if read is None and options:
            raise ValueError("Stop takes no navigation arguments")
        self._record(
            dict(**self.pin, action=read or "stop", reason=question, options=options)
        )
        self.closed = True
        if read is None:
            return []
        reply = self._call(
            "discover",
            dict(options, session=self.pin["session"], question=question, read=read),
        )
        rows = self._accept(reply, read)
        self.closed = False
        return rows

    def cite(self, excerpt, start, end):
        """Resolve absolute line numbers within exactly one read, never a preview."""
        if type(excerpt) is not int or not 0 <= excerpt < len(self.excerpts):
            raise ValueError("Unknown excerpt")
        path, lo, hi, text = self.excerpts[excerpt]
        if (
            type(start) is not int
            or type(end) is not int
            or not lo <= start <= end <= hi
        ):
            raise ValueError("Citation crosses the inspected range")
        if not any(
            line.strip() for line in text.split("\n")[start - lo : end - lo + 1]
        ):
            raise ValueError("Blank citation")
        return [path, start, end]

    def numbered(self, offset=0):
        """Render only new reads, giving the agent exact line addresses."""
        return [
            dict(
                id=i,
                path=path,
                source="\n".join(
                    f"{n} {line}" for n, line in enumerate(text.split("\n"), start)
                ),
            )
            for i, (path, start, _, text) in enumerate(self.excerpts)
            if i >= offset
        ]
