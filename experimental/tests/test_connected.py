"""Statement ownership and connected inspection on an isolated Git snapshot."""

import unittest
from unittest.mock import patch

from experimental.navigator.connected import Choice, _choices, _edges, _opens_gap
from experimental.navigator.projection import Prepared
from experimental.navigator.search import Location
from experimental.navigator.statement_index import extract, lookup
from experimental.prepare import prepare
from experimental.tests import test_connect, test_global_search
from nexa_code.evidence import result_size


class Statements(unittest.TestCase):
    def test_nested_owners_and_multiline_guard(self):
        facts = extract(
            [
                "MAX_DELAY = 3",
                "async def launch(value):",
                "    delay = compute(value)",
                "    if (delay >",
                "        MAX_DELAY):",
                "        raise RuntimeError(reason(delay))",
                "    def inner():",
                "        return other(value)",
                "    return delay",
            ]
        )
        self.assertEqual(set(facts), {0, 2, 7})
        self.assertEqual(facts[0][0].writes, ["MAX_DELAY"])
        bind, guard, effect, returned = facts[2]
        self.assertEqual(bind.calls, ["compute"])
        self.assertEqual((guard.start, guard.end, guard.calls), (4, 5, []))
        self.assertEqual(effect.parent, 4)
        self.assertEqual(effect.calls, ["RuntimeError", "reason"])
        self.assertEqual(returned.reads, ["delay"])
        self.assertEqual(facts[7][0].calls, ["other"])

    def test_no_hidden_or_ambiguous_call(self):
        caller = Location("app.py", "a", "run", 1, 4)
        helper = Location("one.py", "b", "load", 1, 2)
        other = Location("two.py", "c", "load", 1, 2)
        facts = {
            caller: extract(["def run():", "    return (", "        load()", "    )"])[
                1
            ],
            helper: [],
        }
        calls, *_ = _edges(facts, {"app.py": {2: 0}}, set())
        self.assertNotIn("load", calls)
        full = {"app.py": dict.fromkeys(range(1, 5), 0)}
        self.assertIn("load", _edges(facts, full, set())[0])
        self.assertNotIn("load", _edges(facts | {other: []}, full, set())[0])

    def test_short_return_can_lead_to_named_delegate(self):
        lines = [
            "def persist(value):",
            "    return pack(value)",
            "def pack(value):",
            "    return serialize(value)",
            "def serialize(value):",
            "    return str(value)",
        ]
        nodes = [
            Location("app.py", "oid", name, i, i + 1)
            for name, i in zip(("persist", "pack", "serialize"), (1, 3, 5))
        ]
        index = {("oid", k): rows for k, rows in extract(lines).items()}
        result = list(_choices(nodes, index, {"app.py": {2: 0}}, {"serialize"}, False))
        self.assertEqual(
            [(x.link, x.loc.name) for x in result],
            [("called_body", "pack"), ("delegated_return", "serialize")],
        )

    def test_test_call_must_connect_the_branch_to_the_assignment(self):
        loc = Location("jobs.py", "a", "submit", 1, 5)
        lead = Choice(loc, 2, 5, 0, "test_target", 9)
        for condition, expected in (("available", True), ("maintenance", False)):
            rows = extract(
                [
                    "def submit(job):",
                    "    available = capacity(job)",
                    f"    if not {condition}:",
                    "        raise RuntimeError('rejected')",
                    "    return job",
                ]
            )[1]
            with self.subTest(condition=condition):
                self.assertEqual(
                    _opens_gap(lead, rows, {}, {"capacity", "available", "job"}, set()),
                    expected,
                )

    def test_repeated_topics_do_not_reopen_a_local_branch(self):
        loc = Location("jobs.py", "a", "submit", 1, 4)
        lead = Choice(loc, 3, 4, 0, "local_effect", 12)
        rows = extract(
            [
                "def submit(job):",
                "    available = capacity(job)",
                "    if not available:",
                "        raise RuntimeError('queue overflow')",
            ]
        )[1]
        seen = {2: 0}
        self.assertFalse(_opens_gap(lead, rows, seen, {"available", "job"}, set()))
        self.assertTrue(_opens_gap(lead, rows, seen, {"queue", "overflow"}, set()))

    def test_shadowed_module_limit_is_not_a_binding(self):
        for override in ["MAX_BATCH = 8", "    MAX_BATCH = 4"]:
            lines = [
                "MAX_BATCH = 2",
                "def check(batch):",
                "    if batch > MAX_BATCH:",
                "        raise ValueError('batch')",
            ]
            lines.insert(1 if override[0] == "M" else 2, override)
            index = {("oid", k): rows for k, rows in extract(lines).items()}
            loc = Location(
                "app.py", "oid", "check", lines.index("def check(batch):") + 1, 5
            )
            result = _choices([loc], index, {}, {"batch", "limit"}, False)
            self.assertNotIn("module_bound", [x.link for x in result])


