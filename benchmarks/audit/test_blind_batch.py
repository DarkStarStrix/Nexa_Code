"""Synthetic messages only. No model session, service or grading key."""

from collections import deque
import unittest
from unittest.mock import patch

from benchmarks.audit.blind_batch import review_wave


class FakeClient:
    def __init__(self):
        self.sent = []
        self.inbox = deque()
        self.started = []

    def start(self, tools, *, model):
        self.model = model
        self.tid = f"thread-{len(self.started)}"
        self.started.append((self.tid, tools))

    def send(self, message):
        self.sent.append(message)
        tid = message["params"]["threadId"]
        turn = "turn-" + tid
        self.inbox.appendleft(dict(id=message["id"], result=dict(turn=dict(id=turn))))

    def read(self):
        return self.inbox.popleft()

    def reply(self, i):
        tid = f"thread-{i}"
        turn = "turn-" + tid
        params = dict(threadId=tid, turnId=turn)
        self.inbox.extend(
            [
                dict(
                    method="item/completed",
                    params=dict(
                        **params, item=dict(type="agentMessage", text=f"review-{i}")
                    ),
                ),
                dict(
                    method="thread/tokenUsage/updated",
                    params=dict(**params, tokenUsage=dict(total=i)),
                ),
                dict(
                    method="turn/completed",
                    params=dict(threadId=tid, turn=dict(id=turn, status="completed")),
                ),
            ]
        )


class ReviewBatchTest(unittest.TestCase):
    def test_out_of_order_and_separate_waves(self):
        client, seen, results = FakeClient(), set(), []
        for first in (0, 4):
            for i in (first + 2, first, first + 3, first + 1):
                client.reply(i)
            jobs = {j: f"packet-{j}" for j in range(first, first + 4)}
            review_wave(
                client,
                jobs,
                "model",
                seen,
                lambda *row: results.append(row),
                first_request=10 + first,
            )
        self.assertEqual(len(seen), 8)
        self.assertTrue(all(not tools for _, tools in client.started))
        self.assertEqual(len(results), 8)
        for key, tid, turn, text, usage, start, end in results:
            self.assertEqual(
                (tid, turn, text, usage),
                (f"thread-{key}", f"turn-thread-{key}", f"review-{key}", key),
            )
            self.assertLessEqual(start, end)
            sent = client.sent[key]["params"]
            self.assertEqual(sent["threadId"], tid)
            self.assertEqual(sent["input"], [dict(type="text", text=f"packet-{key}")])

    def test_fail_closed_on_foreign_or_invalid_frames(self):
        for change in (
            lambda c: c.inbox[0]["params"].update(threadId="other"),
            lambda c: c.inbox[0]["params"].update(turnId="other"),
            lambda c: c.inbox[1]["params"].update(turnId="stale"),
            lambda c: c.inbox[0]["params"]["item"].update(type="commandExecution"),
            lambda c: c.inbox[2]["params"]["turn"].update(status="failed"),
            lambda c: c.inbox[2]["params"]["turn"].update(id="other"),
            lambda c: c.inbox.appendleft(dict(method="item/tool/call", id=7)),
            lambda c: c.inbox.appendleft(dict(id=90, error={})),
        ):
            client, results = FakeClient(), []
            client.reply(0)
            change(client)
            with self.subTest(change=change), self.assertRaises(ValueError):
                review_wave(
                    client,
                    {1: "a"},
                    "model",
                    set(),
                    lambda *x: results.append(x),
                    first_request=10,
                )
            self.assertEqual(results, [])

    def test_reused_identity_and_timeout(self):
        client = FakeClient()
        with self.assertRaises(ValueError):
            review_wave(client, {1: "a"}, "model", {"thread-0"}, None, first_request=10)
        self.assertEqual(client.sent, [])
        with (
            patch(
                "benchmarks.audit.blind_batch.monotonic_ns",
                side_effect=[0, 1, 2_000_000_000],
            ),
            self.assertRaises(TimeoutError),
        ):
            review_wave(
                FakeClient(),
                {1: "a"},
                "model",
                set(),
                None,
                first_request=10,
                seconds=1,
            )

    def test_partial_results_persist_on_later_error(self):
        client, results = FakeClient(), []
        client.reply(1)
        client.reply(0)
        client.inbox[-1]["params"]["turn"]["status"] = "failed"
        with self.assertRaises(ValueError):
            review_wave(
                client,
                {0: "a", 1: "b"},
                "model",
                set(),
                lambda *x: results.append(x[0]),
                first_request=10,
            )
        self.assertEqual(results, [1])
