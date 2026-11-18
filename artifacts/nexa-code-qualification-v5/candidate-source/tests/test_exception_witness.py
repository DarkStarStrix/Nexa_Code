import unittest
from pathlib import PurePosixPath

from nexa_code.exception_witness import exception_witness
from nexa_code.pairing import cached_source


class Sources:
    def __init__(self, files):
        self.files = files

    def load(self, path):
        path = PurePosixPath(path)
        if str(path) in self.files:
            # Stable synthetic IDs here test dependency propagation only; real
            # Git verification is the integrating publisher's responsibility.
            return (str(path) + "-oid", *cached_source(path, self.files[str(path)]))


class ExceptionWitnessTests(unittest.TestCase):
    def witness(self, files, question):
        rows = [(p,) for p in files if PurePosixPath(p).name.startswith("test_")]
        return exception_witness(
            Sources(files), question, lambda query, limit: rows[:limit]
        )

    def direct(self):
        return {
            "p/worker.py": "def validate(record):\n    if not record:\n        raise ValueError('missing parcel checksum')\n",
            "tests/test_worker.py": "import pytest\nfrom p.worker import validate as verify\ndef test_checksum():\n    with pytest.raises(ValueError, match='checksum'):\n        verify('')\n",
        }

    def test_direct_requires_actual_literal_branch_and_typed_assertion(self):
        files = self.direct()
        proof = self.witness(
            files, "Where is missing parcel checksum rejected and tested?"
        )
        self.assertIsNotNone(proof)
        self.assertEqual(proof["status"], "supported_relationship")
        self.assertEqual(
            [(h["path"], h["start_line"]) for h in proof["matches"]],
            [("tests/test_worker.py", 5), ("p/worker.py", 3)],
        )
        for old, new in [
            ("verify('')", "verify('valid')"),
            ("ValueError, match", "KeyError, match"),
            ("match='checksum'", "match='other'"),
        ]:
            with self.subTest(new=new):
                changed = dict(files)
                changed["tests/test_worker.py"] = changed[
                    "tests/test_worker.py"
                ].replace(old, new)
                self.assertIsNone(
                    self.witness(
                        changed, "Where is missing parcel checksum rejected and tested?"
                    )
                )

    def test_unknown_predicate_or_extra_effect_never_becomes_diagnostic_proof(self):
        for question in [
            "Where is missing parcel checksum recorded and tested?",
            "Where is missing parcel checksum rejected before launch and tested?",
            "Where is missing parcel checksum rejected and recovery tested?",
            "Where is missing parcel checksum reported and tested?",
            "Where is a different checksum rejected and tested?",
        ]:
            with self.subTest(question=question):
                self.assertIsNone(self.witness(self.direct(), question))

    def test_one_forwarding_hop_tracks_wrapper_dependency_and_unchanged_inputs(self):
        files = {
            "p/worker.py": "from p.rules import validate as check\ndef submit(record, limit):\n    receipt = check(record, limit)\n    return receipt\n",
            "p/rules.py": "def validate(record, limit):\n    if record == 'closed':\n        raise ValueError('closed ledger')\n    if limit < 1:\n        raise ValueError('quota exhausted')\n    return record\n",
            "tests/test_worker.py": "import pytest\nfrom p.worker import submit\ndef test_errors():\n    with pytest.raises(ValueError, match='closed'):\n        submit('closed', 2)\n    with pytest.raises(ValueError, match='quota'):\n        submit('open', 0)\n",
        }
        result = self.witness(files, "Where is exhausted quota rejected and tested?")
        self.assertIsNotNone(result)
        self.assertEqual(result["matches"][0]["start_line"], 7)
        self.assertEqual(result["matches"][1]["start_line"], 5)
        self.assertEqual(
            {d["path"] for d in result["behavior_proof"]["dependencies"]}, set(files)
        )
        files["p/worker.py"] = files["p/worker.py"].replace(
            "check(record, limit)", "check(record, 0)"
        )
        self.assertIsNone(
            self.witness(files, "Where is exhausted quota rejected and tested?")
        )

    def test_factory_actual_return_and_same_receiver_method_guard(self):
        files = {
            "p/api.py": "class Reader:\n    def verify(self):\n        self.check()\n    def check(self):\n        raise ValueError('invalid envelope-size')\ndef build() -> Reader:\n    return Reader()\n",
            "tests/test_api.py": "import pytest\nfrom p.api import build\ndef test_envelope():\n    with pytest.raises(ValueError, match='envelope-size'):\n        build().verify()\n",
        }
        question = (
            "Where is invalid envelope size rejected and which test verifies envelope?"
        )
        self.assertIsNotNone(self.witness(files, question))
        for old, new in [
            ("return Reader()", "return unknown()"),
            ("self.check()", "self.check = replacement\n        self.check()"),
            ("class Reader:", "class Reader(Base):"),
            ("def verify(self):", "@decorator\n    def verify(self):"),
        ]:
            with self.subTest(new=new):
                changed = dict(files)
                changed["p/api.py"] = changed["p/api.py"].replace(old, new)
                self.assertIsNone(self.witness(changed, question))

    def test_caught_diagnostic_must_come_from_real_guard_and_reach_assertion(self):
        files = {
            "p/checks.py": "def inspect_packet(key):\n    try:\n        check_key(key)\n    except ValueError as exc:\n        return [str(exc)]\ndef check_key(key):\n    if key:\n        raise ValueError(f'repeated packet key {key}')\n",
            "tests/test_checks.py": "from p.checks import inspect_packet\ndef test_key():\n    messages = inspect_packet('demo')\n    assert any('repeated packet key' in item for item in messages)\n",
        }
        question = "Where is repeated packet key reported and tested?"
        result = self.witness(files, question)
        self.assertIsNotNone(result)
        self.assertEqual(result["behavior_proof"]["kind"], "caught_diagnostic_witness")
        self.assertEqual(
            result["behavior_proof"]["diagnostic"], "repeated packet key demo"
        )
        for old, new in [
            ("return [str(exc)]", "return ['repeated packet key demo']"),
            ("check_key(key)", "unrelated(key)"),
            ("except ValueError", "except KeyError"),
        ]:
            with self.subTest(new=new):
                changed = dict(files)
                changed["p/checks.py"] = changed["p/checks.py"].replace(old, new, 1)
                self.assertIsNone(self.witness(changed, question))

    def test_shadowing_unknown_branches_and_unsupported_are_not_modeled_errors(self):
        for replacement in [
            "verify(unknown)",
            "ValueError('missing parcel checksum')",
            "verify('' if flag else 'valid')",
        ]:
            files = self.direct()
            files["tests/test_worker.py"] = files["tests/test_worker.py"].replace(
                "verify('')", replacement
            )
            self.assertIsNone(
                self.witness(
                    files, "Where is missing parcel checksum rejected and tested?"
                )
            )
        for old, new in [
            ("def test_checksum():", "def test_checksum(verify):"),
            ("def test_checksum():", "def test_checksum(verify, /):"),
            ("def validate(record):", "@decorator\ndef validate(record):"),
            ("if not record:", "if flag:"),
            ("raise ValueError", "raise unknown"),
        ]:
            files = self.direct()
            for path in files:
                files[path] = files[path].replace(old, new)
            self.assertIsNone(
                self.witness(
                    files, "Where is missing parcel checksum rejected and tested?"
                )
            )

    def test_two_forwarding_hops_and_ambiguous_successes_abstain(self):
        files = self.direct()
        files["p/worker.py"] = (
            "from p.wrapper import relay\ndef validate(record):\n    return relay(record)\n"
        )
        files["p/wrapper.py"] = (
            "from p.rules import check\ndef relay(record):\n    return check(record)\n"
        )
        files["p/rules.py"] = (
            "def check(record):\n    raise ValueError('missing parcel checksum')\n"
        )
        self.assertIsNone(
            self.witness(files, "Where is missing parcel checksum rejected and tested?")
        )
        files = self.direct()
        files["tests/test_other.py"] = files["tests/test_worker.py"]
        self.assertIsNone(
            self.witness(files, "Where is missing parcel checksum rejected and tested?")
        )

    def test_generator_and_unreachable_duplicate_guard_remain_excluded(self):
        question = "Where is missing parcel checksum rejected and tested?"
        for suffix in [
            "    yield record\n",
            "    if record:\n        raise ValueError('missing parcel checksum')\n",
        ]:
            files = self.direct()
            files["p/worker.py"] += suffix
            self.assertIsNone(self.witness(files, question))

    def test_lexical_locals_and_import_initializers_cannot_forge_builtin_raise(self):
        question = "Where is missing parcel checksum rejected and tested?"
        files = self.direct()
        files["p/worker.py"] += "    ValueError = unknown\n"
        self.assertIsNone(self.witness(files, question))
        for unused in [
            "@mutate\ndef unused():\n    return None\n",
            "def unused(arg=mutate()):\n    return None\n",
            "class Unused(Base):\n    pass\n",
        ]:
            files = self.direct()
            files["p/worker.py"] += unused
            self.assertIsNone(self.witness(files, question))
        files = self.direct()
        files["p/worker.py"] = "import hostile\n" + files["p/worker.py"]
        files["hostile.py"] = "mutate()\n"
        self.assertIsNone(self.witness(files, question))
        files = self.direct()
        files["pytest.py"] = "def raises(*args, **kwargs):\n    return fake\n"
        self.assertIsNone(self.witness(files, question))

    def test_return_annotation_does_not_hide_import_time_name_error(self):
        files = {
            "p/api.py": "def build() -> Reader:\n    return Reader()\nclass Reader:\n    def verify(self):\n        raise ValueError('invalid envelope size')\n",
            "tests/test_api.py": "import pytest\nfrom p.api import build\ndef test_envelope():\n    with pytest.raises(ValueError, match='envelope'):\n        build().verify()\n",
        }
        self.assertIsNone(
            self.witness(files, "Where is invalid envelope size rejected and tested?")
        )

    def test_class_reference_requires_construction_and_special_constructors_abstain(
        self,
    ):
        base = {
            "p/api.py": "class Reader:\n    def verify(self):\n        raise ValueError('invalid envelope size')\ndef build():\n    return Reader()\n",
            "tests/test_api.py": "import pytest\nfrom p.api import build\ndef test_envelope():\n    with pytest.raises(ValueError, match='envelope'):\n        build().verify()\n",
        }
        question = "Where is invalid envelope size rejected and tested?"
        self.assertIsNotNone(self.witness(base, question))
        for replacement in ["return Reader", "return Reader().verify"]:
            files = dict(base)
            files["p/api.py"] = files["p/api.py"].replace(
                "return Reader()", replacement
            )
            self.assertIsNone(self.witness(files, question))
        files = dict(base)
        files["p/api.py"] = files["p/api.py"].replace(
            "class Reader:",
            "class Reader:\n    def __new__(cls):\n        return unknown",
        )
        self.assertIsNone(self.witness(files, question))
        files = dict(base)
        files["tests/test_api.py"] = (
            files["tests/test_api.py"]
            .replace("import build", "import Reader")
            .replace("build().verify()", "Reader.verify()")
        )
        self.assertIsNone(self.witness(files, question))

    def test_diagnostic_text_cannot_supply_negation_or_ordering_obligations(self):
        for diagnostic, question in [
            (
                "never missing parcel checksum",
                "Where is missing parcel checksum never rejected and tested?",
            ),
            (
                "missing parcel checksum before launch",
                "Where is missing parcel checksum rejected before launch and tested?",
            ),
            (
                "missing parcel checksum for all inputs",
                "Where is missing parcel checksum rejected for all inputs and tested?",
            ),
            (
                "missing parcel checksum accepted",
                "Where is missing parcel checksum rejected and accepted?",
            ),
        ]:
            files = self.direct()
            files["p/worker.py"] = files["p/worker.py"].replace(
                "missing parcel checksum", diagnostic
            )
            self.assertIsNone(self.witness(files, question))

    def test_conftest_and_test_setup_hooks_are_outside_supported_fixture_model(self):
        question = "Where is missing parcel checksum rejected and tested?"
        files = self.direct()
        files["tests/conftest.py"] = (
            "import pytest\n@pytest.fixture(autouse=True)\ndef alter():\n    mutate()\n"
        )
        self.assertIsNone(self.witness(files, question))
        files = self.direct()
        files["tests/test_worker.py"] += "def setup_function():\n    mutate()\n"
        self.assertIsNone(self.witness(files, question))


if __name__ == "__main__":
    unittest.main()
