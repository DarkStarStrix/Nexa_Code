"""Only opened and verified source may trigger a small continuation."""

import unittest
from experimental.source_completion import lookup
from experimental.tests import test_contract_search

APP = "pkg/work.py"
GUARD = "pkg/policy.py"
BODY = "def parcel_ready(parcel):\n    return parcel.status == 'prêt'"
SOURCE = """from .policy import parcel_ready as allowed

def dispatch(parcel):
    ok = allowed(parcel)
    if not ok:
        return False
    return True"""


class Completion(unittest.TestCase):
    setUp = test_contract_search.Contracts.setUp
    git = test_contract_search.Contracts.git
    commit = test_contract_search.Contracts.commit

    def find(self, sha, body, a, b, *, question="When is a parcel ready?", scope="pkg"):
        rows = [[APP, a, b, "\n".join(body.split("\n")[a - 1 : b])]]
        return lookup(question, rows, git="git", root=self.root, sha=sha, scope=scope)

    def test_missing_effect_through_return(self):
        code = """class Tasks:
    def dispatch(self, payload):
        if not payload:
            raise ValueError()
        self.sent += 1
        self.queued.append(payload)
        return True
    def other(self): pass"""
        pin = self.commit({APP: code})
        (self.root / APP).write_text("dirty")
        question = "What happens to queued items?"
        self.assertEqual(
            self.find(pin, code, 2, 5, question=question),
            [[APP, 6, 7, "        self.queued.append(payload)\n        return True"]],
        )
        self.assertFalse(self.find(pin, code, 2, 3, question=question))
        self.assertFalse(self.find(pin, code, 2, 7, question=question))
        self.assertFalse(self.find(pin, code, 2, 5))
        with self.assertRaises(ValueError):
            self.find(pin, code.replace("sent", "stale"), 2, 5, question=question)

    def test_relative_aliased_producer_and_visible_use(self):
        pin = self.commit({APP: SOURCE, GUARD: BODY})
        (self.root / GUARD).write_text("dirty")
        self.assertEqual(self.find(pin, SOURCE, 3, 7), [[GUARD, 1, 2, BODY]])
        self.assertFalse(self.find(pin, SOURCE, 3, 4))
        self.assertFalse(self.find(pin, SOURCE, 5, 7))
        self.assertFalse(
            self.find(pin, SOURCE, 3, 7, question="Which account is charged?")
        )
        self.assertFalse(self.find(pin, SOURCE, 3, 7, scope="pkg2"))
        with self.assertRaises(ValueError):
            self.find(pin, SOURCE, 3, 7, scope="../pkg")

    def test_direct_condition_and_ambiguous_module(self):
        code = """from pkg.policy import parcel_ready
def dispatch(parcel):
    if parcel_ready(parcel):
        return True
    return False"""
        pin = self.commit({APP: code, GUARD: BODY})
        self.assertEqual(self.find(pin, code, 2, 5), [[GUARD, 1, 2, BODY]])
        new = self.commit({"pkg/policy/__init__.py": BODY})
        self.assertFalse(self.find(new, code, 2, 5))

    def test_no_shadowed_or_cross_scope_target(self):
        files = {GUARD: BODY, "other/policy.py": BODY}
        for code in (
            SOURCE.replace(".policy", "other.policy"),
            SOURCE.replace("dispatch(parcel)", "dispatch(parcel, allowed)"),
            SOURCE.replace("if not ok:", "ok = False\n    if not ok:"),
        ):
            with self.subTest(code=code):
                pin = self.commit({APP: code, **files})
                self.assertFalse(self.find(pin, code, 3, len(code.splitlines())))

    def test_repeated_guard_and_already_opened_helper(self):
        code = SOURCE.replace("if not ok:", "if ok and ok.active:")
        pin = self.commit({APP: code, GUARD: BODY})
        self.assertEqual(self.find(pin, code, 3, 7), [[GUARD, 1, 2, BODY]])
        rows = [[APP, 1, 7, code], [GUARD, 1, 2, BODY]]
        self.assertFalse(
            lookup("Is this parcel ready?", rows, git="git", root=self.root, sha=pin)
        )

    def test_no_indirect_or_oversized_target(self):
        for target in (
            "from .misc import parcel_ready",
            "@decorator\n" + BODY,
            BODY + " # " + "x" * 1024,
        ):
            with self.subTest(target=target[:12]):
                pin = self.commit({APP: SOURCE, GUARD: target, "pkg/misc.py": BODY})
                self.assertFalse(self.find(pin, SOURCE, 3, 7))

    def test_dynamic_exports_are_only_eligible_as_explicit_leads(self):
        import json
        from experimental.decision_context import prepare

        pin = self.commit(
            {
                APP: SOURCE,
                GUARD: BODY,
                "pkg/__init__.py": "def __getattr__(name): raise AttributeError(name)",
            }
        )
        self.assertFalse(self.find(pin, SOURCE, 3, 7))
        args = dict(root=self.root, repo="demo", scope="pkg", sha=pin)
        question = "Trace the parcel ready branch"
        rows = [[APP, 3, 7, "\n".join(SOURCE.splitlines()[2:])]]
        result = prepare(question, rows, **args)
        body = json.loads(result.payload)
        self.assertEqual(result.continuation, "lead")
        self.assertEqual(body["unverified_binding"]["candidate"], [GUARD, 1, 2])
        self.assertEqual(result.refs.resolve("A1"), [APP, 1, 1])
        partial = prepare(
            question, rows, **args, max_bytes=len(result.payload.encode()) - 1
        )
        self.assertEqual(partial.continuation, "no_room")
        self.assertNotIn("unverified_binding", json.loads(partial.payload))
        self.assertIsNone(partial.refs.resolve("B1"))
        self.assertIsNone(partial.refs.resolve("A1"))
