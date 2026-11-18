"""Replay a frozen Nexa_Code question set against installed MCP and seeded Git."""

import argparse
import functools
import hashlib
import io
import json
import os
import random
import select
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from lab_memory_mcp.config import LabMemoryConfig, RegistrySource
from nexa_code.repository import Revision

FROZEN = "7c0af28989bdb57147c70bfb3d53d4ea01bf56f7b4955a2c7aadb91cd9601334"


REAL_REPO_MANIFESTS = {
    "real_repo_acceptance_v2.json": "f8a8834f924a44b57e00b139cb2a178c28cbd70bf191462245f51bb9d8df4e14",
    "real_repo_development_v1.json": "47e213b880cec65a68f1f047b892ceb948f3fdd77b00480a797750bd4702181c",
    "real_repo_acceptance_v1.json": "5e4af022e5f8bfadb26a7b25fb757eb679b3a1d3c91517305bce8c7fe7225eef",
}


def frozen_manifest(path):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != REAL_REPO_MANIFESTS.get(path.name, FROZEN):
        raise ValueError("Frozen manifest changed")
    return json.loads(data)


@contextmanager
def client(repo, db, binary):
    with tempfile.TemporaryDirectory() as temp:
        cfg = Path(temp) / ".config/lab-memory-mcp"
        cfg.mkdir(parents=True)
        (cfg / "config.yml").write_text("db_path: " + json.dumps(str(db)) + "\n")
        (cfg / "sources.yml").write_text(
            "sources:\n  - name: nexa\n    path: " + json.dumps(str(repo)) + "\n    kind: repository\n"
        )
        (cfg / "nodes.yml").write_text("nodes:\n")
        env = dict(os.environ, HOME=temp, PYTHONDONTWRITEBYTECODE="1")
        for key in ("PYTHONPATH", "XDG_CONFIG_HOME"):
            env.pop(key, None)
        with subprocess.Popen([binary], cwd=temp, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:

            def rpc(method, params):
                payload = dict(jsonrpc="2.0", id=1, method=method, params=params)
                process.stdin.write(json.dumps(payload).encode() + b"\n")
                process.stdin.flush()
                if not select.select([process.stdout], [], [], 30)[0]:
                    raise TimeoutError("MCP did not return within 30 seconds")
                raw = json.loads(process.stdout.readline())
                out = raw["result"]
                if out.get("isError"):
                    raise RuntimeError(out)
                return out

            try:
                assert rpc("initialize", {})["serverInfo"]["name"] == "Nexa_Code"
                assert "read_evidence" in [x["name"] for x in rpc("tools/list", {})["tools"]]
                yield rpc
            finally:
                process.stdin.close()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()


def git_arm(revision, allowed, case):
    scope = case["scope"]
    proc = subprocess.run(
        [
            "git",
            "--literal-pathspecs",
            "grep",
            "--no-color",
            "--no-textconv",
            "-I",
            "-n",
            "-z",
            "-i",
            "-F",
            "-e",
            case["literal"],
            revision.sha,
            "--",
            *([scope] if scope else []),
        ],
        cwd=revision.root,
        env=revision.env,
        capture_output=True,
        timeout=30,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError(proc.stderr.decode())
    data = proc.stdout
    pos = 0
    excerpts = []
    seen = set()
    remaining = 8192
    while pos < len(data) and len(excerpts) < 2:
        end = data.index(b"\0", pos)
        path = os.fsdecode(data[pos:end]).removeprefix(revision.sha + ":")
        line_end = data.index(b"\0", end + 1)
        n = int(data[end + 1 : line_end])
        pos = data.index(b"\n", line_end + 1) + 1
        if path not in allowed or path in seen:
            continue
        seen.add(path)
        blob = allowed[path]
        lines = list(io.BytesIO(revision.git("cat-file", "blob", blob)))
        lo = max(1, n - 3)
        window = lines[lo - 1 : lo + 11]
        while window and sum(map(len, window)) > remaining:
            window.pop()
        if not window or not lo <= n < lo + len(window):
            continue
        content = b"".join(window)
        remaining -= len(content)
        excerpts.append(
            dict(
                path=path,
                blob=blob,
                start_line=lo,
                end_line=lo + len(window) - 1,
                text=content.decode("latin1"),
                encoding="latin1",
                anchor_line=n,
            )
        )
    return dict(
        repo="nexa",
        sha=revision.sha,
        scope=scope,
        excerpts=excerpts,
        link=None,
        status="literal_matches" if excerpts else "empty",
    )


def evaluate(args):
    spec = frozen_manifest(args.manifest)
    sha = args.sha or spec["base_sha"]
    suite_digest = REAL_REPO_MANIFESTS.get(args.manifest.name)
    if suite_digest and sha != spec["base_sha"]:
        raise ValueError("Real-repository tests require their pinned commit")
    repo = args.repo.resolve()
    db = args.db_path.resolve()
    revision = Revision(
        LabMemoryConfig(db_path=db, sources=[RegistrySource("nexa", repo, kind="repository")]), "nexa", sha
    )
    allowed = {e.path: e.oid for e in revision.entries()}

    @functools.cache
    def lines(blob):
        return list(io.BytesIO(revision.git("cat-file", "blob", blob)))

    for case in spec["cases"]:
        for g in case["gold"]:
            assert allowed[g["path"]] == g["blob"]
            assert lines(g["blob"])[g["line"] - 1].decode().rstrip("\r\n") == g["text"]
            assert not case["scope"] or (g["path"].startswith(case["scope"] + "/") == (case["kind"] != "outside"))
    with args.output.open("x") as log, client(repo, db, args.binary) as rpc:
        for round_id in range(args.repeats + 1):
            cases = spec["cases"].copy()
            random.Random(803 + round_id).shuffle(cases)
            for i, case in enumerate(cases):
                for arm in ("mcp", "git") if (round_id + i) % 2 else ("git", "mcp"):
                    start = time.perf_counter()
                    meta = dict(sha=sha, round=round_id, id=case["id"], kind=case["kind"], arm=arm)
                    if suite_digest:
                        meta["manifest_sha256"] = suite_digest
                    try:
                        if arm == "mcp":
                            envelope = rpc(
                                "tools/call",
                                dict(
                                    name="read_evidence",
                                    arguments=dict(
                                        repo="nexa", sha=sha, question=case["q"], scope=case["scope"], max_bytes=8192,
                                        **({"compact": True} if args.compact else {}),
                                    ),
                                ),
                            )
                            result = envelope["structuredContent"]
                        else:
                            result = git_arm(revision, allowed, case)
                        ms = (time.perf_counter() - start) * 1000
                        assert (result["repo"], result["sha"], result["scope"]) == ("nexa", sha, case["scope"])
                        if arm == "mcp":
                            meta["text_bytes"] = len(envelope["content"][0]["text"].encode())
                            trace_id = envelope.get("_meta", {}).get("nexa_code/trace_id")
                            if trace_id:
                                meta["halo_trace_id"] = trace_id
                        hits = result["excerpts"]
                        if arm == "mcp":
                            assert len(json.dumps(result, separators=(",", ":")).encode()) <= 8192
                        assert len(hits) <= 2
                        ranks = []
                        places = []
                        for h in hits:
                            path, blob, lo, hi = h["path"], h["blob"], h["start_line"], h["end_line"]
                            assert allowed[path] == blob and (not case["scope"] or path.startswith(case["scope"] + "/"))
                            assert 1 <= lo <= h["anchor_line"] <= hi <= len(lines(blob)) and hi - lo < 12
                            assert b"".join(lines(blob)[lo - 1 : hi]) == h["text"].encode(h["encoding"])
                            ranks.append(
                                [g["role"] for g in case["gold"] if path == g["path"] and lo <= g["line"] <= hi]
                            )
                            places.append([path, lo, hi, h["anchor_line"]])
                        row = dict(
                            **meta,
                            ms=ms,
                            status=result["status"],
                            link=bool(result["link"]),
                            ranks=ranks,
                            places=places,
                        )
                    except Exception as exc:
                        row = dict(**meta, ms=(time.perf_counter() - start) * 1000, error=repr(exc))
                    print(json.dumps(row), file=log, flush=True)
            print(f"Finished round {round_id}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--db-path", type=Path, required=True, help="Sibling of nexa-code-index, configured in the MCP")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sha")
    parser.add_argument("--compact", action="store_true", help="Request concise agent-facing evidence text")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("stress_v1.json"))
    parser.add_argument(
        "--binary", default=shutil.which("nexa-code-mcp") or str(Path(os.sys.executable).parent / "nexa-code-mcp")
    )
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Provide at least one measured repetition")
    evaluate(args)
