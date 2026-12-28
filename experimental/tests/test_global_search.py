"""Independent role search, scoped pagination and excerpt preservation."""

import unittest
from unittest.mock import patch

from nexa_code.evidence import result_size
from experimental.tests import test_connect


class GlobalSearch(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo

    def start(self, **opts):
        return self.server.call(
            "discover",
            dict(
                repo="demo",
                workspace=str(self.root),
                scope="east",
                compact=True,
                question="Which regression assertion checks the ledger refund amount limit?",
                max_bytes=65536,
                max_calls=32,
                limit=8,
                budget=4096,
            )
            | opts,
        )

    def fixture(self):
        self.setup_repo(
            **{
                "east/ledger.py": "".join(
                    f"def ledger_refund_amount_limit_{n}(amount): return amount < {n}\n"
                    for n in range(72)
                ),
                "east/tests/test_limits.py": "def test_refund():\n    amount = 20\n    assert ledger.refund(amount) is False\n",
                "west/tests/test_limits.py": "def test_ledger_refund_amount_limit(): assert False\n",
            }
        )

    def test_separate_test_candidates_beyond_first_32_and_cursor_replay(self):
        self.fixture()
        with patch(
            "experimental.navigator.global_search._rank", side_effect=AssertionError
        ):
            d = self.start()
        self.assertEqual({x[0] for x in d["items"]}, {"east/ledger.py"})
        args = dict(
            session=d["session"],
            compact=True,
            question="Which regression assertion checks the ledger refund amount limit?",
            limit=8,
            budget=4096,
        )
        first = self.server.call("discover", args | dict(offset=d["next_offset"]))
        self.assertEqual(
            first, self.server.call("discover", args | dict(offset=d["next_offset"]))
        )
        self.assertIn("test_refund", [x[4] for x in first["items"]])
        rows = d["items"] + first["items"]
        while "next_offset" in first:
            first = self.server.call(
                "discover", args | dict(offset=first["next_offset"])
            )
            rows.extend(first["items"])
        self.assertEqual(len(rows), 73)
        self.assertEqual(len({x[1] for x in rows}), len(rows))
        self.assertTrue(all(x[0].startswith("east/") for x in rows))

    def test_automatic_test_read_is_additive_and_pinned(self):
        self.fixture()
        d = self.start()
        (self.root / "east/tests/test_limits.py").write_text(
            "def test_refund(): raise RuntimeError\n"
        )
        args = dict(
            session=d["session"],
            refs=[x[1] for x in d["items"]],
            compact=True,
            budget=4096,
        )
        old = self.server.call("inspect", args)
        new = self.server.call("inspect", args | dict(expand="flow"))
        self.assertEqual(old["items"], new["items"])
        self.assertLessEqual(result_size(new), 4096)
        leads = [
            x
            for x in new.get("expansion", {}).get("items", [])
            if x["match"] == "global_test"
        ]
        self.assertEqual([x["path"] for x in leads], ["east/tests/test_limits.py"])
        self.assertIn("assert ledger.refund", leads[0]["text"])
        self.assertEqual(new["expansion"]["coverage"], "lexical_candidates_only")

    def test_symbol_or_plain_inspection_never_invokes_secondary_search(self):
        self.fixture()
        with patch(
            "experimental.navigator.global_search._rank", side_effect=AssertionError
        ):
            d = self.start(symbols=["east.ledger.ledger_refund_amount_limit_1"])
            self.server.call(
                "inspect",
                dict(
                    session=d["session"],
                    refs=[r[1] for r in d["items"]],
                    compact=True,
                    expand="flow",
                ),
            )
            d = self.start()
            self.server.call(
                "inspect",
                dict(
                    session=d["session"], refs=[r[1] for r in d["items"]], compact=True
                ),
            )

    def test_recovery_is_explicit_and_keeps_flow_reads(self):
        from experimental.navigator.corroboration import corroborated

        self.fixture()
        d = self.start()
        args = dict(
            session=d["session"],
            refs=[x[1] for x in d["items"]],
            compact=True,
            budget=4096,
        )
        with patch(
            "experimental.navigator.global_search.corroborated", wraps=corroborated
        ) as search:
            flow = self.server.call("inspect", args | dict(expand="flow"))
            search.assert_not_called()
            result = self.server.call("inspect", args | dict(expand="recover"))
            search.assert_called_once()
        self.assertEqual(flow["items"], result["items"])
        self.assertLessEqual(result_size(result), 4096)
        extra = result["expansion"]["items"]
        self.assertLessEqual(len(extra), 4)
        self.assertTrue(all(row in extra for row in flow["expansion"]["items"]))
        self.assertTrue(all(x["path"].startswith("east/") for x in extra))
        with self.assertRaises(ValueError):
            self.server.call("inspect", args | dict(compact=False, expand="recover"))

    def test_table_values_corroborate_a_second_test_in_the_pinned_tree(self):
        self.setup_repo(
            **{
                "east/ledger.py": "def refund(amount): return amount < 12\n",
                "east/tests/test_status.py": (
                    "def test_ledger_refund_limit():\n    assert refund(2)\n"
                    "@pytest.mark.parametrize('value', ['declined','accepted'])\n"
                    "def test_ledger_refund_status(value):\n    assert ledger_status(value)\n"
                    + "".join(
                        f"def test_ledger_refund_{n}(): assert refund({n})\n"
                        for n in range(15)
                    )
                ),
            }
        )
        d = self.start(
            question="Which ledger refund status test checks declined and accepted values?"
        )
        self.assertIn("test_ledger_refund_status", [r[4] for r in d["items"]])
        (self.root / "east/tests/test_status.py").write_text("# dirty")
        args = dict(
            session=d["session"],
            refs=[x[1] for x in d["items"]],
            compact=True,
            budget=4096,
        )
        result = self.server.call("inspect", args | dict(expand="recover"))
        tables = [x for x in result["expansion"]["items"] if x["match"] == "test_input"]
        self.assertEqual([x["start"] for x in tables], [3])
        self.assertIn("'declined','accepted'", tables[0]["text"])


class ContinuationAndReads(unittest.TestCase):
    def test_module_alias_requires_independent_word_and_stable_resume(self):
        from experimental.navigator.global_search import Discovery
        from experimental.navigator.search import Location, words

        question = "Which North Star handler controls address validation?"
        paths = ["seed", "other", "ns_wrong", "ns_handler", "validated_address"]
        nodes = [Location(f"x/{p}.py", "blob", "work", 1, 2) for p in paths]
        plan = Discovery(nodes[:1], words(question), question)
        plan.result = (), (nodes[1], nodes[3])
        matches = [(n, "definition") for n in nodes]
        self.assertEqual(plan.module_matches(nodes), {nodes[3].path, nodes[4].path})
        rows = plan.resume(None, matches, 1, 1, 1)
        self.assertEqual([n for n, _ in rows], [nodes[i] for i in (0, 3, 4, 1, 2)])
        self.assertEqual(rows, plan.resume(None, matches, 1, 2, 1))

    def test_other_test_does_not_satisfy_missing_error_assertion(self):
        from experimental.navigator.corroboration import _signals, _probe
        from experimental.navigator.search import Location

        impl = Location("orders.py", "a", "refund", 1, 2)
        other = Location("tests/test_orders.py", "b", "test_order", 1, 2)
        target = Location(other.path, "b", "test_refund", 4, 5)
        rows = [
            [0, 1, 2, 'def refund():\n    return "refund_denied"', "utf-8"],
            [1, 1, 2, "def test_order():\n    assert order()", "utf-8"],
        ]
        signals = _signals([("a", impl), ("b", other)], rows, {"items": []})

        def probe(value):
            lines = [b""] * 3 + [
                b"def test_refund():",
                f'    assert refund() == "{value}"'.encode(),
            ]
            return _probe(target, lines, {"refund"}, False, signals)

        self.assertIsNone(probe("refund_pending"))
        self.assertEqual(probe("refund_denied")[1:], (0, 4, 5))
        self.assertNotIn(4, signals[-1][other.path])

    def test_corroboration_does_not_repeat_a_covered_window(self):
        from experimental.navigator.corroboration import _signals, _probe
        from experimental.navigator.search import Location

        target = Location("routing.py", "a", "limit_rate", 1, 2)
        origins = [
            ("a", Location("client.py", "b", "open", 1, 1)),
            ("b", Location("client.py", "b", "close", 2, 2)),
        ]
        rows = [[i, i + 1, i + 1, "return limit_rate(x)", "utf-8"] for i in range(2)]
        lines = [b"def limit_rate(x):", b"    return x < 3"]

        def probe(items):
            return _probe(
                target,
                lines,
                {"limit", "rate"},
                False,
                _signals(origins, rows, {"items": items}),
            )

        self.assertEqual(probe([])[1:], (0, 1, 2))
        self.assertIsNone(
            probe(
                [
                    dict(
                        input=0,
                        path=target.path,
                        name=target.name,
                        start=1,
                        end=2,
                        text="\n".join(x.decode() for x in lines),
                    )
                ]
            )
        )

    def test_receiver_pair_needs_a_named_owner_and_method_body_evidence(self):
        import ast
        from types import SimpleNamespace
        from experimental.navigator.corroboration import _receiver_pair
        from experimental.navigator.search import Location

        body = (
            "class Ledger:\n"
            "    def __init__(self): pass\n"
            "    def apply(self):\n"
            "        return debit_amount()\n"
            "def checkout(ledger):\n"
            "    return ledger.apply()\n"
        )
        src = SimpleNamespace(tree=ast.parse(body), lines=body.encode().splitlines())
        session = SimpleNamespace(_read=lambda loc: src)
        origin = Location("order.py", "a", "Ledger.__init__", 2, 2)
        caller = Location("order.py", "a", "checkout", 5, 6)
        method = Location("order.py", "a", "Ledger.apply", 3, 4)

        def pairs(terms):
            return list(
                _receiver_pair(
                    session, [("a", origin)], [caller, method], {"order.py": {2}}, terms
                )
            )

        self.assertEqual(pairs({"ledger", "rate", "charge"}), [])
        self.assertEqual(pairs({"debit", "amount"}), [])
        pair = pairs({"ledger", "debit", "amount"})
        self.assertEqual([x[4] for x in pair], [caller, method])
