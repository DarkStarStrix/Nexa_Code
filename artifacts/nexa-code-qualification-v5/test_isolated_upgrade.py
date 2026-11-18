"""Offline package upgrade/rollback smoke; never changes the app installation."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
QA = ROOT / "isolated-upgrade-rollback"
OLD = ROOT.parent / "nexa-code-redesign-v3/release/dist/nexa_code-0.5.4-py3-none-any.whl"
BUILD_TOOL = Path("/Users/allanmurimiwandia/.cache/uv/archive-v0/auWbU_DFaJvzjFhmzDzGa/virtualenv/seed/wheels/embed/setuptools-82.0.1-py3-none-any.whl")
PIN = "c5f2c31f70b754d02bdd2b0e257477e90018c90e"
sys.path.insert(0, str(ROOT.parent / "nexa-code-qualification-v4/evaluator"))
from transports import MCP
from judge import SourceVerifier


def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path, value): Path(path).write_text(json.dumps(value, indent=2) + "\n")


def run(label, command, env):
    result = subprocess.run(command, cwd=QA, env=env, capture_output=True, text=True)
    (QA / (label + ".log")).write_text(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f"{label} failed; see its preserved log")
    return result.stdout


def smoke(label, expected, wheel):
    python = QA / "runtime/bin/python"
    directory = QA / label
    directory.mkdir()
    provenance = json.loads(run(label + "-imports", [str(python), "-I", "-c",
        "import json,importlib.metadata,nexa_code,nexa_code.mcp_server;print(json.dumps(dict(version=importlib.metadata.version('nexa-code'),package=nexa_code.__file__,server=nexa_code.mcp_server.__file__)))"], SAFE_ENV))
    assert provenance["version"] == expected
    assert str(QA / "runtime") in provenance["package"]
    with zipfile.ZipFile(wheel) as archive:
        expected_modules = {n: archive.read(n) for n in archive.namelist() if n.startswith("nexa_code/") and n.endswith(".py")}
    package = Path(provenance["package"]).parent
    actual_modules = {"nexa_code/" + p.name: p.read_bytes() for p in package.glob("*.py")}
    assert actual_modules == expected_modules, "Installed module inventory or bytes differ from selected wheel"
    client = MCP(dict(transport="mcp-stdio", command=[str(python), "-I", "-m", "nexa_code.cli", "--config", str(QA / "config.toml"), "serve"]), 30, directory / "stderr.log")
    try:
        initialize = client.initialize()
        listing = client.call("tools/list", {})
        assert initialize["serverInfo"]["version"] == expected
        assert [t["name"] for t in listing["tools"]] == ["read_evidence"]
        negative = client.call("tools/call", dict(name="read_evidence", arguments=dict(
            question="Where is RetryPolicy defined?", repo="nexa", sha=PIN)))
        write(directory / "ambiguous-query.json", negative)
        assert negative["structuredContent"]["status"] == "insufficient_evidence"
        assert not negative["structuredContent"]["excerpts"]
        response = client.call("tools/call", dict(name="read_evidence", arguments=dict(
            question="Where is nexa_compute.core.retry.RetryPolicy defined?", repo="nexa", sha=PIN)))
        write(directory / "initialize.json", initialize)
        write(directory / "tools-list.json", listing)
        write(directory / "result.json", response)
        assert not response.get("isError"), response
        data = response["structuredContent"]
        assert data["server_version"] == expected and data["sha"] == PIN
        assert data["excerpts"], "Smoke must return actual code"
        verifier = SourceVerifier()
        for excerpt in data["excerpts"]:
            check = verifier.passage(dict(repo="/Users/allanmurimiwandia/Nexa_compute", sha=PIN), dict(
                path=excerpt["path"], line_start=excerpt["start_line"], line_end=excerpt["end_line"],
                text=excerpt["text"], sha=PIN, git_blob=excerpt["blob"]))
            assert check["state"] == "pass", check
        return dict(version=expected, imports=provenance, modules_verified=len(actual_modules),
                    tool_names=[t["name"] for t in listing["tools"]], verified_excerpts=len(data["excerpts"]))
    finally:
        client.close()


if __name__ == "__main__":
    resume = sys.argv[1:] == ["--resume"]
    if resume:
        previous = json.loads((QA / "receipt.json").read_text())
        assert previous["state"] == "failed" and not previous["stages"]
        assert not (QA / "receipt.initial-harness-failure.json").exists()
        write(QA / "receipt.initial-harness-failure.json", previous)
    else:
        assert not sys.argv[1:]
        QA.mkdir(exist_ok=False)
        (QA / "tmp").mkdir()
    SAFE_ENV = {k: v for k, v in os.environ.items() if k in {"PATH", "HOME", "LANG", "LC_ALL"}}
    SAFE_ENV.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
                    PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(QA / "tmp"), GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    # The transport subprocess inherits this helper's sanitized environment.
    os.environ.clear()
    os.environ.update(SAFE_ENV)
    receipt = dict(state="running", purpose="Isolated installation compatibility only; not live-client or semantic qualification",
                   installed_preview_touched=False, app_connection_touched=False, network="disabled for package operations",
                   baseline_wheel_sha256=sha(OLD), build_tool_wheel_sha256=sha(BUILD_TOOL), stages=[])
    write(QA / "receipt.json", receipt)
    try:
        if not resume:
            source = QA / "build-candidate"
            shutil.copytree(ROOT / "dev-source", source, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            for name in ("builder", "runtime"):
                run("create-" + name, [sys.executable, "-m", "venv", str(QA / name)], SAFE_ENV)
            builder = str(QA / "builder/bin/python")
            run("install-build-tool", [builder, "-m", "pip", "install", "--no-index", "--no-deps", str(BUILD_TOOL)], SAFE_ENV)
            run("build-candidate", [builder, "-m", "pip", "wheel", "--no-index", "--no-deps", "--no-build-isolation", "--wheel-dir", str(QA / "wheels"), str(source)], SAFE_ENV)
        wheels = list((QA / "wheels").glob("nexa_code-*.whl"))
        assert len(wheels) == 1
        new = wheels[0]
        if resume:
            assert sha(new) == previous["candidate_wheel_sha256"]
            receipt["initial_harness_failure"] = "receipt.initial-harness-failure.json"
            receipt["harness_correction"] = "Preserve unqualified ambiguity as a negative; use fully qualified owner for positive lookup. Correct verifier method to its actual passage API."
        receipt["candidate_wheel_sha256"] = sha(new)
        (QA / "config.toml").write_text("default_repo = 'nexa'\ncode_index_path = " + json.dumps(str(QA / "shared-cache.sqlite")) + "\n[repositories.nexa]\npath = '/Users/allanmurimiwandia/Nexa_compute'\n")
        for label, version, wheel in (("baseline", "0.5.4", OLD), ("upgrade", "0.5.5.dev3", new), ("rollback", "0.5.4", OLD)):
            if resume:
                label += "-verified"
            run("install-" + label, [str(QA / "runtime/bin/python"), "-m", "pip", "install", "--no-index", "--no-deps", "--force-reinstall", str(wheel)], SAFE_ENV)
            receipt["stages"].append(smoke(label, version, wheel))
            write(QA / "receipt.json", receipt)
        receipt["state"] = "passed_isolated_upgrade_and_rollback"
    except Exception as exc:
        receipt.update(state="failed", error_type=type(exc).__name__, error=str(exc))
        raise
    finally:
        write(QA / "receipt.json", receipt)
        print(json.dumps(dict(state=receipt["state"], stages=[s["version"] for s in receipt["stages"]], installed_preview_touched=False, app_connection_touched=False)))
