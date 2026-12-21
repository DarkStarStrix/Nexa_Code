"""Replay a participant's requests through private stdio. Exclude model time."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

from nexa_code.config import load_config
from nexa_code.evidence import result_size
from nexa_code.repository import Revision
from experimental.score import read, ranges


def rpc(child, method, **params):
    req = dict(jsonrpc="2.0", id=1, method=method, params=params)
    child.stdin.write(json.dumps(req) + "\n")
    child.stdin.flush()
    response = json.loads(child.stdout.readline())
    if response.get("error") or response.get("result", {}).get("isError"):
        raise ValueError(response)
    return response["result"]


@contextmanager
def server(seed=None):
    """Own one private interactive process from initialization through exit."""
    env = None if seed is None else dict(os.environ, PYTHONHASHSEED=str(seed))
    with subprocess.Popen(
        [sys.executable, "-P", "-B", "-m", "experimental.navigator"],
        env=env,
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:
        try:
            info = rpc(child, "initialize")["serverInfo"]
            if info["name"] != "Nexa_Code_Interactive":
                raise ValueError("Wrong server")
            yield child, info
        finally:
            child.stdin.close()
    if child.returncode:
        raise RuntimeError("Server exited unsuccessfully")


def replay(root):
    tasks = read(root, "tasks")
    key = read(root, "rubric")
    frames = [
        json.loads(line)
        for line in (root / "interactive.jsonl").read_bytes().splitlines()
    ]
    rev = Revision(load_config(), tasks["repo"], tasks["sha"])
    samples = []
    results = []
    with server() as (child, info):
        for i, q in enumerate(tasks["questions"]):
            outputs = []
            elapsed = []
            same = True
            for event in (x for x in frames if x["id"] == i):
                args = dict(event["args"])
                name = args.pop("op")
                if outputs:
                    args["session"] = outputs[0]["session"]
                else:
                    if name != "discover" or args["question"] != q:
                        raise ValueError("Unexpected initial question")
                    args.update(
                        repo=rev.repo,
                        sha=rev.sha,
                        max_bytes=tasks["max_bytes"],
                        max_calls=tasks["max_calls"],
                    )
                start = time.monotonic()
                packet = rpc(child, "tools/call", name=name, arguments=args)
                duration = time.monotonic() - start
                data = packet["structuredContent"]
                if json.loads(packet["content"][0]["text"]) != data:
                    raise ValueError("MCP representations differ")
                elapsed.append(round(duration * 1000, 2))
                same &= data["items"] == event["result"]["items"]
                outputs.append(data)
                time.sleep(duration * 8)
            size = sum(map(result_size, outputs))
            if (
                not outputs
                or size > tasks["max_bytes"]
                or len(outputs) > tasks["max_calls"]
            ):
                raise ValueError("Calls missing or over budget")
            got = ranges(rev, outputs)
            need = {(p, n) for p, a, b in key["required"][i] for n in range(a, b + 1)}
            results.append(
                dict(
                    id=i,
                    same_items=same,
                    complete=need <= got,
                    bytes=size,
                    ms=elapsed,
                )
            )
            samples += elapsed
    warm = samples[1:]
    return dict(
        sha=rev.sha,
        version=info["version"],
        queries=results,
        cold_call_ms=samples[0],
        remaining_calls=len(warm),
        median_ms=statistics.median(warm),
        p95_ms=sorted(warm)[int(0.95 * len(warm) - 1e-9)],
    )


if __name__ == "__main__":
    print(json.dumps(replay(Path(sys.argv[1])), indent=2))
