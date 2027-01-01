"""Managed reads through the MCP request handler against two local Git pins."""

import json
import os
import unittest
from unittest.mock import patch

from nexa_code.evidence import result_size
from experimental.navigator.managed import ManagedServer
from experimental.tests import test_connect


class ManagedReads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = test_connect.Connected()
        cls.addClassCleanup(fixture.doCleanups)
        fixture.setUp()
        cls.enterClassContext(
            patch.dict(os.environ, NEXA_CODE_NAVIGATION_ROOT=str(fixture.base / "nav"))
        )
        fixture.setup_repo(
            **{
                "pkg/core.py": "def choose(value):\n    return value - 1\n",
                "pkg/front.py": "from pkg.core import choose as pick\ndef idle(): return 0\ndef run(value):\n    return pick(value)\n",
                "pkg/test_core.py": "from pkg.core import choose\ndef test_choice():\n    assert choose(2) == 1\n",
                "other.py": "def choose(value): return 'outside'\n",
                "lock.txt": "unit==3.14\nunit==31014\n",
                "large.txt": "z" * 1200,
                ".env.private": "excluded_value",
            }
        )
        cls.before = fixture.sha
        fixture.git("branch", "frozen")
        fixture.setup_repo(
            **{"pkg/core.py": "def choose(value):\n    return value - 2\n"}
        )
        (fixture.root / "pkg/core.py").write_text("never read dirty code")
        cls.head, cls.fixture = fixture.sha, fixture

    def setUp(self):
        self.server = ManagedServer(self.fixture.base, self.fixture.cfg, route=True)
        self.addCleanup(self.server.close)

    def request(self, name="investigate", *, reject=False, **args):
        if name == "investigate":
            args = dict(question="How does choose adjust the input?", context=[]) | args
            if "session" not in args:
                args.setdefault("workspace", str(self.fixture.root))
        reply = self.server.handle(
            dict(
                jsonrpc="2.0",
                id=1,
                method="tools/call",
                params=dict(name=name, arguments=args),
            )
        )["result"]
        if reject:
            self.assertTrue(reply.get("isError"), reply)
            self.assertNotIn("structuredContent", reply)
            self.assertNotIn("excluded_value", str(reply))
            return
        self.assertFalse(reply.get("isError"), reply)
        # Model the JSON transport, including tuple-valued checker audit rows.
        result = json.loads(json.dumps(reply["structuredContent"]))
        self.assertEqual(json.loads(reply["content"][0]["text"]), result)
        for path, start, end, text in result.get("items", []):
            raw = self.fixture.git("show", result["sha"] + ":" + path)
            self.assertEqual(
                text.encode(), b"\n".join(raw.split(b"\n")[start - 1 : end])
            )
        return result

    def test_unanchored_question_opens_committed_source(self):
        page = self.request(scope="pkg")
        self.assertEqual(page["sha"], self.head)
        self.assertTrue(page["items"])
        self.assertTrue(all(row[0].startswith("pkg/") for row in page["items"]))
        self.assertNotIn("never read dirty", str(page))

    def test_workspace_ref_and_session_pin(self):
        current = self.request(path="pkg/core.py")
        self.assertEqual(current["sha"], self.head)
        self.assertIn("value - 2", current["items"][0][3])
        old = self.request(
            ref="refs/heads/frozen", path="pkg/core.py", start=1, end=1, scope="pkg"
        )
        sid = old["session"]
        self.assertEqual(old["sha"], self.before)
        more = self.request(session=sid, path="pkg/core.py", start=1, end=2)
        self.assertEqual(more["items"], [["pkg/core.py", 2, 2, "    return value - 1"]])
        self.assertEqual((more["sha"], more["scope"]), (self.before, "pkg"))
        self.request(session=sid, path="other.py", reject=True)
        self.request(session=sid, sha=self.head, reject=True)
        self.request(ref="refs/heads/frozen", sha=self.head, reject=True)

    def test_fixed_literal_and_policy(self):
        hit = self.request(path="lock.txt", literal="3.14")
        self.assertEqual(hit["items"], [["lock.txt", 1, 1, "unit==3.14"]])
        miss = self.request(path="lock.txt", literal="3.*14")
        self.assertEqual(miss["items"], [])
        self.assertIn("literal_absent_in_file", miss["gaps"])
        self.assertEqual(miss["state"], "partial")
        for path in (".env.private", "../lock.txt", "/lock.txt"):
            self.request(path=path, reject=True)
        self.request(path="lock.txt", literal="3.14", start=1, reject=True)

    def test_symbols_never_guess_an_owner(self):
        out = self.request(symbols=["choose", "missing.choose"])
        self.assertEqual(out["symbols"]["choose"]["status"], "ambiguous")
        self.assertEqual(out["symbols"]["missing.choose"]["status"], "absent")
        self.assertEqual(out["items"], [])
        self.assertEqual(out["state"], "partial")
        chosen = self.request(symbols=["choose"], scope="pkg")
        self.assertEqual(chosen["symbols"]["choose"]["status"], "unique")
        self.assertEqual(chosen["items"][0][:3], ["pkg/core.py", 1, 2])
        self.assertNotIn("outside", str(chosen))
        self.request(
            symbols=["pkg.core.choose", "other.choose"], relation="test", reject=True
        )

    def test_at_follows_test_and_validates_opened_line(self):
        start = self.request(symbols=["pkg.core.choose"])
        sid = start["session"]
        self.request(session=sid, at=1, relation="test", reject=True)
        self.request(session=sid, at=0, line=3, relation="test", reject=True)
        tests = self.request(session=sid, at=0, relation="test")
        self.assertEqual(tests["links"][0]["site"][:2], ["pkg/test_core.py", 3])
        self.assertTrue(any("assert choose(2)" in row[3] for row in tests["items"]))

    def test_selected_call_opens_import_and_target(self):
        page = self.request(path="pkg/front.py", start=2, end=4)
        sid = page["session"]
        out = self.request(session=sid, at=0, line=4, relation="callees")
        (link,) = out["links"]
        self.assertEqual(link["site"][:2], ["pkg/front.py", 4])
        self.assertEqual(link["via"], [["pkg/front.py", 1, 1]])
        self.assertEqual(link["target"], ["pkg/core.py", 1, 2, "choose"])
        self.assertIn(
            ["pkg/front.py", 1, 1, "from pkg.core import choose as pick"], out["items"]
        )
        self.assertIn(
            ["pkg/core.py", 1, 2, "def choose(value):\n    return value - 2"],
            out["items"],
        )

    def test_symbol_keys_use_wire_bytes(self):
        out = self.request(symbols=["a" + "ø" * 200], max_bytes=1024)
        self.assertIn("symbols_exceed_budget", out["gaps"])
        self.assertLessEqual(result_size(out), 1024)

    def test_total_budget_and_call_ceiling(self):
        page = self.request(path="large.txt", max_bytes=1024, max_calls=2)
        self.assertEqual(page["items"], [])
        self.assertIn("range_exceeds_budget", page["gaps"])
        sid = page["session"]
        second = self.request(session=sid, path="lock.txt")
        size = result_size(page) + result_size(second)
        self.assertEqual(self.server.sessions[sid].remaining, 1024 - size)
        self.assertLessEqual(size, 1024)
        self.assertEqual(self.server.sessions[sid].calls_left, 0)
        self.assertEqual(second["calls_left"], 0)
        self.assertEqual(second["bytes_left"], 1024 - size)
        self.request(session=sid, path="app.py", reject=True)

    def test_checker_only_accepts_delivered_lines(self):
        opened = self.request(
            path="pkg/core.py", start=2, end=2, required_outcomes=["effect"]
        )
        sid = opened["session"]
        plan = self.request("check_decision", session=sid)
        self.assertEqual(plan["ranges"], [["A", "pkg/core.py", 2, 2]])
        pin = dict(session=sid, packet=plan["packet"])
        self.request(
            "check_decision",
            **pin,
            draft='{"outcomes":{"effect":[[],["A1"],"Unopened."]}}',
            reject=True,
        )
        out = self.request(
            "check_decision",
            **pin,
            draft='{"outcomes":{"effect":[[],["A2"],"It subtracts two."]}}',
        )
        self.assertEqual(out["decision"]["citations"], [["pkg/core.py", 2, 2]])
        self.assertEqual(out["audit"]["support_status"], "not_assessed")
        self.assertEqual(
            self.server.sessions[sid].remaining,
            16384 - sum(map(result_size, (opened, plan, out))),
        )

    def test_review_compares_only_committed_source(self):
        args = dict(
            repo="demo", base=self.before, head=self.head, comparison="pr", scope="pkg"
        )
        report = self.request("review_change", **args)
        self.assertEqual(report["before"], self.before)
        (change,) = report["changes"]
        self.assertEqual(change["path"], "pkg/core.py")
        self.assertEqual(change["hunks"][0]["head"]["text"], "    return value - 2\n")
        self.assertFalse(report["tests_executed"])
        self.request("review_change", **dict(args, head="HEAD"), reject=True)


class WindowAssembly(unittest.TestCase):
    def test_overlap_does_not_leave_orphans_or_bridge_an_unread_gap(self):
        from experimental.navigator.managed_read import source_windows

        page = [
            ["x.py", 5, 6, "    return old\n"],
            ["y.py", 1, 1, "second"],
            ["x.py", 1, 1, "far"],
            ["x.py", 3, 5, "if bad:\n    # use fallback\n    return old"],
            ["x.py", 7, 7, "return new"],
            ["x.py", 4, 4, "    # use fallback"],
        ]
        self.assertEqual(
            source_windows(page),
            [
                [
                    "x.py",
                    3,
                    7,
                    "if bad:\n    # use fallback\n    return old\n\nreturn new",
                ],
                ["y.py", 1, 1, "second"],
                ["x.py", 1, 1, "far"],
            ],
        )
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            source_windows(page + [["x.py", 5, 5, "    return new"]])
