"""One warm local MCP server per project. This module never opens grading keys."""

import os
import selectors
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
import json

from .metrics import CAPS, require


def wire(data):
    return json.dumps(data, separators=(",", ":")).encode()


def check_pin(page, repo, sha):
    require(
        (page["repo"], page["sha"], page["scope"]) == (repo, sha, ""),
        "Unexpected worktree, revision or scope",
    )


def requests(seed, choice):
    available = [
        dict(path=s["path"], match=s["match"], **s["request"])
        for s in seed.get("suggestions", [])
    ]
    picks = choice["selections"]
    require(
        choice["reason"].strip() and choice["action"] == ("read" if picks else "stop"),
        "Invalid decision ledger",
    )
    require(
        all(p in available for p in picks), "Previously selected address unavailable"
    )
    return [{k: p[k] for k in ("ref", "start", "end")} for p in picks]


@contextmanager
def server(profile, repo, context):
    opt = profile["repos"][repo]
    root = Path(profile["candidate"])
    env = {
        k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ
    }
    env.update(
        PYTHONPATH=os.pathsep.join(
            [str(root / "experimental/.runtime-pin"), str(root)]
        ),
        NEXA_CODE_CONFIG=opt["config"],
        NEXA_CODE_INDEX_PATH=opt["index"],
        NEXA_CODE_NAVIGATION_ROOT=str(Path(opt["catalog"]).parent),
        NEXA_CODE_GIT_EXECUTABLE=profile["git"],
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1",
    )
    if opt.get("ranking"):
        env["NEXA_CODE_PREPARED_RANK_DB"] = opt["ranking"]
    # Reject a mismatched projection before the normal server can fall back
    # to building a catalog in memory. Use the candidate's own identity logic.
    check = """
import os,sys
from pathlib import Path
from nexa_code.config import load_config
from experimental.navigator.session import Session
from experimental.navigator.search import Catalog
rev=Session(load_config(Path(os.environ['NEXA_CODE_CONFIG'])),repo=sys.argv[1],sha=sys.argv[2]).rev
catalog=Catalog(rev,require_prepared=True)
if catalog.path.resolve()!=Path(sys.argv[3]).resolve():
    raise SystemExit("Prepared catalog differs from profile")
"""
    subprocess.run(
        [
            sys.executable,
            "-s",
            "-B",
            "-P",
            "-c",
            check,
            repo,
            opt["sha"],
            opt["catalog"],
        ],
        cwd=root,
        env=env,
        check=True,
        timeout=20,
    )
    cmd = [
        sys.executable,
        "-s",
        "-B",
        "-P",
        "-m",
        "experimental.navigator.context",
        "--route-intent",
        "--root",
        str(context),
    ]
    with (
        subprocess.Popen(
            cmd, cwd=root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as proc,
        selectors.DefaultSelector() as ready,
    ):
        seq = 0
        ready.register(proc.stdout, selectors.EVENT_READ)

        def rpc(method, **params):
            nonlocal seq
            seq += 1
            proc.stdin.write(
                wire(dict(jsonrpc="2.0", id=seq, method=method, params=params)) + b"\n"
            )
            proc.stdin.flush()
            if not ready.select(15):
                raise TimeoutError("MCP response timed out")
            reply = json.loads(proc.stdout.readline())
            require(reply["id"] == seq and "result" in reply, "MCP protocol error")
            return reply["result"]

        def call(name, **args):
            start = time.perf_counter_ns()
            result = rpc("tools/call", name=name, arguments=args)
            elapsed = (time.perf_counter_ns() - start) / 1e6
            require(not result.get("isError"), f"MCP {name} failed")
            page = result["structuredContent"]
            check_pin(page, repo, opt["sha"])
            return page, elapsed

        try:
            info = rpc(
                "initialize",
                protocolVersion="2024-11-05",
                capabilities={},
                clientInfo=dict(name="benchmarks", version="1"),
            )
            require(
                info["serverInfo"]["version"] == profile["version"],
                "Unexpected MCP version",
            )
            for cap in CAPS:
                call(
                    "discover",
                    read="seed",
                    question="Which configuration guard checks a missing input file?",
                    repo=repo,
                    sha=opt["sha"],
                    max_bytes=cap,
                    context=[],
                )
            yield call
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
        require(proc.returncode == 0, "MCP exited abnormally")


def replay(call, group, question, choice, record):
    cap = choice["cap"]
    seed, first = call(
        "discover",
        read="seed",
        question=question,
        repo=choice["repo"],
        sha=choice["sha"],
        max_bytes=cap,
        context=[],
    )
    used = len(wire(seed))
    sid = seed.pop("session")
    require(sid and used <= cap, "Invalid seed response")
    times = [first]
    refs = requests(seed, choice)
    record()
    follow = None
    if refs:
        follow, elapsed = call("inspect", session=sid, refs=refs, compact=True)
        used += len(wire(follow))
        require(
            follow.pop("session") == sid and used <= cap,
            "Session changed or exceeded budget",
        )
        times.append(elapsed)
    return dict(
        group=group,
        k=choice["key"],
        c=cap,
        seed=seed,
        follow=follow,
        ms=times,
        bytes=used,
    )
