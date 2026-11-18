import ast
from pathlib import PurePosixPath
import unittest

from nexa_code.assertions import definitions, diagnostic_path, asserted_results
from nexa_code.retrieval import supports_scoped_question


def locate(source, start, message, exc="ValueError"):
    module = ast.parse(source)
    return diagnostic_path(module, definitions(module, PurePosixPath("owner.py")), [start], message, exc)


class AssertionEvidenceTests(unittest.TestCase):
    def test_diagnostic_follows_the_called_helper_only(self):
        source = """def entry(value):
    return validate(value)
def validate(value):
    if value in (1,2):
        raise ValueError(f'collision on {value}')
def unrelated(value):
    raise ValueError('collision on id')
"""
        self.assertEqual(locate(source, "entry", "collision"), (5, ("entry", "validate")))
        self.assertIsNone(locate(source, "entry", "collision", "KeyError"))
        self.assertIsNone(
            locate(source.replace("def entry(value):", "def entry(value, validate):"), "entry", "collision")
        )
        self.assertIsNone(locate(source + "def validate(value):\n    pass\n", "entry", "collision"))
        self.assertIsNone(
            locate(
                source.replace(
                    "if value in (1,2):",
                    "if value == 0:\n        raise ValueError('collision earlier')\n    if value in (1,2):",
                ),
                "entry",
                "collision",
            )
        )

    def test_only_typed_field_calls_follow_the_receiver(self):
        source = """class Native:
    def score(self,x):
        return self.verify(x)
    def verify(self,x):
        raise ValueError('bad dimensions')
class Wrong:
    def score(self,x):
        raise ValueError('bad dimensions')
class Base:
    def __init__(self, impl: Native):
        self.impl = impl
class Adapter(Base):
    def run(self,x):
        return self.impl.score(x)
"""
        self.assertEqual(
            locate(source, "Adapter.run", "dimensions"), (5, ("Adapter.run", "Native.score", "Native.verify"))
        )
        self.assertIsNone(locate(source.replace("impl: Native", "impl"), "Adapter.run", "dimensions"))

    def test_result_assertion_must_consume_the_returned_collection(self):
        tree = ast.parse("def test_x():\n    assert any('bad length' in item for item in result)\n").body[0]
        self.assertEqual(list(asserted_results(tree, "result")), [(2, "bad length")])
        self.assertEqual(list(asserted_results(tree, "other")), [])

    def test_scope_requires_subject_support_and_retains_named_symbols(self):
        row = (b"p/config.py", None, "text", "registry", 1, 1, "validate entry in global registry")
        self.assertFalse(
            supports_scoped_question(
                [row],
                ["satellite", "updates", "global", "registry"],
                "Which satellite updates the global registry?",
                set(),
            )
        )
        self.assertFalse(
            supports_scoped_question(
                [row], ["dns", "global", "registry"], "Where is DNS for the global registry?", {"dns"}
            )
        )
        self.assertTrue(supports_scoped_question([row], ["global", "registry"], "Where is the global registry?", set()))
        sym = (*row[:2], "definition", "Reader.close", *row[4:])
        self.assertTrue(
            supports_scoped_question([sym], ["close", "implementation"], "Which close implementation?", set())
        )
