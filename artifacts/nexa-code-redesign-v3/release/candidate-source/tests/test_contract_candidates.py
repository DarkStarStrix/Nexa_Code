from pathlib import PurePosixPath
from unittest import TestCase

from nexa_code.contract_candidates import validate_rubric
from nexa_code.pairing import parse_source


def source(path, body):
    return ("oid", *parse_source(PurePosixPath(path), body))


class ContractCandidateTests(TestCase):
    def test_rubric_rejects_an_unrelated_or_reversed_guard(self):
        path = PurePosixPath("nexa_evals/__init__.py")
        public = source(str(path), "from nexa_evals.core.judge import Rubric")
        fixtures = {path: public}
        class Sources:
            load = staticmethod(fixtures.get)

        impl = '''class Rubric:
    def __post_init__(self):
        if self.direction not in ("max", "min"):
            raise ValueError(f"Rubric direction must be 'max' or 'min', got {self.direction!r}")
'''
        test = '''import pytest
from nexa_evals import Rubric
class TestJudge:
    def test_invalid_direction_rejected(self):
        with pytest.raises(ValueError, match="direction"):
            Rubric("accuracy", 0.9, direction="sideways")
'''
        target = lambda text: source("nexa_evals/core/judge.py", text)
        fixture = source("tests/evals/test_evals_core.py", test)
        self.assertEqual(validate_rubric(Sources(), target(impl), fixture), (4, 6))
        self.assertIsNone(validate_rubric(Sources(), target(impl.replace("not in", "in")), fixture))
        self.assertIsNone(validate_rubric(Sources(), target(impl),
                                         source("tests/evals/test_evals_core.py", test.replace("sideways", "min"))))
