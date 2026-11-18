import ast
import unittest

from nexa_code.direct_proofs import DIRECT_ERRORS, guard_line, raises_blocks, checks_input


class DirectProofTests(unittest.TestCase):
    def test_override_requires_the_matching_guard_and_asserted_input(self):
        contract = DIRECT_ERRORS[0]
        source = """
def _parse_override(override):
    if "=" not in override:
        raise ValueError(f"Override {override} must be in key=value format")
"""
        self.assertEqual(guard_line(ast.parse(source).body[0], contract, "key=value"), 4)
        for changed in (source.replace("not in", "in"), source.replace("ValueError", "TypeError"),
                        source.replace("key=value", "key:value")):
            self.assertIsNone(guard_line(ast.parse(changed).body[0], contract, "key=value"))

        test = """
def test_parse():
    with pytest.raises(ValueError, match="key=value"):
        parse("training.optimizer.lr")
"""
        fn = ast.parse(test).body[0]
        check, call, _ = next(raises_blocks(fn, contract))
        self.assertTrue(checks_input(fn, check, call, contract))
        call.args[0] = ast.Constant("training.optimizer.lr=0")
        self.assertFalse(checks_input(fn, check, call, contract))
        changed = test.replace('match="key=value"', 'match=".*"')
        self.assertEqual(list(raises_blocks(ast.parse(changed).body[0], contract)), [])
