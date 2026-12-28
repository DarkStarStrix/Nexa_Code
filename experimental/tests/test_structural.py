"""Generated source layouts. The oracle is the planted span in the source."""

from itertools import product
import unittest

from experimental.navigator.search import Location, words
from experimental.navigator.statement_index import extract
from experimental.navigator.structural import relationships


def pieces(path, name, lines):
    loc = Location(path, path, name, 1, len(lines))
    return loc, {(path, i): rows for i, rows in extract(lines).items()}


def candidates(main, other, terms, *, ambiguous=False, covered=None):
    a, left = main
    b, right = other
    nodes = [a, b]
    facts = left | right
    if ambiguous:
        nodes.append(Location("rival.py", "rival", b.name, 1, b.end))
        facts["rival", 1] = facts[b.blob, 1]
    if covered is None:
        covered = {a.path: dict.fromkeys(range(1, a.end + 1), 0)}
    return list(relationships(nodes, facts, covered, terms, True))


class Structural(unittest.TestCase):
    def test_visible_call_to_guard(self):
        for name, distance, depth in product(
            ("publish", "send_event"), (0, 6, 40), (0, 1)
        ):
            with self.subTest(name=name, distance=distance, depth=depth):
                caller = pieces(
                    "entry.py", "run", ["def run(item):", f"    return {name}(item)"]
                )
                before = [f"def {name}(item):"] + ["    audit(item)"] * distance
                if depth:
                    before.append("    if item.ready:")
                pad = "    " * (depth + 1)
                body = [
                    pad + "if item.pending and item.expired:",
                    pad + "    raise ValueError('invalid deadline')",
                ]
                helper = pieces("actions.py", name, before + body + ["    return item"])
                topics = {"pending", "expired", "deadline"}
                rows = candidates(caller, helper, topics)
                self.assertTrue(
                    any(
                        x.loc == helper[0]
                        and x.start <= len(before) + 1
                        and x.end >= len(before) + 2
                        for x in rows
                    )
                )
                for opts in (dict(ambiguous=True), dict(covered={"entry.py": {1: 0}})):
                    self.assertFalse(candidates(caller, helper, topics, **opts))
                self.assertFalse(candidates(caller, helper, {"random", "different"}))

    def test_call_result_reaches_assertion(self):
        for name, var, gap in product(
            ("submit_order", "settle"), ("value", "actual"), (0, 2, 5)
        ):
            source = pieces(
                "payments.py", name, [f"def {name}(fee):", "    return fee + 3"]
            )
            prefix = ["def test_refund_fee():", f"    {var} = {name}(8)"] + [
                "    log()"
            ] * gap
            check = pieces(
                "test_payments.py",
                "test_refund_fee",
                prefix + [f"    assert {var} == 11"],
            )
            want = {"refund", "fee"}
            self.assertTrue(
                any(
                    x.start <= 2 and x.end >= len(prefix) + 1
                    for x in candidates(source, check, want)
                )
            )
            masked = pieces(
                "test_payments.py",
                "test_refund_fee",
                prefix + [f"    {var}=11", f"    assert {var}==11"],
            )
            self.assertFalse(candidates(source, masked, want))

    def test_partial_call_and_already_read_effect(self):
        caller = pieces(
            "api.py", "run", ["def run(job):", "    return deliver(", "        job)"]
        )
        helper = pieces(
            "impl.py",
            "deliver",
            [
                "def deliver(job):",
                "    if job.overdue:",
                "        raise TimeoutError('delivery expired')",
            ],
        )
        for seen in ({"api.py": {2: 0}}, {"api.py": {2: 0, 3: 0}, "impl.py": {3: 1}}):
            self.assertFalse(
                candidates(
                    caller, helper, {"delivery", "overdue", "expired"}, covered=seen
                )
            )

    def test_nested_stores_require_the_bound_receiver(self):
        caller, cf = pieces("app.py", "run", ["def run():", "    return prepare(data)"])
        for receiver, depth in product(("target", "target_other"), range(1, 5)):
            lines = [
                "def prepare(data):",
                "    target = clone(data)",
                "    " + receiver + "['options']" * depth + "['channel'] = 2",
                "    return target",
            ]
            helper, hf = pieces("options.py", "prepare", lines)
            found = list(
                relationships(
                    [caller, helper],
                    cf | hf,
                    {"app.py": {2: 0}},
                    {"channel", "clone"},
                    False,
                    read=lambda loc: [s.encode() for s in lines],
                )
            )
            self.assertEqual(
                [(x.start, x.end, x.link) for x in found],
                [(2, 3, "bound_mutation")] if receiver == "target" else [],
            )

    def test_shadowed_constant_is_not_proposed(self):
        caller = pieces("app.py", "run", ["def run():", "    return choose()"])
        for shadow in [False, True]:
            src = (
                ["DEFAULT_COLOR='blue'", "def choose():"]
                + (["    DEFAULT_COLOR='orange'"] if shadow else [])
                + ["    color = resolve(DEFAULT_COLOR)", "    return color"]
            )
            target = Location("conf.py", "conf", "choose", 2, len(src))
            facts = {("conf", i): rows for i, rows in extract(src).items()}
            links = candidates(caller, (target, facts), {"default", "color"})
            self.assertEqual(
                {x.link for x in links},
                set() if shadow else {"constant_use", "constant_definition"},
            )

    def test_irrelevant_test_name_and_already_seen_assertion(self):
        caller = pieces("app.py", "ship", ["def ship():", "    return 3"])
        test = pieces(
            "test_app.py",
            "test_deadline_error",
            ["def test_deadline_error():", "    assert ship()==3"],
        )
        self.assertFalse(candidates(caller, test, {"branch", "summary"}))
        self.assertFalse(
            candidates(
                caller,
                test,
                {"deadline", "error"},
                covered={"app.py": {2: 0}, "test_app.py": {2: 1}},
            )
        )

    def test_exception_header_requires_immediate_handler_body(self):
        main, cf = pieces("front.py", "run", ["def run():", "    return publish()"])
        for gap in [[], ["        log()"]]:
            src = (
                [
                    "def publish():",
                    "    try:",
                    "        commit()",
                    "    except TimeoutError:",
                ]
                + gap
                + ["        raise RuntimeError('publication deadline expired')"]
            )
            target, tf = pieces("jobs.py", "publish", src)
            out = list(
                relationships(
                    [main, target],
                    cf | tf,
                    {"front.py": {2: 0}},
                    {"publication", "deadline", "expired"},
                    False,
                    read=lambda n: [line.encode() for line in src],
                )
            )
            self.assertEqual([(x.start, x.end) for x in out], [] if gap else [(4, 5)])

    def test_exception_type_is_not_the_requested_condition(self):
        main = pieces("front.py", "run", ["def run():", "    return publish()"])
        target = pieces(
            "jobs.py",
            "publish",
            [
                "def publish():",
                "    if size > 1:",
                "        raise ValueError('unexpected length')",
            ],
        )
        self.assertFalse(candidates(main, target, {"raise", "value", "error", "size"}))

    def test_returned_result_requires_assertion_on_the_same_variable(self):
        for name in ("found", "other"):
            caller = pieces(
                "test_input.py",
                "test_input",
                [
                    "def test_input():",
                    "    found=options()",
                    f"    assert {name}['port']==456",
                ],
            )
            target = pieces(
                "jobs.py",
                "options",
                [
                    "def options():",
                    "    config={'port':456,'host':'localhost'}",
                    "    return config",
                ],
            )
            rows = candidates(caller, target, {"host", "port"})
            self.assertEqual(
                [x.link for x in rows], ["tested_result"] if name == "found" else []
            )

    def test_topic_in_arguments_does_not_select_the_wrong_mutation(self):
        caller, cf = pieces(
            "front.py", "dispatch", ["def dispatch():", "    return worker()"]
        )
        lines = [
            "def worker():",
            "    seed = fetch(region)",
            "    seed['port'] = 99",
            "    new = cache.clone(seed)",
            "    new['port'] = 12",
            "    return new",
        ]
        target, tf = pieces("job.py", "worker", lines)
        rows = list(
            relationships(
                [caller, target],
                cf | tf,
                {"front.py": {2: 0}},
                {"port", "region", "clone"},
                False,
                read=lambda n: [line.encode() for line in lines],
            )
        )
        self.assertEqual([(r.start, r.end) for r in rows], [(4, 5)])

    def test_generic_exception_terms_do_not_inflate_guard_strength(self):
        caller = pieces("app.py", "run", ["def run():", "    return do_work()"])
        target = pieces(
            "other.py",
            "do_work",
            [
                "def do_work():",
                "    if invalid_count:",
                "        raise ValueError('invalid count')",
            ],
        )
        self.assertFalse(candidates(caller, target, {"value", "invalid", "count"}))

    def test_visible_assertion_prevents_competing_scenario(self):
        primary, cf = pieces(
            "test_front.py",
            "test_rejected_booking",
            [
                "def test_rejected_booking():",
                "    result = book(full)",
                "    assert result.status == 'rejected'",
            ],
        )
        target, tf = pieces(
            "api.py", "book", ["def book(option):", "    return select(option)"]
        )
        other, of = pieces(
            "test_other.py",
            "test_booking_status",
            [
                "def test_booking_status():",
                "    result = book(open_slot)",
                "    assert result.status == 'accepted'",
            ],
        )
        for last in [2, 3]:
            seen = {
                primary.path: dict.fromkeys(range(1, last + 1), 0),
                target.path: {2: 1},
            }
            rows = list(
                relationships(
                    [primary, target, other],
                    cf | tf | of,
                    seen,
                    words("booking status"),
                    True,
                    origins=[primary, target],
                )
            )
            self.assertEqual([r.loc for r in rows], [other] if last == 2 else [])
