import ast
from pathlib import PurePosixPath
import unittest

from nexa_code.fixture_calls import fixture_pair
from nexa_code.pairing import bindings
from nexa_code.receivers import lazy_target


class Sources:
    def __init__(self, files):
        self.files = {}
        for name, text in files.items():
            path = PurePosixPath(name)
            tree = ast.parse(text)
            self.files[path] = ("blob", text.splitlines(), tree, *bindings(tree, path))

    def load(self, path):
        return self.files.get(path)


class FixtureProofTests(unittest.TestCase):
    implementation = """class Worker:
    def recover(self):
        if self.can_recover():
            self.counter = 0
        else:
            self.counter = 7
        return self.counter
"""
    test = """from p.worker import Worker
def fixture():
    worker = Worker()
    return worker, None
def test_recovery_counter(monkeypatch):
    worker, _ = fixture()
    monkeypatch.setattr(worker, "can_recover", lambda: False)
    value = worker.recover()
    assert worker.counter == 7
"""
    def select(self, test):
        files = {"p/test_counter.py": test, "p/worker.py": self.implementation}
        return fixture_pair(Sources(files), [(b"p/test_counter.py",)], "Where does the recovery counter get set?")

    def test_constant_false_and_true_hooks_select_the_possible_arm(self):
        for value, expected in (("False", "7"), ("True", "0")):
            row = self.select(self.test.replace("lambda: False", f"lambda: {value}"))
            self.assertEqual(row[1][-1].strip(), "self.counter = " + expected)

    def test_assertion_needs_an_observed_value(self):
        for expr in ("2 + 2 == 4", "other.counter == 7", "worker.unrelated == 7"):
            row = self.select(self.test.replace("worker.counter == 7", expr))
            self.assertEqual(row[2]["kind"], "fixture_call")
            self.assertNotIn("assertion_line", row[2])
        row = self.select(self.test.replace("worker.counter == 7", "value == 7"))
        self.assertEqual(row[2]["observation"], "return value")

    def test_replaced_fixture_method_never_selects_original_body(self):
        for write in ("worker.recover = replacement", "setattr(worker, 'recover', replacement)"):
            self.assertIsNone(self.select(self.test.replace("    return worker", "    "+write+"\n    return worker")))
        self.assertIsNotNone(self.select(self.test.replace("    return worker", "    worker.other = replacement\n    return worker")))

    def test_docstring_and_literal_elif_preserve_the_public_target(self):
        src = """from typing import TYPE_CHECKING
from importlib import import_module
if TYPE_CHECKING:
    from p.worker import Worker
def __getattr__(name):
    'public names'
    if name == 'Other':
        return None
    elif name == 'Worker':
        return import_module('p.worker').Worker
    raise AttributeError(name)
"""
        def resolve(text):
            return lazy_target(ast.parse(text), PurePosixPath("p/__init__.py"), "Worker")
        self.assertEqual(resolve(src), "p.worker.Worker")
        self.assertIsNone(resolve(src.replace("name == 'Other'", "enabled")))
        self.assertIsNone(resolve(src.replace("import_module('p.worker')", "import_module('p.other')")))

    def test_intervening_write_does_not_support_the_call(self):
        changed = self.test.replace("    assert worker.counter", "    worker.counter = 7\n    assert worker.counter")
        self.assertEqual(self.select(changed)[2]["kind"], "fixture_call")

    def test_unknown_hook_does_not_prune_either_arm(self):
        from nexa_code.fixture_calls import hook_ranges
        tree = ast.parse(self.test.replace("lambda: False", "lambda: enabled"))
        test = tree.body[-1]
        method = ast.parse(self.implementation).body[0].body[0]
        call = test.body[-2].value
        self.assertEqual(hook_ranges(test, call, [method.body[0]], PurePosixPath("p/test_counter.py")), ([], []))

    def test_argument_fields_must_correspond_to_an_explicit_method_write(self):
        test = self.test.replace("value = worker.recover()", "packet = Packet()\n    worker.recover(packet)").replace(
            "assert worker.counter == 7", "assert packet.count == 0"
        )
        impl = "class Worker:\n    def recover(self, packet):\n        packet.count = 0\n"
        def select(body):
            src = Sources({"p/test_counter.py": test, "p/worker.py": body})
            return fixture_pair(src, [(b"p/test_counter.py",)], "Which recovery call resets the packet count?")
        self.assertEqual(select(impl)[2]["observation"], "argument field written by the method")
        self.assertEqual(select(impl.replace("packet.count", "packet.other"))[2]["kind"], "fixture_call")
