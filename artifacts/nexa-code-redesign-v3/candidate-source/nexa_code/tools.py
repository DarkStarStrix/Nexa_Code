"""Read-only MCP schemas for code evidence."""

import json

from .workflow import evidence_workflow
from .change import explain_change
from .navigation import follow_symbol
from .value_trace import trace_value
from .evidence import read_evidence
from .repository import read_code
from .retrieval import find_symbol, retrieve_context

OPERATIONS = {
    "evidence_workflow": evidence_workflow,
    "follow_symbol": follow_symbol,
    "trace_value": trace_value,
    "explain_change": explain_change,
    "read_evidence": read_evidence,
    "read_code": read_code,
    "find_symbol": find_symbol,
    "retrieve_context": retrieve_context,
}
COMMON = {
    "repo": {"type": "string", "description": "Registered repository name"},
    "sha": {"type": "string", "description": "Full local commit SHA"},
    "scope": {
        "type": "string",
        "description": "Optional repository-relative directory",
    },
}


def definition(name, description, fields, required):
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": COMMON | fields,
            "required": ["repo", "sha", *([required] if isinstance(required, str) else required)],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    }


LIMIT = {"type": "integer", "minimum": 1, "maximum": 100}
ANCHOR = {
    "path": {"type": "string", "description": "Repository-relative source file"},
    "line": {"type": "integer", "minimum": 1, "description": "One-based source line"},
    "max_bytes": {"type": "integer", "minimum": 1024, "maximum": 65536},
}
DEFINITIONS = [
    definition("evidence_workflow", "Search a question and follow one static candidate call if supported. Returns candidate code and test excerpts and, when requested, a documentation excerpt at the same SHA, within one byte budget. Verify relevance and runtime behavior.",
               {"question": {"type":"string"}, "max_bytes": {"type":"integer", "minimum":2048, "maximum":65536}}, "question"),
    definition("follow_symbol", "From a known Python call, follow its static binding to the definition or implementation. References finds bounded, statically resolvable calls in scope. Dynamic or ambiguous bindings can be unresolved.",
               {**ANCHOR, "symbol": {"type": "string", "description": "Disambiguate calls on one line"},
                "relation": {"enum": ["definition", "implementation", "references"]}}, ["path", "line"]),
    definition("trace_value", "From a Python assertion, cite one static return, local binding, field write or expected mock arguments. Runtime execution is unverified.",
               ANCHOR, ["path", "line"]),
    definition("explain_change", "Find one first-parent change at this path using local history. Supply exactly one line or Python symbol. Stops at introductions, unavailable history or the 32-commit limit.",
               {**ANCHOR, "symbol": {"type": "string", "description": "Python name or class.method"}}, "path"),
    definition(
        "read_evidence",
        "Start an evidence question here. One call ranks, traces and returns up to two Git-verified excerpts at the requested SHA. Judge whether the lines support the claim. An assertion match is a candidate route. An empty result means this search found insufficient evidence.",
        {
            "question": {"type": "string"},
            "compact": {
                "type": "boolean",
                "description": "Use concise cited text for agent reading. The full structured result stays available.",
            },
            "max_bytes": {
                "type": "integer",
                "minimum": 1024,
                "maximum": 65536,
                "description": "Maximum compact structured result size in bytes (default 8192).",
            },
        },
        "question",
    ),
    definition(
        "read_code",
        "Read cited lines from an eligible committed file, up to 200 lines and 64 KiB.",
        {
            "path": {"type": "string"},
            "start_line": {"type": "integer", "minimum": 1},
            "end_line": {"type": "integer", "minimum": 1},
        },
        "path",
    ),
    definition(
        "find_symbol",
        "Find indexed Python definitions, including ambiguous candidates.",
        {"name": {"type": "string"}, "limit": LIMIT},
        "name",
    ),
    definition(
        "retrieve_context",
        "Rank cited spans by words in paths, definitions, docs and code.",
        {"query": {"type": "string"}, "limit": LIMIT},
        "query",
    ),
]


def compact_evidence(result):
    """Present exact excerpts once in the text view with their original evidence limits."""
    header = f"{result['repo']}@{result['sha']} | {result['status']}"
    if result["scope"]:
        header += " | scope " + json.dumps(result["scope"], ensure_ascii=False)
    lines = [header]
    if result.get("reason"):
        lines.append(result["reason"])
    elif result.get("link"):
        lines.append("Static source call. Runtime behavior is unverified.")
    if result.get("parser_failure_count"):
        lines.append(f"Parser failures in scope: {result['parser_failure_count']}")
    for hit in result["excerpts"]:
        path = json.dumps(hit["path"], ensure_ascii=False)
        lines.append(f"{hit['role']} {path}:{hit['start_line']}-{hit['end_line']} "
                     f"(anchor {hit['anchor_line']}, blob {hit['blob']})\n{hit['text']}")
    return "\n".join(lines)


def compact_navigation(result):
    lines = [f"{result['repo']}@{result['sha']} | {result['status']} | {result['reason']}"]
    if result.get("commit"):
        lines.append(f"change {result['commit']} parent {result.get('parent')}")
    for hit in result["excerpts"]:
        commit = hit.get("commit", result["sha"])
        lines.append(f"{hit['role']} {hit['path']}:{hit['start_line']}-{hit['end_line']} "
                     f"@{commit} blob {hit['blob']}\n{hit['text']}")
    return "\n".join(lines)
