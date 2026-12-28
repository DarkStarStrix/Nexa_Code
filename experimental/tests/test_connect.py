"""Behavioral contract for the opt-in tool, with real Git, SQLite and stdio."""

from pathlib import Path
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from nexa_code.config import load_config
from nexa_code.evidence import result_size
from nexa_code.index import build_index
from experimental.navigator.server import Navigator, TOOLS
from experimental.prepare import prepare
from experimental.navigator.projection import VERSION

RUN = Path(__file__).resolve().parents[1] / "run"


class Connected(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "sample checkout"
        self.root.mkdir()
        self.config = self.base / "config.toml"
        self.config.write_text(f'[repositories.demo]\npath="{self.root}"\n')
        self.cfg = load_config(self.config)
        env = patch.dict(
            os.environ,
            NEXA_CODE_INDEX_PATH=str(self.base / "fixture.sqlite"),
            NEXA_CODE_CONFIG=str(self.config),
        )
        env.start()
        self.addCleanup(env.stop)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Tests")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.server = Navigator(self.cfg, enable_connect=True)
        self.args = dict(
            repo="demo",
            workspace=str(self.root),
            question="How does launch select the value?",
            symbols=["app.launch"],
        )

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=/dev/null", *args],
            cwd=self.root,
            stderr=subprocess.PIPE,
        )

    def setup_repo(self, app="def launch(value):\n    return value\n", **files):
        for path, text in {"app.py": app, **files}.items():
            p = self.root / path
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(text.encode() if isinstance(text, str) else text)
        self.git("add", ".")
        self.git("commit", "-m", "fixture")
        self.sha = self.git("rev-parse", "HEAD").decode().strip()
        build_index(self.cfg, "demo", self.sha)
        prepare(self.cfg, repo="demo", sha=self.sha)

    def rpc(self, args):
        return self.server.handle(
            dict(
                jsonrpc="2.0",
                id=1,
                method="tools/call",
                params=dict(name="connect", arguments=args),
            )
        )["result"]

    def ask(self, **options):
        args = self.args | options
        r = self.rpc(args)
        self.assertFalse(r.get("isError"), r)
        d = r["structuredContent"]
        self.assertEqual(json.loads(r["content"][0]["text"]), d)
        self.assertLessEqual(result_size(d), args.get("max_bytes", 8192))
        session = self.server.sessions[d["session"]]
        self.assertEqual(
            session.remaining, args.get("max_bytes", 8192) - result_size(d)
        )
        self.assertEqual(session.calls_left, 3)
        self.assertEqual(set(session.locations), {a["ref"] for a in d["spans"]})
        self.assertEqual({s["file"] for s in d["spans"]}, set(range(len(d["files"]))))
        for f in d["files"]:
            self.assertEqual(
                f["blob"],
                self.git("rev-parse", d["sha"] + ":" + f["path"]).decode().strip(),
            )
            self.assertTrue(
                f["path"].startswith(d["scope"] + "/" if d["scope"] else "")
            )
        for s in d["spans"]:
            data = self.git("cat-file", "blob", d["files"][s["file"]]["blob"])
            self.assertEqual(
                s["text"].encode(s["encoding"]),
                b"\n".join(data.split(b"\n")[s["start"] - 1 : s["end"]]),
            )
            loc = session.locations[s["ref"]]
            self.assertTrue(loc.start <= s["start"] <= s["end"] <= loc.end)
        for e in d["edges"]:
            idx = [e["src"], e["dst"], *e["via"]]
            self.assertEqual(len(idx), len(set(idx)))
            self.assertTrue(all(0 <= i < len(d["spans"]) for i in idx))
            self.assertEqual(
                e["basis"] == "candidate", e["kind"] in {"field_match", "module_arg"}
            )
        self.assertEqual(
            d["status"],
            "insufficient" if not d["spans"] else "partial" if d["gaps"] else "linked",
        )
        self.text = "\n".join(s["text"] for s in d["spans"])
        return d

    def test_01_alias_local_default(self):
        self.setup_repo(
            "from lib import choose as select\ndef launch(value=None):\n    return select(value)\n",
            **{
                "lib.py": "def choose(value=None):\n    return 5 if value is None else value\n"
            },
        )
        d = self.ask()
        self.assertEqual(d["status"], "linked", d["gaps"])
        link = next(e for e in d["edges"] if e["kind"] == "call")
        self.assertIn("as select", d["spans"][link["via"][0]]["text"])
        self.assertIn("5 if value is None else value", self.text)

    def test_02_branches(self):
        self.setup_repo(
            "def launch(value=None):\n    if value is None:\n        return 7\n    if value == 0:\n        return 0\n    return value + 1\n"
        )
        self.ask(question="When value is absent or zero what happens?")
        for s in ("is None", "return 7", "== 0", "return 0", "value + 1"):
            self.assertIn(s, self.text)

    def test_03_shadow_and_injection(self):
        self.setup_repo(
            "from lib import worker\nclass A:\n    def send(self): return 1\nclass B:\n    def send(self): return 2\ndef launch(worker: A):\n    return worker.send()\n",
            **{"lib.py": "class worker:\n    def send(self): return 3\n"},
        )
        d = self.ask()
        self.assertEqual(d["status"], "partial")
        self.assertFalse(any(e["kind"] == "call" for e in d["edges"]))
        self.assertTrue(any(g["reason"] in ("dynamic", "ambiguous") for g in d["gaps"]))

    def test_04_fields(self):
        self.setup_repo(
            'def launch():\n    return {"quartz": 42}\n',
            **{"other.py": "def send(obj):\n    return obj.quartz\n"},
        )
        d = self.ask(question="Who reads the quartz field in send?")
        self.assertEqual(d["status"], "partial")
        self.assertTrue(any(e["kind"] == "field_match" for e in d["edges"]))
        for e in d["edges"]:
            if d["spans"][e["src"]]["file"] != d["spans"][e["dst"]]["file"]:
                self.assertEqual(e["basis"], "candidate")

    def test_05_module_literal_and_dynamic(self):
        self.setup_repo(
            'def launch(value):\n    if value:\n        return ["python","-m","job"]\n    return ["python","-m",value]\n',
            **{"job.py": 'if __name__ == "__main__":\n    run()\n'},
        )
        d = self.ask()
        self.assertEqual(sum(e["kind"] == "module_arg" for e in d["edges"]), 1)
        self.assertTrue(any(g["reason"] == "dynamic" for g in d["gaps"]))

    def test_06_exits(self):
        self.setup_repo("""def launch(enabled, receipt, resume, job):
    if not enabled:
        return 'disabled'
    if receipt:
        return 'skipped'
    cmd = job.retry if resume else job.fresh
    if cmd is None:
        raise ValueError('missing')
    return dispatch(cmd)
""")
        self.ask(question="When launch resumes which cmd does dispatch receive?")
        for part in (
            "disabled",
            "skipped",
            "job.retry",
            "job.fresh",
            "if cmd is None",
            "raise ValueError",
            "dispatch(cmd)",
        ):
            self.assertIn(part, self.text)

    def test_07_assertion(self):
        self.setup_repo(
            **{
                "tests/test_it.py": "from app import launch as run\ndef test_launch():\n    seen=run(4)\n    assert seen==4\n",
                "tests/test_fake.py": "def test_launch():\n    assert True\n",
            }
        )
        d = self.ask(tests=True)
        self.assertTrue(any(e["kind"] == "test_call" for e in d["edges"]))
        self.assertIn("assert seen==4", self.text)
        self.assertNotIn("assert True", self.text)
        self.assertNotIn("proof", d)
        self.assertFalse(any("test" in f["path"] for f in self.ask()["files"]))

    def test_08_defaults(self):
        self.setup_repo(
            "class Config:\n    retry = 11\n\n@logged\ndef launch(value=Config.retry):\n"
            + "    unrelated=0\n" * 160
            + "    if value is None:\n        return 0\n    return value\n"
        )
        self.ask(question="When does launch use the Config.retry default?")
        for s in ("retry = 11", "@logged", "if value is None"):
            self.assertIn(s, self.text)
        self.assertNotIn("unrelated", self.text)

    def test_09_work_and_bytes(self):
        self.setup_repo(
            "def launch(value):\n"
            + "    send(value)\n" * 135
            + "    return launch(value)\n"
        )
        d = self.ask()
        self.assertTrue(d["truncated"])
        self.assertIn("work_cap", {g["reason"] for g in d["gaps"]})
        self.setup_repo("def launch(value):\n    return value + '" + "x" * 9000 + "'\n")
        d = self.ask(max_bytes=2048)
        self.assertTrue(d["truncated"])
        self.assertNotIn("xxxx", self.text)
        self.assertIn("byte_cap", {g["reason"] for g in d["gaps"]})

    def test_10_encoding(self):
        for enc, word in [("latin-1", "café"), ("utf-8", "λ☕")]:
            self.setup_repo(
                (
                    f"# coding: {enc}\ndef launch(value):\n    return value + '{word}\\\"'\n"
                ).encode(enc)
            )
            for budget in (2048, 8192):
                d = self.ask(max_bytes=budget)
                self.assertIn(word, self.text)
                self.assertIn(enc, {s["encoding"] for s in d["spans"]})

    def test_11_checkout(self):
        self.setup_repo()
        first = self.sha
        other = self.base / "linked"
        self.git("worktree", "add", "--detach", str(other), first)
        self.setup_repo("def launch(value):\n    return value+9\n")
        (other / "app.py").write_text("dirty")
        old = self.ask(workspace=str(other))
        self.assertEqual(old["sha"], first)
        new = self.ask()
        self.assertEqual(new["sha"], self.sha)
        (other / "app.py").write_bytes(self.git("show", first + ":app.py"))
        self.git("-C", str(other), "switch", "--detach", self.sha)
        ref = old["spans"][0]["ref"]
        r = self.server.call(
            "inspect", dict(session=old["session"], refs=[ref], compact=True)
        )
        self.assertEqual(r["sha"], first)
        self.assertNotIn("dirty", str(r))
        with self.assertRaises(ValueError):
            self.server.call("inspect", dict(session=new["session"], refs=[ref]))

    def test_12_stale(self):
        self.setup_repo()
        old = self.ask()
        self.setup_repo(**{"noise.py": "def unrelated(): return 9\n"})
        new = self.ask(sha=old["sha"])
        for d in (old, new):
            d.pop("session")
        self.assertEqual(old, new)
        from experimental.navigator.connect import Planner

        plan = Planner.plan

        def invalidate(p):
            result = plan(p)
            self.cfg.ignore_names.add("app.py")
            return result

        with patch.object(Planner, "plan", invalidate):
            self.error(self.args, "E_STALE")

    def error(self, args, code):
        before = list(self.server.sessions)
        r = self.rpc(args)
        self.assertTrue(r.get("isError"), r)
        self.assertNotIn("structuredContent", r)
        self.assertTrue(r["content"][0]["text"].startswith(code), r)
        self.assertEqual(before, list(self.server.sessions))

    def test_13_input(self):
        self.setup_repo()
        for bad in (
            dict(foo=1),
            dict(session="a"),
            dict(sha="A" * 40),
            dict(scope="../outside"),
            dict(question=" "),
            dict(max_bytes=True),
            dict(max_bytes=8193),
            dict(workspace="app"),
            dict(symbols=["a", "a"]),
            dict(tests=1),
            dict(tests=None),
        ):
            self.error(self.args | bad, "E_INPUT")
        self.error(self.args | dict(repo="unknown", sha=self.sha), "E_WORKSPACE")
        self.error(
            self.args | dict(workspace=str(self.base), sha=self.sha), "E_WORKSPACE"
        )
        self.error(self.args | dict(sha="a" * 40), "E_SNAPSHOT")
        with patch(
            "experimental.navigator.connect.Planner.plan", side_effect=OSError("secret")
        ):
            self.error(self.args, "E_IO")
        with patch.dict(os.environ, NEXA_CODE_INDEX_PATH=str(self.base / "missing")):
            self.error(self.args, "E_SNAPSHOT")
            self.assertFalse((self.base / "missing").exists())

    def test_14_capabilities(self):
        self.setup_repo()
        d = self.ask()
        sid = d["session"]

        def inspect(ref):
            return self.server.call(
                "inspect", dict(session=sid, refs=[ref], compact=True)
            )

        ref = d["spans"][0]["ref"]
        with self.assertRaises(ValueError):
            inspect("0" * 20)
        with self.assertRaises(ValueError):
            inspect(dict(ref=ref, start=1, end=900))
        d = self.ask()
        sid = d["session"]
        for _ in range(3):
            inspect(ref)
        with self.assertRaises(ValueError):
            inspect(ref)
        sid = self.ask()["session"]
        self.server.sessions[sid].deadline = 0
        with self.assertRaises(ValueError):
            inspect(ref)
        ids = [self.ask()["session"] for _ in range(5)]
        self.assertEqual(list(self.server.sessions), ids[1:])
        self.error(self.args | dict(repo="elsewhere"), "E_WORKSPACE")

    def test_15_stdio(self):
        self.setup_repo()

        def invoke(enabled, seed):
            requests = [
                json.dumps(dict(jsonrpc="2.0", id=1, method="tools/list")),
                json.dumps(
                    dict(
                        jsonrpc="2.0",
                        id=2,
                        method="tools/call",
                        params=dict(name="connect", arguments=self.args),
                    )
                ),
            ]
            requests.append(requests[1].replace('"repo":', '"repo":"other","repo":'))
            raw = subprocess.check_output(
                [
                    RUN,
                    "-m",
                    "experimental.navigator",
                    *(["--enable-connect"] if enabled else []),
                ],
                input="\n".join(requests) + "\n",
                text=True,
                env=dict(os.environ, PYTHONHASHSEED=seed),
            )
            return [json.loads(r)["result"] for r in raw.splitlines()]

        tools, off, _ = invoke(False, "1")
        self.assertEqual(tools["tools"], TOOLS)
        self.assertTrue(off["isError"])
        runs = []
        for seed in ("1", "2"):
            tools, on, bad = invoke(True, seed)
            self.assertEqual(tools["tools"][:-1], TOOLS)
            self.assertTrue(bad["isError"])
            d = on["structuredContent"]
            d.pop("session")
            runs.append(d)
        self.assertEqual(*runs)

    def test_scope_does_not_grant_sibling_import(self):
        self.setup_repo(
            **{
                "inside/api.py": "from outside.lib import action\ndef launch(value):\n    return action(value)\n",
                "outside/lib.py": "def action(value):\n    return 'SECRET'\n",
            }
        )
        d = self.ask(symbols=["inside.api.launch"], scope="inside")
        self.assertEqual([f["path"] for f in d["files"]], ["inside/api.py"])
        self.assertNotIn("SECRET", str(d))
        self.assertTrue(
            any(
                g["reason"] == "out_of_scope" and g["at"] is not None for g in d["gaps"]
            )
        )

    def test_unhinted_and_ambiguous_origin(self):
        self.setup_repo(**{"second.py": "def launch(value):\n    return value*5\n"})
        d = self.ask(symbols=["launch"])
        self.assertTrue(
            any(g["role"] == "origin" and g["reason"] == "ambiguous" for g in d["gaps"])
        )
        self.assertNotEqual(d["status"], "linked")
        bad = self.ask(symbols=["unavailable", "app.launch"])
        self.assertTrue(any(g["role"] == "origin" for g in bad["gaps"]))
        del self.args["symbols"]
        self.assertTrue(self.ask()["spans"])

    def test_imported_constructor_and_rebinding(self):
        self.setup_repo(
            "from worker import Worker as W\ndef launch(value):\n    obj = W()\n    return obj.run(value)\n",
            **{
                "worker.py": "class Worker:\n    def run(self,x):\n        return x+1\n"
            },
        )
        d = self.ask()
        call = next(
            e
            for e in d["edges"]
            if e["kind"] == "call" and "obj.run" in d["spans"][e["src"]]["text"]
        )
        via = "\n".join(d["spans"][i]["text"] for i in call["via"])
        self.assertIn("obj = W()", via)
        self.assertIn("Worker as W", via)
        self.setup_repo(
            "from worker import Worker as W\ndef launch(value):\n    obj = W()\n    obj = value\n    return obj.run(value)\n"
        )
        d = self.ask()
        self.assertFalse(
            any(
                e["kind"] == "call" and "obj.run" in d["spans"][e["src"]]["text"]
                for e in d["edges"]
            )
        )

    def test_conditional_mutation_cannot_prove_value(self):
        self.setup_repo(
            "def launch(value):\n    choice=value\n    if value:\n        choice=other()\n    return choice\n"
        )
        d = self.ask()
        self.assertIn("if value", self.text)
        self.assertIn("choice=other", self.text)
        for e in d["edges"]:
            if e["kind"] == "local_value":
                self.assertNotIn("return choice", d["spans"][e["dst"]]["text"])
        self.assertEqual(d["status"], "partial")

    def test_module_statement_is_its_own_grant(self):
        self.setup_repo("quartz_configuration = external_factory()\nunrelated = 42\n")
        del self.args["symbols"]
        d = self.ask(
            question="Where is quartz_configuration set from external_factory?"
        )
        self.assertTrue(d["spans"])
        self.assertNotIn("unrelated", self.text)
        self.assertEqual(d["status"], "partial")
        ref = d["spans"][0]["ref"]
        with self.assertRaises(ValueError):
            self.server.call(
                "inspect",
                dict(session=d["session"], refs=[dict(ref=ref, start=1, end=2)]),
            )

    def test_repeated_handle_and_budget(self):
        self.setup_repo("def launch(value):\n    selected=value\n    return selected\n")
        d = self.ask(max_bytes=2048)
        refs = [a["ref"] for a in d["spans"]]
        self.assertGreater(len(refs), 1)
        self.assertEqual(len(set(refs)), 1)
        sid = d["session"]
        data = self.server.call(
            "inspect", dict(session=sid, refs=refs[:2], compact=True)
        )
        self.assertEqual(len(data["items"]), 2)
        self.assertEqual(
            self.server.sessions[sid].remaining,
            2048 - result_size(d) - result_size(data),
        )
        self.server.sessions[sid].remaining = 255
        with self.assertRaises(ValueError):
            self.server.call("inspect", dict(session=sid, refs=refs[:1]))

    def test_exception_expectation(self):
        self.setup_repo(
            **{
                "test_real.py": "import pytest\nfrom app import launch\ndef test_launch():\n    with pytest.raises(ValueError):\n        launch(0)\n"
            }
        )
        d = self.ask(tests=True)
        self.assertTrue(any(e["kind"] == "test_call" for e in d["edges"]))
        self.assertIn("pytest.raises", self.text)

    def test_no_published_projection_no_session(self):
        self.setup_repo()
        self.git("commit", "--allow-empty", "-m", "unprepared")
        head = self.git("rev-parse", "HEAD").decode().strip()
        build_index(self.cfg, "demo", head)
        self.error(self.args, "E_SNAPSHOT")
        self.assertEqual(
            len(list(self.base.glob(f"fixture.sqlite.navigator-v{VERSION}-*.sqlite"))),
            1,
        )

    def test_constructor_can_shadow_its_own_method(self):
        self.setup_repo("""class Worker:
    def __init__(self, handler):
        self.run = handler
    def run(self):
        return "wrong"
def launch(value):
    worker = Worker(value)
    return worker.run()
""")
        d = self.ask()
        self.assertFalse(
            any(
                e["kind"] == "call" and "worker.run()" in d["spans"][e["src"]]["text"]
                for e in d["edges"]
            )
        )
        self.assertEqual(d["status"], "partial")

    def test_contiguous_launch_producers(self):
        self.setup_repo(
            """def launch(value):
    if not value:
        raise ValueError("missing")
    base = factory(value)
    config = base.export()
    config["inputs"].append(value)
    cmd = ["python", "-m", "job"]
    config["run"].update(command=cmd)
    return config
""",
            **{"job.py": 'if __name__ == "__main__":\n    execute()\n'},
        )
        d = self.ask(question="Which inputs does launch declare?")
        self.assertIn(
            'base = factory(value)\n    config = base.export()\n    config["inputs"].append(value)',
            self.text,
        )
        self.assertTrue(
            any(
                e["kind"] == "module_arg" and e["basis"] == "candidate"
                for e in d["edges"]
            )
        )
        self.assertEqual(d["status"], "partial")

    def discover_site(self, line, **opts):
        first = self.server.call(
            "discover",
            self.args
            | dict(compact=True, limit=8, budget=2800, reserve_bytes=2560)
            | opts,
        )
        self.assertEqual(first["sha"], self.sha)
        return dict(session=first["session"], ref=first["items"][0][1], line=line)

    def test_site_pinned_alias_no_global_search(self):
        self.setup_repo(
            "from worker import process as use\ndef launch(x):\n    return use(x)\n",
            **{
                "worker.py": "DIVISOR = 5\ndef process(x):\n    if x is None:\n        return 0\n    return x / DIVISOR\n"
            },
        )
        args = self.discover_site(3)
        s = self.server.sessions[args["session"]]
        remaining = s.remaining
        (self.root / "worker.py").write_text("def process(x): return 'replacement'\n")
        self.git("commit", "-am", "advance")
        with patch(
            "experimental.navigator.connect.Planner.seeds", side_effect=AssertionError
        ):
            out = self.rpc(args)["structuredContent"]
        self.assertEqual((out["session"], out["sha"]), (args["session"], self.sha))
        self.assertEqual(s.remaining, remaining - result_size(out))
        self.assertGreaterEqual(s.remaining, s.reserve_bytes)
        self.assertEqual(s.calls_left, 2)
        self.assertEqual(out["status"], "partial")
        (edge,) = out["edges"]
        spans = out["spans"]
        self.assertEqual(edge["basis"], "static")
        self.assertIn("as use", spans[edge["via"][0]]["text"])
        target = spans[edge["dst"]]
        self.assertIn("return x / DIVISOR", target["text"])
        self.assertIn("DIVISOR = 5", str(spans))
        self.assertNotIn("replacement", str(spans))
        self.assertTrue(any(g["reason"] == "unresolved_binding" for g in out["gaps"]))
        data = self.server.call(
            "inspect", dict(session=args["session"], refs=[target["ref"]], compact=True)
        )
        self.assertEqual(data["items"][0][3], target["text"])

    def test_site_rejects_guessing_and_supports_explicit_call(self):
        self.setup_repo(
            "def convert(x): return x + 1\ndef launch(x):\n    return str(convert(x))\n"
        )
        args = self.discover_site(3)
        for selector, reason in (({}, "ambiguous"), (dict(callee="other"), "no_match")):
            d = self.rpc(args | selector)["structuredContent"]
            self.assertFalse(d["edges"])
            self.assertTrue(any(g["reason"] == reason for g in d["gaps"]))
        d = self.rpc(args | dict(callee="convert"))["structuredContent"]
        self.assertEqual(len(d["edges"]), 1)
        self.error(args, "E_BUDGET")

    def test_site_scope_and_receiver(self):
        self.setup_repo(
            **{
                "inside/api.py": "from outside.lib import action\ndef launch(worker):\n    action()\n    return worker.send()\n",
                "outside/lib.py": "def action(): return 'SECRET'\n",
            }
        )
        args = self.discover_site(3, scope="inside", symbols=["inside.api.launch"])
        for n in (3, 4):
            d = self.rpc(args | dict(line=n))["structuredContent"]
            self.assertFalse(d["edges"])
            self.assertEqual(d["status"], "partial")
            self.assertNotIn("SECRET", str(d))
            self.assertEqual(d["scope"], "inside")

    def test_site_validates_capabilities_and_atomic_failure(self):
        self.setup_repo("def another(): return 1\ndef launch(): return another()\n")
        args = self.discover_site(2)
        s = self.server.sessions[args["session"]]
        state = (s.q, s.calls_left, s.remaining, s.locations.copy())
        for change in (
            dict(sha=self.sha),
            dict(ref="0" * 20),
            dict(line=1),
            dict(line=True),
            dict(budget=1023),
            dict(callee="not valid"),
            dict(repo="demo"),
        ):
            self.error(args | change, "E_INPUT")
        with patch(
            "experimental.navigator.connect_site.read_site", side_effect=OSError
        ):
            self.error(args, "E_IO")
        self.assertEqual((s.q, s.calls_left, s.remaining, s.locations), state)
        self.assertTrue(self.rpc(args)["structuredContent"]["edges"])
        s.deadline = 0
        self.error(args, "E_STALE")

    def test_site_large_target_keeps_inspection_reserve(self):
        self.setup_repo(
            "from lib import large\ndef launch(): return large()\n",
            **{"lib.py": "def large():\n    return " + repr("x" * 5000) + "\n"},
        )
        args = self.discover_site(2)
        s = self.server.sessions[args["session"]]
        d = self.rpc(args | dict(budget=1500))["structuredContent"]
        self.assertLessEqual(result_size(d), 1500)
        self.assertTrue(d["truncated"])
        self.assertTrue(any(g["reason"] == "byte_cap" for g in d["gaps"]))
        dest = d["spans"][d["edges"][0]["dst"]]
        self.assertEqual(dest["text"], "def large():")
        self.assertEqual(s.reserve_bytes, 2560)
        self.assertGreaterEqual(s.remaining, 2560)
        s.reserve_bytes = s.remaining - 1023
        self.error(args, "E_BUDGET")
        self.assertTrue(
            self.server.call(
                "inspect", dict(session=args["session"], refs=[args["ref"]])
            )["items"]
        )

    def test_site_relative_hint_is_never_dispatch(self):
        self.setup_repo(
            **{
                "source-root/app/api.py": "from .worker import work as use\ndef launch(x):\n    return use(x)\n",
                "source-root/app/worker.py": "def work(x): return x + 1\n",
                "other/worker.py": "def work(x): return 'wrong'\n",
            }
        )
        args = self.discover_site(3, scope="source-root", symbols=["launch"])
        d = self.rpc(args)["structuredContent"]
        self.assertEqual(d["status"], "partial")
        self.assertEqual(d["edges"], [])
        self.assertIn("return x + 1", str(d["spans"]))
        self.assertNotIn("wrong", str(d))
        self.assertTrue(any(g["reason"] == "unresolved_binding" for g in d["gaps"]))

    def test_site_no_hint_for_competing_relative_modules(self):
        self.setup_repo(
            **{
                "pkg/api.py": "from .worker import work\ndef launch(x): return work(x)\n",
                "pkg/worker.py": "def work(x): return 1\n",
                "pkg/worker/__init__.py": "def work(x): return 2\n",
            }
        )
        args = self.discover_site(2, scope="pkg", symbols=["launch"])
        d = self.rpc(args)["structuredContent"]
        self.assertFalse(d["edges"])
        self.assertEqual([f["path"] for f in d["files"]], ["pkg/api.py"])

    def test_site_chain_reuses_granted_destination(self):
        self.setup_repo(
            "from users import save\ndef launch(x): return save(x)\n",
            **{
                "users.py": "from store import write\ndef save(x): return write(x)\n",
                "store.py": "def write(x): return x+3\n",
            },
        )
        args = self.discover_site(2, limit=1)
        for expected in ("def save", "def write"):
            d = self.rpc(args)["structuredContent"]
            target = d["spans"][d["edges"][0]["dst"]]
            self.assertIn(expected, target["text"])
            args["ref"] = target["ref"]
        s = self.server.sessions[args["session"]]
        self.assertEqual(s.calls_left, 1)
        self.assertGreaterEqual(s.remaining, 2560)
