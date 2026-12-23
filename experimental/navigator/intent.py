"""Optional first-page context routing. Only Git supplies returned passages."""

from http.client import HTTPConnection, HTTPException
import json
import re
import time

from .context_index import key

CONTRACT = re.compile(
    r"\b(docs?|documentation|documented|guide|contract|architecture|policy|adr|"
    r"specification|manual|rationale|runbook|invariant|design|standard|why)\b",
    re.I,
)
OBSERVATION = re.compile(
    r"\b(receipts?|preflight|qualification|observed|measured|recorded outcome|"
    r"did .* (?:pass|fail)|was .* tested)\b",
    re.I,
)


def providers(question):
    return [
        name
        for name, pattern in (("recall", CONTRACT), ("evidence", OBSERVATION))
        if pattern.search(question)
    ]


def namespace(rev, generation):
    return "nexa-" + key(rev)[:24] + "-" + generation[:32]


class LocalMemory:
    """Read-only loopback client. No proxy, redirects or user-supplied host."""

    def __init__(self, port, token):
        if (
            not 1 <= port <= 65535
            or not token
            or not token.isascii()
            or not token.isprintable()
        ):
            raise ValueError("Invalid local memory configuration")
        self.port = port
        self.token = token

    def search(self, space, topic, timeout):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request(
                "POST",
                f"/ns/{space}/search",
                json.dumps(dict(query=topic, searchMode="hybrid", limit=4)),
                {
                    "Authorization": "Bearer " + self.token,
                    "Content-Type": "application/json",
                },
            )
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError("Local memory unavailable")
            raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError("Oversized local memory reply")
            rows = json.loads(raw)["results"]
            if not isinstance(rows, list) or len(rows) > 4:
                raise ValueError("Invalid memory response")
            return [r["chunk"] for r in rows if isinstance(r.get("chunk"), str)]
        finally:
            conn.close()


def rerank(memory, rev, generation, topic, rows, deadline):
    remaining = deadline - time.monotonic()
    if remaining < 0.01:
        return "deadline"
    try:
        chunks = memory.search(namespace(rev, generation), topic, min(0.09, remaining))
    except (
        OSError,
        HTTPException,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        RecursionError,
    ):
        return "unavailable"
    if time.monotonic() >= deadline:
        return "deadline"

    def rank(row):
        quote = row["quote"].strip()
        return next(
            (i for i, c in enumerate(chunks) if len(quote) >= 12 and quote in c),
            len(chunks),
        )

    if not any(rank(row) < len(chunks) for row in rows):
        return "no_match"
    ordered = sorted(rows, key=rank)
    if rows == ordered:
        return "confirmed_order"
    rows[:] = ordered
    return "reordered"
