"""Managed reads through the MCP request handler against two local Git pins."""

import json
import os
import subprocess
import unittest
from unittest.mock import patch

from nexa_code.evidence import result_size
from experimental.navigator.managed import ManagedServer
from experimental.navigator.session import Session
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
                "parts.txt": "first\n\nsecond\nrequired\nlast\n",
                "pkg/recovery.py": (
                    "def restore():\n"
                    "    try:\n"
                    "        return first()\n"
                    "    except BadCheckpoint:\n"
                    "        log_failure()\n"
                    "        raise\n"
                    "    except MissingCheckpoint:\n"
                    "        try:\n"
                    "            return previous()\n"
                    "        except ParseFailure:\n"
                    "            return None\n"
                    "    finally:\n"
                    "        cleanup()\n"
                ),
                "pkg/rules.py": (
                    "class Rules:\n"
                    "    limit: int = 10\n"
                    "kinds = {\n"
                    "    'public',\n"
                    "    'internal',\n"
                    "}\n"
                    "def save(enabled):\n"
                    "    if enabled:\n"
                    "        commit()\n"
                    "    return snapshot\n"
                ),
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

    def test_new_investigations_verify_each_commit_once(self):
        for pin in (None, self.before, None):
            args = {} if pin is None else dict(repo="demo", sha=pin)
            with (
                self.subTest(pin=pin),
                patch.object(
                    subprocess, "check_output", wraps=subprocess.check_output
                ) as git,
            ):
                page = self.request(path="pkg/core.py", scope="pkg", **args)
                self.assertEqual(page["sha"], pin or self.head)
                checks = [
                    call.args[0][-1]
                    for call in git.call_args_list
                    if "rev-parse" in call.args[0]
                ]
                self.assertEqual(checks, [(pin or "HEAD") + "^{commit}"])

    def test_resolved_revision_cannot_override_pins_or_registry(self):
        self.request(repo="other", sha=self.head, reject=True)
        self.request(workspace=str(self.fixture.base), sha=self.head, reject=True)
        self.request(sha="0" * 40, reject=True)
        self.request(scope="../pkg", reject=True)
        self.request(_revision=self.head, reject=True)
        self.assertFalse(self.server.sessions)

        page = self.request(path="pkg/core.py")
        revision = self.server.sessions[page["session"]].rev
        for kwargs in (
            dict(repo="other"),
            dict(sha=self.before),
            dict(workspace=str(self.fixture.base)),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Session(self.fixture.cfg, _revision=revision, **kwargs)
        with self.assertRaises(ValueError):
            Session(object(), _revision=revision)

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

    def test_batch_reads_one_pin_one_charge_and_records_only_new_lines(self):
        seed = self.request(
            ref="refs/heads/frozen", path="pkg/core.py", start=1, end=1, scope="pkg"
        )
        sid = seed["session"]
        ranges = [
            dict(path="pkg/front.py", start=2, end=3),
            dict(path="pkg/core.py", start=1, end=2),
            dict(path="pkg/front.py", start=3, end=99),
        ]
        page = self.request(session=sid, ranges=ranges)
        self.assertEqual(page["sha"], self.before)
        self.assertEqual(
            [r[:3] for r in page["items"]],
            [["pkg/front.py", 2, 3], ["pkg/core.py", 2, 2], ["pkg/front.py", 4, 4]],
        )
        self.assertIn("value - 1", page["items"][1][3])
        self.assertEqual(page["short_ranges"], [[2, 4]])
        self.assertEqual(page["state"], "partial")
        self.assertIn("end_past_eof", page["gaps"])
        self.assertNotIn("next_range", page)
        self.assertEqual(page["calls_left"], seed["calls_left"] - 1)
        self.assertEqual(page["bytes_left"], seed["bytes_left"] - result_size(page))
        s = self.server.sessions[sid]
        self.assertIsNone(s.anchor)
        self.assertEqual(s.opened_rows, seed["items"] + page["items"])
        repeated = self.request(session=sid, ranges=ranges[:2])
        self.assertTrue(repeated["already_opened"])
        self.assertFalse(repeated["items"])

    def test_batch_rejects_invalid_ranges_without_opening_a_valid_prefix(self):
        seed = self.request(path="pkg/core.py", scope="pkg")
        sid = seed["session"]
        valid = dict(path="pkg/front.py", start=1, end=2)
        self.request(ranges=[valid], reject=True)
        for invalid in (
            [],
            [valid] * 5,
            [valid, "bad"],
            [valid, {}],
            [valid, dict(valid, extra=1)],
            [valid, dict(valid, path="../lock.txt")],
            [valid, dict(valid, path="other.py")],
            [valid, dict(valid, path=".env.private")],
            [dict(valid, start=True)],
            [dict(valid, end=0)],
            [dict(valid, end=201)],
            [dict(valid, end=101)] * 2,
        ):
            self.request(session=sid, ranges=invalid, reject=True)
        for opts in (
            dict(path="pkg/front.py"),
            dict(relation="test"),
            dict(context=["recall"]),
        ):
            self.request(session=sid, ranges=[valid], reject=True, **opts)
        s = self.server.sessions[sid]
        self.assertEqual(s.opened_rows, seed["items"])
        self.assertEqual(s.calls_left, seed["calls_left"])
        self.assertEqual(s.remaining, seed["bytes_left"])

    def test_batch_display_preserves_labels_and_open_gaps(self):
        from experimental.decision_view import DecisionView

        def call(name, **kwargs):
            return self.server.call(name, kwargs)

        view = DecisionView(repo="demo", sha=self.before, scope="pkg")
        next(
            view.investigate(
                call,
                question="Which definition?",
                path="pkg/core.py",
                start=1,
                end=1,
                context=[],
            )
        )
        text = next(
            view.investigate(
                call,
                question="Which caller?",
                ranges=[
                    dict(path="pkg/front.py", start=1, end=1),
                    dict(path="pkg/front.py", start=3, end=4),
                    dict(path="pkg/core.py", start=2, end=2),
                ],
            )
        )
        self.assertEqual(
            json.loads(text.splitlines()[0])["at"], [1, ["B1-1", "B3-4", "A2-2"]]
        )
        self.assertEqual(
            view.citations(["A1-2", "B3-4"]),
            [["pkg/core.py", 1, 2], ["pkg/front.py", 3, 4]],
        )
        with self.assertRaisesRegex(ValueError, "unread"):
            view.citations(["B1-4"])

    def test_batch_reports_budget_stop_and_keeps_the_unopened_suffix_uncitable(self):
        seed = self.request(path="lock.txt")
        sid = seed["session"]
        requested = [
            dict(path=p, start=1, end=1)
            for p in ("parts.txt", "large.txt", "pkg/core.py")
        ]
        page = self.request(session=sid, ranges=requested, shared_bytes_left=1024)
        self.assertEqual(page["items"], [["parts.txt", 1, 1, "first"]])
        self.assertEqual(page["state"], "partial")
        self.assertEqual(page["next_range"], 1)
        self.assertLessEqual(result_size(page) + page["bytes_left"], 1024)
        self.assertEqual(
            self.server.sessions[sid].opened_rows, seed["items"] + page["items"]
        )

    def test_symbols_never_guess_an_owner(self):
        out = self.request(symbols=["choose", "missing.choose"])
        self.assertEqual(out["symbols"]["choose"]["status"], "ambiguous")
        self.assertEqual(out["symbols"]["missing.choose"]["status"], "absent")
        self.assertIn("full dotted path", out["symbols"]["missing.choose"]["hint"])
        self.assertNotIn("hint", out["symbols"]["choose"])
        self.assertEqual(out["symbols"]["missing.choose"]["matches"], [])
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

    def test_direct_ranges_withhold_missing_lines_and_charge_each_check(self):
        path = "parts.txt"
        first = self.request(path=path, start=1, end=1, max_calls=5)
        sid = first["session"]
        second = self.request(session=sid, path=path, start=3, end=3)
        last = self.request(session=sid, path=path, start=5, end=5)
        args = dict(session=sid, citations=[[path, 1, 3]])
        self.request("check_decision", **args, packet="mixed", reject=True)
        page = self.request("check_decision", **args)
        self.assertEqual(page["sha"], self.head)
        self.assertEqual(page["citation_status"], "ready")
        self.assertEqual(page["support_status"], "not_assessed")
        self.assertEqual(page["citations"], [[path, 1, 1], [path, 3, 3]])
        self.assertEqual(page["skipped_blank"], [[path, 2, 2]])
        gap = self.request("check_decision", session=sid, citations=[[path, 3, 5]])
        self.assertEqual(gap["citation_status"], "missing")
        self.assertEqual(gap["missing"], [[path, 4, 4]])
        self.assertEqual(gap["citations"], [])
        self.assertEqual(
            self.server.sessions[sid].remaining,
            16384 - sum(map(result_size, (first, second, last, page, gap))),
        )
        self.request("check_decision", **args, reject=True)

    def test_expiry_during_final_pin_validation_rejects_citations(self):
        from experimental.navigator import checked_mcp

        sid = self.request(path="pkg/core.py")["session"]
        session = self.server.sessions[sid]
        ledger = session.calls_left, session.remaining
        identity = checked_mcp.identity
        checks = []

        def check(rev):
            checks.append(rev)
            if len(checks) == 2:
                session.deadline = 0
            return identity(rev)

        with patch.object(checked_mcp, "identity", check):
            self.request(
                "check_decision",
                session=sid,
                citations=[["pkg/core.py", 1, 2]],
                reject=True,
            )
        self.assertEqual(len(checks), 2)
        self.assertEqual((session.calls_left, session.remaining), ledger)

    def test_lower_shared_budget_accounts_for_git_and_cannot_refill(self):
        self.request(path="parts.txt", shared_bytes_left=1200, reject=True)
        first = self.request(path="parts.txt")
        sid = first["session"]
        self.request(session=sid, path="large.txt", shared_bytes_left=0, reject=True)
        small = self.request(session=sid, path="large.txt", shared_bytes_left=1300)
        self.assertIn("range_exceeds_budget", small["gaps"])
        self.assertEqual(small["bytes_left"], 1300 - result_size(small))
        next_page = self.request(session=sid, path="lock.txt", shared_bytes_left=65536)
        self.assertEqual(
            next_page["bytes_left"], small["bytes_left"] - result_size(next_page)
        )
        self.assertEqual(
            [row[0] for row in self.server.sessions[sid].opened_rows],
            ["parts.txt", "lock.txt"],
        )

    def test_review_proposes_only_coordinates_and_does_not_authorize_them(self):
        path = "pkg/rules.py"
        sid = self.request(path=path, start=2, end=8, scope="pkg")["session"]
        proposal = [[path, 2, 2], [path, 4, 4], [path, 8, 8]]
        args = dict(session=sid, citations=proposal)
        for claim in (False, "", "x" * 4097):
            self.request("check_decision", **args, review_claim=claim, reject=True)
        self.request("check_decision", session=sid, review_claim="test", reject=True)
        review = self.request(
            "check_decision", **args, review_claim="The internal kind can be saved."
        )
        self.assertEqual(review["support_status"], "not_assessed")
        self.assertEqual(review["citations"], proposal)
        self.assertNotIn("commit()", str(review))
        self.assertNotIn("Rules", str(review))
        self.assertEqual(
            {
                (e["citation"], e["line"], e["reason"], e["opened"])
                for e in review["review"]["leads"]
            },
            {
                (0, 1, "field_owner", False),
                (1, 3, "enclosing_assignment", True),
                (1, 5, "named_literal", True),
                (2, 9, "branch_body", False),
            },
        )
        missing = self.request(
            "check_decision", session=sid, citations=[[path, 1, 2], [path, 8, 9]]
        )
        self.assertEqual(missing["missing"], [[path, 1, 1], [path, 9, 9]])
        self.assertEqual(missing["citations"], [])

    def test_exception_handler_is_a_lead_until_cited(self):
        path = "pkg/recovery.py"
        sid = self.request(path=path, start=3, end=3)["session"]
        self.request(session=sid, path=path, start=5, end=6)
        proposal = [[path, 3, 3], [path, 5, 6]]

        def check(citations):
            result = self.request(
                "check_decision",
                session=sid,
                citations=citations,
                review_claim="The failure is logged and re-raised.",
            )
            self.assertEqual(result["support_status"], "not_assessed")
            self.assertEqual(result["citations"], citations)
            self.assertNotIn("BadCheckpoint", str(result))
            return result["review"]["leads"]

        hint = dict(citation=1, reason="exception_handler", line=4)
        self.assertEqual(check(proposal), [dict(hint, opened=False)])
        self.assertEqual(check([[path, 6, 6]]), [dict(hint, citation=0, opened=False)])
        self.request(session=sid, path=path, start=4, end=4)
        self.assertEqual(check(proposal), [dict(hint, opened=True)])
        self.assertEqual(check([[path, 3, 6]]), [])

    def test_handler_leads_exclude_adjacent_outer_and_finally(self):
        path = "pkg/recovery.py"
        sid = self.request(path=path, start=1, end=13)["session"]
        args = dict(session=sid, review_claim="A parse error yields None.")
        for start, expected in (
            (11, [dict(citation=0, reason="exception_handler", line=10, opened=True)]),
            (10, []),
        ):
            result = self.request(
                "check_decision",
                citations=[[path, start, 11], [path, 13, 13]],
                **args,
            )
            self.assertEqual(result["review"]["leads"], expected)

    def test_claim_terms_cannot_probe_unread_literals_or_returns(self):
        path = "pkg/rules.py"
        sid = self.request(path=path, start=3, end=4)["session"]
        self.request(session=sid, path=path, start=9, end=9)
        args = dict(session=sid, citations=[[path, 3, 4], [path, 9, 9]])
        hidden = self.request(
            "check_decision", **args, review_claim="internal snapshot"
        )
        other = self.request("check_decision", **args, review_claim="absent values")
        self.assertEqual(hidden["review"], other["review"])
        self.assertEqual(hidden["review"]["leads"], [])
        self.request(session=sid, path=path, start=10, end=10)
        shown = self.request("check_decision", **args, review_claim="internal snapshot")
        self.assertEqual([e["reason"] for e in shown["review"]["leads"]], ["return"])

    def test_mixed_review_revalidates_git_but_never_enrolls_it_in_mcp(self):
        from experimental.managed_client import review_opened

        path = "pkg/core.py"
        first = self.request(path=path, start=1, end=1, scope="pkg")
        pin = dict(repo="demo", sha=self.head, scope="pkg")
        git = dict(**pin, items=[[path, 2, 2, "    return value - 2"]])
        ranges = [[path, 1, 2]]

        def review(last, left=2048):
            return review_opened(
                self.fixture.cfg,
                **pin,
                pages=[first, last],
                citations=ranges,
                review_claim="The function subtracts two.",
                shared_bytes_left=left,
            )

        mixed = review(git)
        self.assertEqual(mixed["citations"], ranges)
        self.assertEqual(mixed["support_status"], "not_assessed")
        self.assertEqual(mixed["sha"], self.head)
        split_lf = dict(git, items=[[path, 2, 3, "    return value - 2\n"]])
        self.assertEqual(review(split_lf)["citations"], ranges)
        ranges[0][2] = 3
        self.assertEqual(review(split_lf)["missing"], [[path, 3, 3]])
        ranges[0][2] = 2
        for changed in (
            dict(git, sha=self.before),
            dict(git, repo="elsewhere"),
            dict(git, scope=""),
            dict(git, items=[["other.py", 1, 1, "outside"]]),
            dict(git, items=[[path, 2, 2, "    return value - 1"]]),
            dict(git, items=[[path, 2, 2, "never read dirty code"]]),
            dict(git, items=[[path, 2, 4, "    return value - 2\n\n"]]),
        ):
            with self.assertRaises(ValueError):
                review(changed)
        with self.assertRaises(ValueError):
            review(git, 1)
        check = self.request(
            "check_decision", session=first["session"], citations=ranges
        )
        self.assertEqual(check["missing"], [[path, 2, 2]])

    def test_client_continuation_observes_shared_cap_and_nondefault_calls(self):
        from experimental.managed_client import investigate

        first = self.request(path="parts.txt", max_bytes=65536, max_calls=16)
        args = dict(
            session=first["session"],
            path="lock.txt",
            context=[],
            question="Check the pin",
        )

        def call(name, **request):
            return self.server.call(name, request)

        (second,) = investigate(call, **args, shared_bytes_left=20000)
        self.assertEqual(second["bytes_left"], 20000 - result_size(second))
        self.assertEqual(second["calls_left"], 14)
        with self.assertRaisesRegex(ValueError, "Invalid investigation charge"):
            list(investigate(lambda *a, **k: second, **args, shared_bytes_left=1200))

    def test_direct_ranges_need_a_managed_session(self):
        seed = self.request(
            "discover",
            question="choose",
            read="seed",
            context=[],
            workspace=str(self.fixture.root),
        )
        self.request(
            "check_decision",
            session=seed["session"],
            citations=[["pkg/core.py", 1, 1]],
            reject=True,
        )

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
