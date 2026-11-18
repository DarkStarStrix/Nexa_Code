"""Opt-in metadata-only export of evidence call spans to HALO desktop on loopback."""
import http.client
import json
import queue
import secrets
import sys
import threading


def evidence_span(result, start_ns, elapsed_ns, response_bytes, trace_id, tool="read_evidence"):
    structured = result.get("structuredContent", {})
    failed = bool(result.get("isError") or not structured)
    fields = {
        "gen_ai.operation.name": "execute_tool",
        "gen_ai.tool.name": tool,
        "nexa.status": "error" if failed else structured["status"],
        "nexa.excerpts": len(structured.get("excerpts", [])),
        "nexa.response_bytes": response_bytes,
        "nexa.text_bytes": sum(len(item.get("text", "").encode()) for item in result.get("content", [])),
    }
    return {
        "traceId": trace_id,
        "spanId": secrets.token_hex(8),
        "name": tool,
        "kind": 1,
        "startTimeUnixNano": str(start_ns),
        "endTimeUnixNano": str(start_ns + elapsed_ns),
        "status": {"code": 2 if failed else 1},
        "attributes": [
            {"key": k, "value": {"intValue" if isinstance(v, int) else "stringValue": str(v)}} for k, v in fields.items()
        ],
    }


def export_span(span):
    body = {"resourceSpans": [{
        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "Nexa_Code"}}]},
        "scopeSpans": [{"scope": {"name": "nexa_code"}, "spans": [span]}],
    }]}
    connection = http.client.HTTPConnection("127.0.0.1", 8799, timeout=0.5)
    try:
        connection.request("POST", "/v1/traces", json.dumps(body), {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise OSError(f"HTTP {response.status}")
    finally:
        connection.close()


class HaloExporter:
    """Keep collector latency off the MCP request path and bound pending metadata."""
    def __init__(self):
        self.pending = queue.Queue(maxsize=32)
        self.closing = threading.Event()
        self.submitted = self.sent = 0
        self.worker = threading.Thread(target=self._run, daemon=True)
        self.worker.start()

    def submit(self, span):
        self.submitted += 1
        try:
            self.pending.put_nowait(span)
        except queue.Full:
            pass

    def _run(self):
        while not self.closing.is_set() or not self.pending.empty():
            try:
                span = self.pending.get(timeout=0.05)
            except queue.Empty:
                continue
            try:
                export_span(span)
            except (OSError, http.client.HTTPException):
                continue
            self.sent += 1

    def close(self):
        self.closing.set()
        self.worker.join(timeout=1.0)
        if self.sent != self.submitted:
            print(f"HALO acknowledged {self.sent}/{self.submitted} evidence spans at shutdown", file=sys.stderr)
