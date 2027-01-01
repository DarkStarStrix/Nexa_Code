"""Challenge the exposed mixed-workload checks without opening private fixtures."""

from unittest import TestCase
from .reliability import CAP, REQUIRED, anchor, check_packet, check_page, probe, report
from benchmarks.runner import wire


class ReliabilityChecks(TestCase):
    def setUp(self):
        self.lines = [b"# x", b"def call():", b"    return 1"]
        self.items = [["module.py", 1, 3, b"\n".join(self.lines).decode()]]
        self.page = dict(items=self.items, state="ready", gaps=[])
        self.coords = {("module.py", i) for i in (1, 2, 3)}

    def test_source_literal_and_repetition(self):
        opened = set()
        check_page(self.page, opened, lambda path: self.lines)
        self.assertEqual(opened, self.coords)
        self.assertEqual(anchor(self.items), (0, 2))
        with self.assertRaisesRegex(ValueError, "Repeated"):
            check_page(self.page, opened, lambda path: self.lines)
        with self.assertRaisesRegex(ValueError, "differs"):
            check_page(
                self.page, set(), lambda path: self.lines[:2] + [b"    return 2"]
            )

    def test_packet_requires_opened_coordinates(self):
        plan = dict(
            required_outcomes=REQUIRED,
            question="Q",
            packet="id",
            ranges=[["A", "module.py", 1, 3]],
        )
        check_packet(plan, self.coords, "Q")
        with self.assertRaisesRegex(ValueError, "Unopened"):
            check_packet(plan, self.coords - {("module.py", 2)}, "Q")
        with self.assertRaisesRegex(ValueError, "Missing"):
            check_packet(plan, self.coords, "different")

    def test_missing_link_is_visible_and_a_bad_ledger_counts(self):
        events = []
        left = CAP

        def call(name, **kwargs):
            nonlocal left
            op = events[-1]["op"]
            common = dict(
                repo="repo",
                sha="sha",
                scope="",
                calls_left=8 - len(events),
                bytes_left=0,
            )
            if op == "seed":
                page = dict(**common, session="id", **self.page)
            elif op == "test":
                page = dict(
                    **common,
                    session="id",
                    state="partial",
                    items=[],
                    gaps=["no_static_link"],
                )
            else:
                return dict(**common, packet="fake"), 3
            page["bytes_left"] = left - len(wire(page)) - 4
            left = page["bytes_left"]
            return page, 1

        probe(call, "repo", "sha", "Q", "test", lambda path: self.lines, events)
        result = report([dict(events=events)])
        self.assertEqual(result["total"]["attempts"], 3)
        self.assertEqual(result["total"]["failures"], 1)
        self.assertEqual(result["edge_gaps"], {"no_static_link": 1})
        self.assertEqual(result["by_operation"]["packet"]["failures"], 1)
        self.assertIn("ValueError: Invalid response ledger", result["failures"])

    def test_only_opened_source_can_improve_exact_coverage(self):
        from .review_reliability import summarize

        keys = {
            "g": {
                "k": {
                    "pins": [["a.py", 1, "call()"], ["b.py", 3, "return 1"]],
                    "support": [],
                }
            }
        }

        def event(op, **page):
            return dict(op=op, ok=True, ms=10, reply=page)

        seed = event("seed", items=[["a.py", 1, 1, "call()"]])
        link = event("callees", items=[], links=[{"site": ["b.py", 3]}])
        labels = event("packet", ranges=[["A", "a.py", 1, 1]])
        rows = [dict(group="g", key="k", events=[seed, link, labels])]
        result = summarize(rows, keys)
        self.assertEqual(result["source_requests"], 2)
        self.assertEqual(result["totals"]["after_pins"], 1)
        self.assertEqual(result["totals"]["after_complete"], 0)
        link["reply"]["items"].append(["b.py", 3, 3, "return 1"])
        self.assertEqual(summarize(rows, keys)["totals"]["after_complete"], 1)

    def test_work_limit_and_unresolved_binding_do_not_double_count(self):
        from .review_reliability import summarize

        keys = {"g": {"k": {"pins": [["a.py", 1, "a"]], "support": []}}}
        edge = dict(
            op="callees",
            ok=True,
            ms=7,
            reply=dict(items=[], gaps=["work_cap", "unresolved_binding"]),
        )
        failed = dict(op="seed", ok=False, ms=11)
        rows = [
            dict(group="g", key="k", events=[edge]),
            dict(group="g", key="k", events=[failed]),
        ]
        result = summarize(rows, keys)
        self.assertEqual(result["totals"]["no_link_at_work_cap"], 1)
        self.assertEqual(result["totals"]["no_link_with_unresolved_binding"], 0)
        self.assertEqual(result["totals"]["after_pins"], 0)
        self.assertEqual(result["source_p95_ms"], 11)
