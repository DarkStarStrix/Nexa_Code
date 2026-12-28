"""Exercise follow-ups on independent, pinned Python fixtures."""

import unittest

from nexa_code.evidence import result_size
from experimental.navigator.flow import _append_outcomes
from experimental.navigator.global_search import Discovery
from experimental.navigator.outcomes import outcomes
from experimental.navigator.search import Catalog
from experimental.navigator.session import Session
from experimental.tests import test_connect


class Outcomes(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo

    def prepare(self, **files):
        self.setup_repo(**files)
        self.s = Session(self.cfg, repo="demo", sha=self.sha, scope="east")
        self.s.catalog = Catalog(self.s.rev, require_prepared=True)

    def read(self, path, name, low=None, high=None):
        (loc,) = (n for n in self.s.catalog.by_path[path] if n.name == name)
        a, b = low or loc.start, high or loc.end
        return dict(
            input=0,
            path=path,
            name=name,
            span=[loc.start, loc.end],
            start=a,
            end=b,
            match="global_test" if "/tests/" in path else "global_implementation",
            **self.s._excerpt(self.s._lines(loc), a, b),
        )

    def test_diagnostic_uses_bound_method_and_skips_tied_guards(self):
        self.prepare(
            **{
                "east/queue.py": """class Queue:
    def send(self, x):
        if x < 1:
            raise ValueError('invalid quantity')
        if x > 9:
            raise ValueError('invalid overflow')
""",
                "east/tests/test_limits.py": """from east.queue import Queue
def test_reject():
    q = Queue()
    with pytest.raises(ValueError, match='invalid'):
        q.send(10)
def test_dynamic(q):
    with pytest.raises(ValueError, match='invalid'):
        q.send(10)
""",
            }
        )

        def leads(name, terms):
            return list(
                outcomes(self.s, [self.read("east/tests/test_limits.py", name)], terms)
            )

        self.assertEqual(leads("test_reject", {"invalid"}), [])
        self.assertEqual(leads("test_dynamic", {"overflow"}), [])
        [(i, (method, low, high))] = leads("test_reject", {"overflow"})
        self.assertEqual((i, method.name, low, high), (0, "Queue.send", 5, 6))

    def test_patched_call_shares_outer_block_with_effect(self):
        self.prepare(
            **{
                "east/transactions.py": """def update():
    with transaction():
        with acquire():
            compute()
            validate()
        commit()
""",
                "east/tests/test_compute.py": """def test_abort():
    with patch('east.transactions.compute', side_effect=ValueError):
        update()
def test_other():
    with patch('west.transactions.compute', side_effect=ValueError):
        update()
""",
            }
        )
        effect = self.read("east/transactions.py", "update", 5, 6)

        def spans(test):
            check = self.read("east/tests/test_compute.py", test)
            return [(a, b) for _, (_, a, b) in outcomes(self.s, [effect, check], set())]

        self.assertEqual(spans("test_other"), [])
        self.assertEqual(spans("test_abort"), [(2, 3), (4, 4)])

    def test_forwarded_value_must_match_type_import_and_scope(self):
        source = """class Options:
    retries: int = 1
def configure(opts: Options):
    return run(attempt_count=opts.retries)
"""
        self.prepare(
            **{
                "east/control.py": source,
                "east/tests/test_control.py": """from east import control
def test_attempt_count():
    assert job['attempt_count'] == True
""",
                "west/tests/test_control.py": """from east import control
def test_attempt_count():
    assert job['attempt_count'] == 1
""",
                "east/tests/test_other.py": """from west import control
def test_attempt_count():
    assert job['attempt_count'] == 1
""",
            }
        )
        item = self.read("east/control.py", "configure")
        self.assertEqual(list(outcomes(self.s, [item], set())), [])

    def test_preserves_existing_reads_with_four_slots_used_and_tight_bytes(self):
        self.prepare(
            **{
                "east/mail.py": """class Delivery:
    ttl: int = Field(default=45)
def dispatch(options: Delivery):
    send(timeout_seconds=options.ttl)
""",
                "east/tests/test_mail.py": """from east import mail
def test_dispatch():
    mail.dispatch(Delivery())
    assert sent['timeout_seconds'] == 45
""",
            }
        )
        (self.root / "east/mail.py").write_text("raise RuntimeError()")
        loc = self.s.catalog.by_path["east/mail.py"][-1]
        self.s.global_candidates["first"] = Discovery(
            [loc], {"test", "dispatch"}, "test dispatch"
        )
        items = [
            dict(match="prefix", path="other.py", start=n, end=n) for n in range(1, 4)
        ]
        items.append(self.read("east/mail.py", "dispatch"))

        def run(cap):
            result = dict(items=[], expansion=dict(items=list(items), truncated=True))
            _append_outcomes(self.s, [("first", loc)], result, cap)
            self.assertLessEqual(result_size(result), cap)
            self.assertEqual(result["expansion"]["items"][:4], items)
            return result

        full = run(4096)
        field, check = full["expansion"]["items"][4:]
        self.assertIn("default=45", field["text"])
        self.assertIn("== 45", check["text"])
        tight = run(result_size(full) - 1)
        self.assertEqual(tight["expansion"]["items"], items + [field])
        _append_outcomes(self.s, [("first", loc)], full, 4096)
        self.assertEqual(len(full["expansion"]["items"]), 6)
