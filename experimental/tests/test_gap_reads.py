"""Check choice provenance and the byte boundary of a real compact read."""

import unittest
from unittest.mock import patch

from experimental.flow_reads import gap_request, window_request
from experimental.navigator.structural import Choice
from experimental.tests import test_connect, test_global_search
from nexa_code.evidence import result_size


class GapReads(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo
    start = test_global_search.GlobalSearch.start

    def fixture(self):
        self.setup_repo(
            **{
                "east/pay.py": "".join(
                    f"def refund_limit_{i}(value): return value + {i}  # "
                    + "threshold " * 7
                    + "\n"
                    for i in range(30)
                )
            }
        )

    def test_only_preview_is_removed_and_offsets_keep_the_same_projection(self):
        self.fixture()
        args = dict(question="How does refund check the value limit?", budget=1080)
        old = self.start(**args)
        new = self.start(**args, addresses_only=True)
        self.assertEqual(old["next_offset"], new["next_offset"])
        self.assertEqual([x[:6] + x[7:] for x in old["items"]], new["items"])
        self.assertEqual(window_request(old)["refs"], window_request(new)["refs"])
        self.assertLess(result_size(new), result_size(old))
        resume = dict(
            args, session=new["session"], compact=True, offset=new["next_offset"]
        )
        with self.assertRaisesRegex(ValueError, "Continue"):
            self.server.call("discover", resume)
        page = self.server.call("discover", dict(resume, addresses_only=True))
        self.assertTrue(page["items"])
        self.assertNotIn("preview", page["columns"])

    def test_addresses_cannot_reinterpret_passages_or_verbose_rows(self):
        self.fixture()
        for opts in (dict(compact=False), dict(passages=True), dict(addresses_only=1)):
            with self.assertRaises(ValueError):
                self.start(**(dict(addresses_only=True) | opts))

    def test_saved_bytes_fund_follow_up_at_same_total_cap(self):
        self.fixture()
        args = dict(question="How does refund check the value limit?", budget=2400)

        def reserve(page):
            return dict(window_request(page), expand="suggest")

        def nominate(facts, covered, *args):
            loc = next(n for n in facts if n.start not in covered[n.path])
            yield Choice(loc, loc.start, loc.end, 0, "shared_callee", 1)

        baseline = self.start(**args)
        first = self.server.call("inspect", dict(reserve(baseline), expand="connected"))
        cap = result_size(baseline) + result_size(first) + 300
        with patch(
            "experimental.navigator.connected.plan_passages", side_effect=nominate
        ):
            old = self.start(**args, max_bytes=cap)
            new = self.start(**args, max_bytes=cap, addresses_only=True)
            before = self.server.call("inspect", reserve(old))
            after = self.server.call("inspect", reserve(new))
        self.assertNotIn("suggestions", before)
        self.assertEqual(before["items"], after["items"])
        log = []
        follow = gap_request(
            new,
            after,
            reason="Check the deferred refund limit.",
            choices=[0],
            record=log.append,
        )
        self.assertEqual(log[0]["action"], "read")
        last = self.server.call("inspect", follow)
        self.assertEqual(len(last["items"]), 1)
        self.assertLessEqual(sum(map(result_size, (new, after, last))), cap)
        self.assertEqual(last["sha"], self.sha)

    def test_stop_does_not_issue_a_read_and_invalid_choices_fail_closed(self):
        self.fixture()
        page = self.start(
            question="How does refund check the value limit?", addresses_only=True
        )
        response = self.server.call("inspect", window_request(page))
        log = []

        def request(indices, reason="Requested guard visible.", **overrides):
            return gap_request(
                page,
                response | overrides,
                choices=indices,
                reason=reason,
                record=log.append,
            )

        self.assertIsNone(request([]))
        self.assertEqual(log[0]["action"], "stop")
        for bad in ([True], [-1], [0]):
            with self.assertRaises(ValueError):
                request(bad)
        for bad in (
            {"reason": " "},
            {"scope": "west"},
            {"session": "other"},
            {"sha": "0" * 40},
        ):
            with self.assertRaises(ValueError):
                request([], **bad)
        self.assertEqual(len(log), 1)


class TestSetupLeads(unittest.TestCase):
    def test_prefix_of_same_clipped_assertion_only(self):
        from experimental.flow_reads import test_setup_leads

        d = {"items": [["east/test_pay.py", "ref", 1, 24, "test_refund"]]}
        offer = dict(
            path="east/test_pay.py",
            name="test_refund",
            match="test_candidate",
            request=dict(end=12),
        )
        r = dict(
            items=[[0, 13, 13, "    assert paid == 0", "utf-8"]],
            suggestions=[
                offer,
                offer | {"path": "west/test_pay.py"},
                offer | {"name": "test_other"},
                offer | {"request": {"end": 11}},
                offer | {"match": "shared_callee"},
            ],
        )
        self.assertEqual(list(test_setup_leads(d, r)), [0])
        r["items"][0][3] = "def test_refund():\n    assert paid == 0"
        self.assertEqual(list(test_setup_leads(d, r)), [])
        r["items"][0][3] = "    return total"
        self.assertEqual(list(test_setup_leads(d, r)), [])
