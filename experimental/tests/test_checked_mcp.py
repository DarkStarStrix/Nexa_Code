import json
import unittest
from unittest.mock import patch

from experimental.navigator.interactive import InteractiveServer
from experimental.tests import test_connect


class CheckedServer(unittest.TestCase):
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo

    def setUp(self):
        test_connect.Connected.setUp(self)
        self.setup_repo()
        self.server = InteractiveServer(self.base, self.cfg, route=True)

    def rpc(self, method, **params):
        return self.server.handle(
            dict(jsonrpc="2.0", id=1, method=method, params=params)
        )["result"]

    def call(self, name, **args):
        reply = self.rpc("tools/call", name=name, arguments=args)
        self.assertFalse(reply.get("isError"), reply)
        return reply["structuredContent"]

    def reject(self, **args):
        reply = self.rpc("tools/call", name="check_decision", arguments=args)
        self.assertTrue(reply["isError"])

    def test_inventory_and_directed(self):
        init = self.rpc(
            "initialize",
            protocolVersion="2024-11-05",
            capabilities={},
            clientInfo=dict(name="test", version="1"),
        )
        self.assertEqual(init["serverInfo"]["version"], "0.6.1")
        tools = {t["name"]: t for t in self.rpc("tools/list")["tools"]}
        self.assertEqual(
            set(tools),
            set(
                "discover inspect follow connect recall evidence check_decision".split()
            ),
        )
        self.assertEqual(
            tools["discover"]["inputSchema"]["properties"]["max_bytes"]["default"],
            16384,
        )
        args = dict(self.args, read="seed", context=[])
        del args["symbols"]
        first = self.call("discover", **args)
        self.assertTrue(self.call("check_decision", session=first["session"])["ranges"])

    def test_opened_only_and_gap_repair(self):
        page = self.call(
            "discover",
            **dict(self.args, question="What must launch return when called?"),
            context=[],
        )
        sid = page["session"]
        ref = page["items"][0]["ref"]
        self.reject(session=sid)
        self.call(
            "inspect", session=sid, compact=True, refs=[dict(ref=ref, start=2, end=2)]
        )
        with patch("experimental.decision_context.lookup", side_effect=AssertionError):
            plan = self.call("check_decision", session=sid)
        self.assertEqual(plan["ranges"], [["A", "app.py", 2, 2]])
        pin = dict(session=sid, packet=plan["packet"])
        self.reject(**pin, draft='{"outcomes":{"result":[[],["A1"],"Unseen."]}}')
        draft = '{"outcomes":{"result":null}}'
        self.assertEqual(
            self.call("check_decision", **pin, draft=draft)["audit"]["gaps"], ["result"]
        )
        result = self.call(
            "check_decision",
            **pin,
            draft=draft,
            correction=json.dumps([[[], ["A2"], "It returns the input."]]),
        )
        self.assertEqual(result["decision"]["citations"], [["app.py", 2, 2]])
        self.assertEqual(result["sha"], self.sha)
        self.call("inspect", session=sid, refs=[ref])
        self.reject(**pin, draft=draft)
        self.assertEqual(
            self.call("check_decision", session=sid)["ranges"], [["A", "app.py", 1, 2]]
        )
