"""Path planner contracts, independent of the engineering question keys."""

import unittest
from unittest.mock import patch

from nexa_code.evidence import result_size
from experimental.navigator.passages import plan_passages
from experimental.navigator.search import Location
from experimental.navigator.statement_index import extract
from experimental.tests import test_connect, test_global_search


def owner(path, name, *body):
    lines = [f"def {name}(value):", *("    " + line for line in body)]
    return Location(path, path, name, 1, len(lines)), extract(lines)[1]


class PassagePlanner(unittest.TestCase):
    def setUp(self):
        self.a, a = owner("entry.py", "submit", "return delegate(value)")
        self.b, b = owner(
            "worker.py", "delegate", "refund = value.balance", "return settle(refund)"
        )
        self.c, c = owner("store.py", "settle", "return value")
        self.facts = {self.a: a, self.b: b, self.c: c}
        self.seen = {self.a.path: {1: 0, 2: 0}, self.c.path: {1: 1, 2: 1}}
        self.terms = {"balance", "settle", "refund"}

    def plan(self, *queue, tests=False):
        return list(
            plan_passages(
                self.facts, self.seen, self.terms, tests, [self.a, self.c], queue
            )
        )

    def test_deferred_bridge_connects_inspected_ends(self):
        result = self.plan(self.b)
        self.assertEqual(
            [(x.link, x.source, x.loc, x.start, x.end) for x in result],
            [("call_bridge", 0, self.b, 1, 3)],
        )
        self.seen[self.b.path] = {1: 0, 2: 0, 3: 0}
        self.assertFalse(self.plan(self.b))

    def test_ambiguous_target_and_unrelated_callers_are_not_paths(self):
        other, rows = owner("other.py", "delegate", "return value")
        self.facts[other] = rows
        self.assertFalse(self.plan(self.b))
        del self.facts[other]
        self.facts[self.a] = owner("entry.py", "submit", "return value")[1]
        self.assertFalse(self.plan(self.b))

    def test_visible_gap_cannot_be_repeated_or_bridged_by_clipping(self):
        self.seen[self.b.path] = {2: 0}
        choices = self.plan(self.b)
        self.assertTrue(choices)
        self.assertTrue(all(not x.start <= 2 <= x.end for x in choices))

    def test_test_candidate_requires_test_intent(self):
        t, rows = owner("tests/test_api.py", "test_submit", "assert submit(value)")
        self.facts[t] = rows
        self.assertFalse(self.plan(t))
        self.assertEqual([x.loc for x in self.plan(t, tests=True)], [t])

    def test_long_owners_admit_a_short_budget_alternative(self):
        self.b, rows = owner(
            "worker.py",
            "delegate",
            *["value.tick()"] * 45,
            "refund = value.balance",
            *["value.tick()"] * 12,
            "return settle(refund)",
        )
        self.facts = {
            self.a: self.facts[self.a],
            self.b: rows,
            self.c: self.facts[self.c],
        }
        full, short = self.plan(self.b)
        self.assertLess(short.end - short.start, full.end - full.start)
        self.assertTrue(full.start <= short.start <= 47 <= short.end <= full.end)


class PlannedInspection(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo
    start = test_global_search.GlobalSearch.start

    def test_planned_preserves_connected_under_scope_and_tight_budget(self):
        source = "def refund(value):\n    return value\n" + "".join(
            f"def refund_limit_{i}(value): return value + {i}\n" for i in range(30)
        )
        self.setup_repo(**{"east/pay.py": source, "west/pay.py": source})
        d = self.start(question="How does refund check the value limit?")
        args = dict(
            session=d["session"],
            compact=True,
            refs=[x[1] for x in d["items"]],
            budget=4096,
        )
        old = self.server.call("inspect", args | dict(expand="connected"))
        (self.root / "east/pay.py").write_text("raise RuntimeError('dirty')\n")
        new = self.server.call("inspect", args | dict(expand="planned"))
        self.assertEqual(new["items"], old["items"])
        self.assertEqual(new["sha"], self.sha)
        self.assertNotIn("dirty", str(new))
        self.assertNotIn("west/", str(new))
        with patch(
            "experimental.navigator.connected.plan_passages", side_effect=AssertionError
        ):
            # Compact packing keeps a 32-byte envelope margin even on exact fits.
            cap = result_size(old) + 32
            tight = self.server.call(
                "inspect", args | dict(expand="planned", budget=cap)
            )
            self.assertLessEqual(result_size(tight), cap)
            self.assertEqual(old["items"], tight["items"])

    def test_clipped_requested_reads_match_at_the_same_budget(self):
        self.setup_repo(
            **{
                "east/pay.py": "".join(
                    f"def refund_limit_{i}(value): return value + {i}\n"
                    for i in range(30)
                )
            }
        )
        d = self.start(question="How does refund check the value limit?")
        args = dict(
            session=d["session"],
            compact=True,
            refs=[x[1] for x in d["items"]],
            budget=500,
        )
        old = self.server.call("inspect", args | dict(expand="connected"))
        self.assertLess(len(old["items"]), len(args["refs"]))
        for mode in ("planned", "suggest"):
            self.assertEqual(old, self.server.call("inspect", args | dict(expand=mode)))

    def test_suggestions_reserve_a_read_and_respect_the_call_limit(self):
        from experimental.navigator.structural import Choice

        self.setup_repo(
            **{
                "east/pay.py": "".join(
                    f"def refund_limit_{i}(value): return value + {i}\n"
                    for i in range(30)
                )
            }
        )

        def propose(facts, covered, *args):
            loc = next(
                node for node in facts if node.start not in covered.get(node.path, {})
            )
            yield Choice(loc, loc.start, loc.end, 0, "test_candidate", 1)

        for slots in (2, 3):
            d = self.start(
                question="How does refund check the value limit?", max_calls=slots
            )
            with patch(
                "experimental.navigator.connected.plan_passages", side_effect=propose
            ):
                result = self.server.call(
                    "inspect",
                    dict(
                        session=d["session"],
                        compact=True,
                        refs=[x[1] for x in d["items"]],
                        expand="suggest",
                    ),
                )
            if slots == 2:
                self.assertNotIn("suggestions", result)
                continue
            (offer,) = result["suggestions"]
            self.assertEqual(offer["path"], "east/pay.py")
            (self.root / "east/pay.py").write_text("raise RuntimeError('dirty')\n")
            read = self.server.call(
                "inspect",
                dict(session=d["session"], compact=True, refs=[offer["request"]]),
            )
            self.assertIn("refund_limit_", read["items"][0][3])
            self.assertEqual(read["sha"], self.sha)
