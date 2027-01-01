"""Synthetic messages only. No model session, service or grading key."""

from collections import deque
import unittest
from unittest.mock import patch

from benchmarks.audit.blind_batch import answer_wave, matched_wave, review_wave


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
        if "result" in message:
            return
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
    def test_only_acknowledged_last_answer_can_be_charged_as_timeout(self):
        jobs = {(q, a): q for q in ("one", "two") for a in ("managed", "git", "stable")}
        for mode in ("expired", "early", "pending", "inflight", "multiple", "eof"):
            client, completed, expired, calls = FakeClient(), [], [], []
            for i in range(4 if mode == "multiple" else 5):
                client.reply(i)
            if mode == "pending":
                client.send = lambda message: None
                client.inbox.clear()
            else:
                call = self.call(5)
                client.inbox.append(call)
                if mode != "inflight":
                    client.inbox.append(
                        dict(
                            method="item/completed",
                            params=dict(
                                **call["params"],
                                item=dict(
                                    type="dynamicToolCall", tool="source", id="query-5"
                                ),
                            ),
                        )
                    )
            clock = 100

            def read():
                nonlocal clock
                if client.inbox:
                    return client.inbox.popleft()
                if mode == "eof":
                    raise EOFError
                if mode != "early":
                    clock += 10**9
                raise TimeoutError

            def invoke(name, args):
                calls.append(args["n"])
                return True, "evidence"

            def run():
                matched_wave(
                    client,
                    jobs,
                    "model",
                    set(),
                    lambda *r: completed.append(r[0]),
                    routes={k: ([dict(name="source")], invoke) for k in jobs},
                    reserve=lambda ids: None,
                    first_request=100,
                    seconds=1,
                    on_timeout=lambda *r: expired.append(r),
                )

            client.read = read
            with (
                self.subTest(mode=mode),
                patch(
                    "benchmarks.audit.blind_batch.monotonic_ns",
                    side_effect=lambda: clock,
                ),
            ):
                if mode == "expired":
                    run()
                    self.assertEqual(completed, list(jobs)[:-1])
                    self.assertEqual(calls, [5])
                    self.assertEqual(
                        expired,
                        [
                            (
                                ("two", "stable"),
                                "thread-5",
                                "turn-thread-5",
                                None,
                                100,
                                1000000100,
                            )
                        ],
                    )
                else:
                    with self.assertRaises(EOFError if mode == "eof" else TimeoutError):
                        run()
                    self.assertEqual(expired, [])

    def test_matched_wave_reserves_all_six_before_sending(self):
        client, booked, results = FakeClient(), {}, []
        jobs = {(q, a): q for q in ("one", "two") for a in ("managed", "git", "stable")}
        routes = {key: ([dict(name="source")], self.fail) for key in jobs}

        def reserve(ids):
            self.assertFalse(client.sent)
            self.assertEqual(list(ids), list(jobs))
            booked.update(ids)

        for i in reversed(range(6)):
            client.reply(i)
        matched_wave(
            client,
            jobs,
            "model",
            set(),
            lambda *args: results.append(args[:2]),
            routes=routes,
            reserve=reserve,
            first_request=100,
        )
        self.assertEqual(results, list(reversed(booked.items())))
        self.assertEqual(len(set(booked.values())), 6)
        self.assertEqual(len(client.sent), 6)

    def test_matched_dispatch_requires_complete_triples_and_receipt(self):
        jobs = {(q, a): q for q in ("one", "two") for a in ("managed", "git", "stable")}
        bad = dict(jobs)
        bad["three", "stable"] = bad.pop(("two", "stable"))

        def failed_write(_):
            raise OSError("Cannot reserve")

        for batch, error in ((bad, ValueError), (jobs, OSError)):
            client = FakeClient()
            with self.assertRaises(error):
                matched_wave(
                    client,
                    batch,
                    "model",
                    set(),
                    self.fail,
                    routes={k: ([dict(name="src")], self.fail) for k in batch},
                    reserve=failed_write,
                    first_request=100,
                )
            self.assertFalse(client.sent)

        client = FakeClient()
        with self.assertRaises(ValueError):
            review_wave(client, jobs, "model", set(), self.fail, first_request=100)
        self.assertFalse(client.started)

    @staticmethod
    def call(i, name="source"):
        return dict(
            id=i + 20,
            method="item/tool/call",
            params=dict(
                threadId=f"thread-{i}",
                turnId=f"turn-thread-{i}",
                tool=name,
                callId=f"query-{i}",
                arguments=dict(n=i),
            ),
        )

    def test_tool_calls_go_only_to_their_investigation(self):
        client, records, reads = FakeClient(), [], []
        routes = {}
        for i in (1, 0):

            def invoke(name, args, owner=i):
                reads.append((owner, name, args["n"]))
                return True, str(owner)

            routes[i] = ([dict(name="source")], invoke)
            call = self.call(i)
            client.inbox.append(call)
            client.inbox.append(
                dict(
                    method="item/completed",
                    params=dict(
                        **call["params"],
                        item=dict(
                            type="dynamicToolCall", tool="source", id=f"query-{i}"
                        ),
                    ),
                )
            )
            client.reply(i)
        answer_wave(
            client,
            {0: "one", 1: "two"},
            "model",
            set(),
            lambda *row: records.append(row[0]),
            routes=routes,
            first_request=10,
        )
        self.assertEqual(reads, [(1, "source", 1), (0, "source", 0)])
        self.assertEqual(records, [1, 0])
        self.assertEqual(
            [
                (m["id"], m["result"]["contentItems"][0]["text"])
                for m in client.sent
                if "result" in m
            ],
            [(21, "1"), (20, "0")],
        )

    def test_unbound_calls_never_dispatch(self):
        for args in [
            dict(tool="external"),
            dict(turnId="stale"),
            dict(threadId="other"),
            dict(callId=""),
        ]:
            client = FakeClient()
            call = self.call(0)
            call["params"].update(args)
            client.inbox.append(call)
            with self.subTest(args=args), self.assertRaises(ValueError):
                answer_wave(
                    client,
                    {0: "one"},
                    "model",
                    set(),
                    self.fail,
                    routes={0: ([dict(name="source")], lambda *_: self.fail())},
                    first_request=10,
                )

    def test_duplicate_tool_requests_do_not_repeat_the_read(self):
        client, reads = FakeClient(), []
        client.inbox.extend([self.call(0), self.call(0)])

        def read(name, args):
            reads.append(name)
            return True, "text"

        with self.assertRaises(ValueError):
            answer_wave(
                client,
                {0: "one"},
                "model",
                set(),
                self.fail,
                routes={0: ([dict(name="source")], read)},
                first_request=10,
            )
        self.assertEqual(reads, ["source"])

    def test_tool_response_id_is_valid_and_unique_across_threads(self):
        for ident in (None, True, "", 20):
            client, reads = FakeClient(), []
            client.inbox.extend([self.call(0), dict(self.call(1), id=ident)])

            def read(name, args):
                reads.append(args["n"])
                return True, "text"

            with self.subTest(ident=ident), self.assertRaises(ValueError):
                answer_wave(
                    client,
                    {0: "one", 1: "two"},
                    "model",
                    set(),
                    self.fail,
                    routes={i: ([dict(name="source")], read) for i in (0, 1)},
                    first_request=10,
                )
            self.assertEqual(reads, [0])

    def test_exactly_one_completion_per_delivered_read(self):
        for count in (0, 2):
            client, results = FakeClient(), []
            call = self.call(0)
            client.inbox.append(call)
            for _ in range(count):
                client.inbox.append(
                    dict(
                        method="item/completed",
                        params=dict(
                            **call["params"],
                            item=dict(
                                type="dynamicToolCall", tool="source", id="query-0"
                            ),
                        ),
                    )
                )
            client.reply(0)
            with self.subTest(count=count), self.assertRaises(ValueError):
                answer_wave(
                    client,
                    {0: "one"},
                    "model",
                    set(),
                    lambda *x: results.append(x),
                    routes={0: ([dict(name="source")], lambda *_: (True, "text"))},
                    first_request=10,
                )
            self.assertFalse(results)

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
