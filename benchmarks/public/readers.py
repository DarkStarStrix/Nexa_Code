"""Three one-request adapters. Only the scorer can see the required locations."""

from contextlib import contextmanager
import json
import re
import selectors
import subprocess

from benchmarks.metrics import require
from benchmarks.runner import check_pin, wire
from .fixture import FILES, ROOT, SHA

CAP = 8192
VERSION = "0.6.4.dev1"
TOOLS = {
    "investigate",
    "review_change",
    "check_decision",
    "discover",
    "inspect",
    "follow",
    "connect",
    "recall",
    "evidence",
}


def question_pattern(question):
    """A fixed control using only the question, with no case-specific rules."""
    words = re.findall(r"[A-Za-z0-9_]+", question.lower())
    pattern = "|".join(dict.fromkeys(word for word in words if len(word) >= 4))
    require(pattern, "Question has no terms of four or more characters")
    return pattern


def grep_request(method, pattern, repo, env, *, files=FILES):
    args = ["-n", "-i", "-E", "-C", "4", "-e", pattern]
    if method == "git_grep":
        command = ["git", "grep", "--threads=1", *args, "HEAD", "--", *files]
    else:
        command = ["grep", *args, *files]
    result = subprocess.run(
        command, cwd=repo, env=env, stdout=subprocess.PIPE, timeout=30
    )
    require(result.returncode in (0, 1), f"{method} failed ({result.returncode})")
    return result.stdout


def grep_rows(data, method, *, cap=CAP):
    # Count separators and line labels. Drop a partial last record on overflow.
    visible = data[:cap]
    if not visible.endswith(b"\n"):
        visible = visible[: visible.rfind(b"\n") + 1]
    require(not data or data.endswith(b"\n"), "Incomplete grep record")
    rows = []
    for line in visible.decode().splitlines():
        if line == "--":
            continue
        if method == "git_grep":
            require(line.startswith("HEAD:"), "Unexpected git grep revision")
            line = line[5:]
        row = re.fullmatch(r"([a-z_/.]+)([:-])(\d+)\2(.*)", line)
        require(row, "Unrecognized grep record")
        path, _, num, text = row.groups()
        rows.append((path, int(num), int(num), text))
    return rows, len(visible), len(data) > cap


def mcp_rows(result, *, cap=CAP, sha=SHA):
    require(not result.get("isError"), "Investigation failed")
    page = result["structuredContent"]
    check_pin(page, "demo", sha)
    require(
        page.get("state") in ("ready", "partial")
        and not page.get("resume")
        and isinstance(page.get("items"), list),
        "Unexpected investigation state",
    )
    size = len(wire(page))
    require(size <= cap, "Investigation exceeded its byte limit")
    require(
        page["bytes_left"] == cap - size and page["calls_left"] == 7,
        "Invalid investigation charge",
    )
    capped = page.get("truncated") or any("budget" in gap for gap in page["gaps"])
    return page["items"], size, bool(capped)


def launcher(directory, root):
    return [
        str(root / "experimental/run"),
        "-m",
        "experimental.managed",
        "--home",
        str(directory / "profile"),
    ]


def prepare(directory, repo, env, *, root=ROOT, sha=SHA, files=FILES):
    command = launcher(directory, root)
    report = json.loads(
        subprocess.check_output(
            [*command, "refresh", "--workspace", str(repo)],
            cwd=directory,
            env=env,
            timeout=60,
        )
    )
    require(
        report["repo"] == "demo"
        and report["sha"] == sha
        and report["source"] == report["navigation"] == "ready"
        and report["indexed_files"] == len(files)
        and report["parse_failures"] == 0,
        "Incomplete fixture preparation",
    )
    return [*command, "serve"]


@contextmanager
def managed(command, repo, env, *, cap, version=VERSION):
    with (
        subprocess.Popen(
            command,
            cwd=repo,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as proc,
        selectors.DefaultSelector() as ready,
    ):
        ready.register(proc.stdout, selectors.EVENT_READ)
        seq = 0

        def rpc(method, **params):
            nonlocal seq
            seq += 1
            proc.stdin.write(
                wire(dict(jsonrpc="2.0", id=seq, method=method, params=params)) + b"\n"
            )
            proc.stdin.flush()
            if not ready.select(30):
                raise TimeoutError("MCP timed out")
            reply = json.loads(proc.stdout.readline())
            require(reply["id"] == seq and "result" in reply, "MCP protocol error")
            return reply["result"]

        def ask(question):
            return rpc(
                "tools/call",
                name="investigate",
                arguments=dict(
                    workspace=str(repo), question=question, context=[], max_bytes=cap
                ),
            )

        try:
            info = rpc(
                "initialize",
                protocolVersion="2025-06-18",
                capabilities={},
                clientInfo=dict(name="public-benchmark", version="1"),
            )
            require(info["serverInfo"]["version"] == version, "Unexpected MCP version")
            proc.stdin.write(
                b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
            )
            names = sorted(t["name"] for t in rpc("tools/list")["tools"])
            require(names == sorted(TOOLS), "Unexpected MCP tool inventory")
            yield ask
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
        require(proc.returncode == 0, "MCP exited abnormally")
