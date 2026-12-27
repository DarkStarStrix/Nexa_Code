"""Exercise candidate navigation against real pinned Git trees and prepared catalogs."""

import unittest

from nexa_code.evidence import result_size
from experimental.tests import test_connect


class Flow(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo

    def start(self, **args):
        d = self.server.call(
            "discover", self.args | dict(limit=1, reserve_bytes=2048) | args
        )
        return dict(session=d["session"], refs=[d["items"][0]["ref"]])

    def follow(self, request, **opts):
        return self.server.call("follow", request | dict(direction="flow") | opts)

    def test_guard_and_effect_are_separate_candidates(self):
        self.setup_repo(
            "def check():\n    return probe()\n"
            "def launch(value):\n    replace(value)\n"
            "def invoke(value):\n    return check() and launch(value)\n"
        )
        req = self.start()
        (self.root / "app.py").write_text("def check(): return True\n")
        first = self.follow(req, limit=1, compact=True)
        second = self.follow(req, limit=1, compact=True, offset=first["next_offset"])
        self.assertEqual(first["coverage"], "lexical_candidates_only")
        rows = {r[-1]: r for r in first["items"] + second["items"]}
        self.assertEqual(rows["check"][:5], [0, "sibling", 6, "invoke", "app.py"])
        self.assertEqual(rows["invoke"][1], "caller")
        read = self.server.call(
            "inspect", dict(session=req["session"], refs=[rows["check"][5]])
        )
        self.assertIn("return probe()", read["items"][0]["text"])
        self.assertEqual(read["sha"], self.sha)

    def test_import_lead_inspect_budget_and_bad_refs(self):
        self.setup_repo(
            "import worker\ndef launch(x):\n    return worker.write(x)\n",
            **{"worker.py": "def write(x):\n    return x\n"},
        )
        req = self.start()
        result = self.follow(req, budget=600)
        self.assertLessEqual(result_size(result), 600)
        self.assertEqual(
            [(x["match"], x["path"], x["line"]) for x in result["items"]],
            [("import", "worker.py", 3)],
        )
        self.assertNotIn("status", result["items"][0])
        for ref in ["unknown", dict(ref=req["refs"][0], start=2, end=2)]:
            with self.assertRaises(ValueError):
                self.follow(self.start(), refs=[ref])

    def test_receiver_hint_requires_unambiguous_in_scope_owner(self):
        caller = (
            "from public import JobRunner\ndef launch(runner):\n    runner.save()\n"
        )
        impl = "class JobRunner:\n    def save(self):\n        return 1\n"
        self.setup_repo(
            caller, **{"east/api.py": caller, "east/job.py": impl, "west/job.py": impl}
        )
        self.assertEqual(self.follow(self.start())["items"], [])
        req = self.start(scope="east", symbols=["east.api.launch"])
        page = self.follow(req)
        self.assertNotIn("west", str(page))
        self.assertEqual(
            [(x["name"], x["match"]) for x in page["items"]],
            [("JobRunner.save", "method_name")],
        )

    def test_call_names_do_not_grant_external_imports(self):
        self.setup_repo(
            **{
                "east/api.py": "from west.job import run\ndef launch():\n    return run()\n",
                "west/job.py": "def run():\n    pass\n",
            }
        )
        req = self.start(scope="east", symbols=["east.api.launch"])
        self.assertEqual(self.follow(req)["items"], [])

    def test_repeated_module_call_surfaces_asserted_implementation(self):
        self.setup_repo(
            "import worker\ndef launch():\n    worker.prepare()\n    assert worker.read() == 1\n    assert worker.read() == 2\n",
            **{"worker.py": "def prepare():\n    pass\ndef read():\n    return 1\n"},
        )
        req = self.start()
        first = self.follow(req, compact=True, limit=1)
        self.assertEqual(first["items"][0][-1], "read")
        self.assertEqual(first["items"][0][2], 4)
        self.assertIn("next_offset", first)
        with self.assertRaises(ValueError):
            self.follow(req, compact=False, offset=first["next_offset"])

    def test_reserve_survives_flow(self):
        self.setup_repo(
            "def gate():\n    return True\ndef launch():\n    return gate()\n"
        )
        req = self.start(max_bytes=4096, budget=1024)
        with self.assertRaises(ValueError):
            self.follow(req, budget=2049)
        read = self.server.call("inspect", req | dict(budget=2048))
        self.assertIn("return gate()", read["items"][0]["text"])


class ReadPolicy(unittest.TestCase):
    def test_pair_test_and_implementation_and_reject_mixed_snapshots(self):
        from experimental.flow_reads import flow_request, inspect_order

        pin = dict(repo="sample", sha="a" * 40, scope="", session="s")
        d = dict(
            pin,
            items=[
                ["tests/job.py", "a", 1, 20, "setup"],
                ["tests/job.py", "b", 22, 32, "test_job"],
            ],
        )
        self.assertEqual(flow_request("job", d)["refs"], ["a", "b"])
        g = dict(
            pin,
            coverage="lexical_candidates_only",
            items=[[1, "import", 24, "", "job.py", "c", 1, 18, "job"]],
        )
        self.assertEqual(
            inspect_order(d, g),
            [("job.py", "c"), ("tests/job.py", "b"), ("tests/job.py", "a")],
        )
        with self.assertRaises(ValueError):
            inspect_order(d, g | dict(sha="b" * 40))

    def test_skip_unnecessary_traversal(self):
        from experimental.flow_reads import flow_request, inspect_order

        d = dict(session="s", items=[["latest.py", "a", 1, 3, "save"]])
        self.assertIsNone(flow_request("where is save?", d))
        self.assertIsNone(flow_request("before saving", dict(items=[])))
        self.assertEqual(flow_request("Before saving?", d)["direction"], "flow")
        self.assertEqual(inspect_order(d), [("latest.py", "a")])