class ConnectedInspection(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo
    start = test_global_search.GlobalSearch.start

    def fixture(self, competitors=20):
        source = (
            "MAX_BATCH = 73\n"
            "def validate_batch(batch):\n"
            "    if batch > MAX_BATCH:\n"
            "        raise ValueError('invalid batch')\n"
            "    return batch\n"
        )
        # Supplying competing definitions moves the constant off page one.
        source += "".join(
            f"def batch_limit_{i}(): return {i}\n" for i in range(competitors)
        )
        self.setup_repo(
            **{"east/limits.py": source, "west/limits.py": source.replace("73", "92")}
        )
        d = self.start(question="What is the batch limit in validate batch?")
        return dict(
            session=d["session"],
            refs=[r[1] for r in d["items"]],
            compact=True,
            budget=4096,
        )

    def test_already_read_constant_is_not_duplicated(self):
        args = self.fixture(competitors=0)
        new = self.server.call("inspect", args | dict(expand="connected"))
        self.assertTrue(any("MAX_BATCH = 73" in row[3] for row in new["items"]))
        self.assertFalse(new.get("expansion", {}).get("items"))

    def test_adds_only_unread_pinned_limit_after_existing_reads(self):
        args = self.fixture()
        (self.root / "east/limits.py").write_text("MAX_BATCH = 500\n")
        old = self.server.call("inspect", args | dict(expand="recover"))
        new = self.server.call("inspect", args | dict(expand="connected"))
        self.assertEqual(old["items"], new["items"])
        self.assertEqual(new["sha"], self.sha)
        self.assertFalse(any("MAX_BATCH = 73" in row[3] for row in old["items"]))
        leads = new["expansion"]["items"]
        previous = old.get("expansion", {}).get("items", [])
        self.assertEqual(previous, leads[: len(previous)])
        self.assertEqual(
            [(x["path"], x["text"]) for x in leads[len(previous) :]],
            [("east/limits.py", "MAX_BATCH = 73")],
        )
        self.assertEqual(new["expansion"]["coverage"], "lexical_candidates_only")
        self.assertLessEqual(result_size(new), 4096)
        self.assertEqual(
            new, self.server.call("inspect", args | dict(expand="connected"))
        )

    def test_reuse_and_wrong_stamp(self):
        self.fixture()
        self.assertTrue(prepare(self.cfg, repo="demo", sha=self.sha)["reused"])
        path = next(self.base.glob("fixture.sqlite.navigator-v*-*.sqlite"))
        with self.assertRaisesRegex(ValueError, "Projection changed"):
            lookup(Prepared(path, "different"), [])

    def test_no_extra_search_for_repeated_or_explicit_refs(self):
        args = self.fixture()
        with patch(
            "experimental.navigator.connected.lookup", side_effect=AssertionError
        ):
            self.server.call(
                "inspect", args | dict(expand="connected", refs=args["refs"] * 2)
            )
            d = self.start(symbols=["east.limits.validate_batch"])
            self.assertTrue(d["items"])
            self.server.call(
                "inspect",
                args
                | dict(
                    expand="connected", session=d["session"], refs=[d["items"][0][1]]
                ),
            )

    def test_tight_budget_retains_requested_evidence(self):
        args = self.fixture()
        old = self.server.call("inspect", args | dict(expand="recover"))
        cap = result_size(old) + 40
        with patch(
            "experimental.navigator.connected.lookup", side_effect=AssertionError
        ):
            new = self.server.call(
                "inspect", args | dict(budget=cap, expand="connected")
            )
        self.assertEqual(old["items"], new["items"])
        self.assertLessEqual(result_size(new), cap)

    def test_failed_preparation_does_not_publish_a_partial_projection(self):
        self.fixture()
        original = next(self.base.glob("fixture.sqlite.navigator-v*-*.sqlite"))
        prior = original.read_bytes()
        from nexa_code.index import build_index

        (self.root / "east/limits.py").write_text("MAX_BATCH = 9\n")
        self.git("commit", "-am", "new snapshot")
        sha = self.git("rev-parse", "HEAD").decode().strip()
        build_index(self.cfg, "demo", sha)
        with patch(
            "experimental.navigator.projection.build_statements",
            side_effect=ValueError("missing range"),
        ):
            with self.assertRaisesRegex(ValueError, "missing range"):
                prepare(self.cfg, repo="demo", sha=sha)
        self.assertEqual(
            list(self.base.glob("fixture.sqlite.navigator-v*-*.sqlite")), [original]
        )
        self.assertEqual(original.read_bytes(), prior)
        self.assertFalse(prepare(self.cfg, repo="demo", sha=sha)["reused"])
