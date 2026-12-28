"""Source reads must stay in the exact committed scope across every follow-up."""

import unittest
from nexa_code.evidence import result_size
from experimental.tests import test_connect


class Directed(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    setup_repo = test_connect.Connected.setup_repo
    git = test_connect.Connected.git

    def seed(self, **kwargs):
        self.setup_repo(
            **{
                "east/core.py": "def settle_fee(amount):\n    return amount - 2\n"
                + "\n" * 3
                + "def approve(amount):\n    return settle_fee(amount)\n",
                "east/tests/test_bill.py": "def test_settle_fee_is_stable():\n    assert settle_fee(4)==2\n",
                "west/tests/test_bill.py": "def test_settle_fee_is_stable():\n    assert settle_fee(4)==99\n",
                "east/more.py": "def invoice():\n    return 11\n",
            }
        )
        return self.server.call(
            "discover",
            dict(
                repo="demo",
                workspace=str(self.root),
                scope="east",
                question="invoice",
                read="seed",
                max_bytes=8192,
            )
            | kwargs,
        )

    def gap(self, page, **args):
        return self.server.call(
            "discover",
            dict(
                session=page["session"], question="How is the fee settled?", read="code"
            )
            | args,
        )

    def test_role_search_scope_and_pin(self):
        page = self.seed()
        state = self.server.sessions[page["session"]]
        self.assertEqual(state.remaining, 8192 - result_size(page))
        self.assertEqual(state.calls_left, 3)
        self.assertEqual({i[0] for i in page["items"]}, {"east/more.py"})
        (self.root / "east/core.py").write_text("raise SystemExit()")
        source = self.gap(page, symbols=["settle_fee"])
        self.assertIn("amount - 2", source["items"][0][3])
        test = self.gap(page, read="test", symbols=["settle_fee"])
        self.assertEqual(test["items"][0][0], "east/tests/test_bill.py")
        self.assertEqual(test["sha"], page["sha"])
        self.assertEqual(
            state.remaining, 8192 - sum(map(result_size, [page, source, test]))
        )
        self.assertFalse(self.gap(page, read="before", at=0)["items"])
        with self.assertRaises(ValueError):
            self.gap(page)

    def test_invalid_and_exhausted(self):
        page = self.seed(max_calls=1)
        self.assertEqual(self.server.sessions[page["session"]].calls_left, 0)
        with self.assertRaises(ValueError):
            self.gap(page)

    def test_adjacency_and_reject_mixed_arguments(self):
        page = self.seed()
        s = self.server.sessions[page["session"]]
        start = (s.remaining, s.calls_left)
        for kw in [
            dict(read="seed"),
            dict(scope="west"),
            dict(at=-1),
            dict(at=False),
            dict(read="before"),
            dict(budget=s.remaining + 1),
            dict(read="test", compact=True),
        ]:
            with self.assertRaises(ValueError):
                self.gap(page, **kw)
        self.assertEqual(start, (s.remaining, s.calls_left))
        source = self.gap(page, symbols=["settle_fee"])
        self.assertIn(
            "def approve",
            self.gap(page, read="after", at=len(page["items"]))["items"][0][3],
        )
        self.assertEqual(len(source["items"]), 1)

    def test_find_uses_only_an_opened_file_and_skips_previous_ranges(self):
        page = self.seed(max_calls=6)
        self.gap(page, symbols=["core.settle_fee"])
        args = dict(read="find", at=len(page["items"]), literal="def approve(")
        (self.root / "east/core.py").write_text("def approve(): return 'dirty'")
        match = self.gap(page, **args)
        self.assertEqual(match["items"][0][0], "east/core.py")
        self.assertIn("return settle_fee(amount)", match["items"][0][3])
        self.assertNotIn("dirty", match["items"][0][3])
        self.assertEqual(self.gap(page, **args)["items"], [])
        for invalid in (
            dict(literal="\n"),
            dict(literal="x" * 257),
            dict(at="../west/file.py"),
            dict(read="code"),
        ):
            with self.assertRaises(ValueError):
                self.gap(page, **(args | invalid))

    def test_does_not_replace_missing_symbol_with_unrelated_match(self):
        page = self.seed()
        missing = self.gap(page, symbols=["absent.settle_fee"])
        self.assertEqual(missing["items"], [])
        self.assertIn("gap", missing)

    def test_client_logs_before_read_and_rejects_out_of_range_citations(self):
        from experimental.directed_reads import Investigation

        self.seed()
        log = []

        def call(name, args):
            if "session" in args:
                self.assertEqual(log[-1]["reason"], args["question"])
            if "context" in args:
                self.assertEqual(args.pop("context"), [])
            return self.server.call(name, args)

        client = Investigation(
            call,
            log.append,
            "invoice",
            repo="demo",
            workspace=str(self.root),
            scope="east",
            max_bytes=8192,
        )
        offset = len(client.excerpts)
        client.decide("Which fee is subtracted?", read="code", symbols=["settle_fee"])
        self.assertEqual(
            client.remaining, self.server.sessions[client.pin["session"]].remaining
        )
        self.assertIn("2     return amount - 2", client.numbered(offset)[0]["source"])
        self.assertEqual(client.cite(offset, 2, 2), ["east/core.py", 2, 2])
        for ref in [(offset, 1, 3), (offset, 0, 2), (-1, 1, 2), (True, 1, 2)]:
            with self.assertRaises(ValueError):
                client.cite(*ref)
        client.decide("The deduction is visible")
        self.assertEqual([x["action"] for x in log], ["code", "stop"])
        with self.assertRaises(ValueError):
            client.decide("Continue after stop", read="test")
