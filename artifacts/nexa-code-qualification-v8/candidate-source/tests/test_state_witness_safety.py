"""Focused state/file proof contracts, independent of the qualification corpus."""

import unittest
from pathlib import PurePosixPath

from nexa_code.pairing import cached_source
from nexa_code.state_witness import field_witness, file_witness


class Sources:
    def __init__(self, files):
        self.files = files

    def load(self, path):
        path = PurePosixPath(path)
        if str(path) in self.files:
            return (str(path) + "-oid", *cached_source(path, self.files[str(path)]))


def witness(fn, files, question):
    return fn(
        Sources(files),
        question,
        lambda q, n: [(p,) for p in files if PurePosixPath(p).name.startswith("test_")][
            :n
        ],
    )


FIELD_QUERY = "Where is counter reset and which test checks counter?"
FILE_QUERY = (
    "Where does saving create receipt file and which test checks receipt file exists?"
)


class StateWitnessSafetyTests(unittest.TestCase):
    def field(self):
        return {
            "p/worker.py": "class Worker:\n    def reset(self):\n        self.counter = 0\n",
            "tests/test_worker.py": "from p.worker import Worker\ndef test_counter():\n    worker = Worker()\n    worker.reset()\n    assert worker.counter == 0\n",
        }

    def file(self):
        return {
            "p/writer.py": "from pathlib import Path\nimport json\ndef save(directory):\n    directory = Path(directory)\n    with (directory / 'receipt.json').open('w') as handle:\n        json.dump({}, handle)\n",
            "tests/test_writer.py": "from p.writer import save\ndef test_receipt(tmp_path):\n    save(tmp_path)\n    assert (tmp_path / 'receipt.json').is_file()\n",
        }

    def test_plain_field_positive_and_dependency_closure(self):
        files = self.field()
        files["p/__init__.py"] = ""
        files["p/factory.py"] = (
            "from p.worker import Worker\ndef build():\n    return Worker()\n"
        )
        files["tests/test_worker.py"] = (
            files["tests/test_worker.py"]
            .replace("from p.worker import Worker", "from p.factory import build")
            .replace("Worker()", "build()")
        )
        result = witness(field_witness, files, FIELD_QUERY)
        self.assertIsNotNone(result)
        self.assertEqual(
            {d["path"] for d in result["behavior_proof"]["dependencies"]}, set(files)
        )
        self.assertFalse(result["behavior_proof"]["runtime_verified"])

    def test_unknown_calls_and_trailing_operations_abstain(self):
        for old, new in [
            ("worker.reset()", "unknown(worker)\n    worker.reset()"),
            ("assert worker.counter", "unknown(worker)\n    assert worker.counter"),
            (
                "assert worker.counter == 0",
                "assert worker.counter == 0\n    unknown(worker)",
            ),
        ]:
            files = self.field()
            files["tests/test_worker.py"] = files["tests/test_worker.py"].replace(
                old, new
            )
            self.assertIsNone(witness(field_witness, files, FIELD_QUERY))

    def test_definition_effects_and_signatures_abstain(self):
        for old, new in [
            (
                "class Worker:",
                "class Worker:\n    def __new__(cls):\n        return unknown()",
            ),
            ("class Worker:", "class Worker:\n    side_effect = unknown()"),
            ("def reset(self):", "def reset(other, /, self):"),
            ("def reset(self):", "def reset(self, *, required):"),
        ]:
            files = self.field()
            files["p/worker.py"] = files["p/worker.py"].replace(old, new)
            self.assertIsNone(witness(field_witness, files, FIELD_QUERY))

    def test_unselected_factory_constructor_cannot_have_hidden_effects(self):
        files = self.field()
        files["tests/test_worker.py"] = (
            "from p.worker import Worker\n"
            "class Dangerous:\n"
            "    def __init__(self):\n        unknown()\n"
            "def build():\n    owner = Worker()\n    ignored = Dangerous()\n    return owner\n"
            "def test_counter():\n    worker = build()\n    worker.reset()\n    assert worker.counter == 0\n"
        )
        self.assertIsNone(witness(field_witness, files, FIELD_QUERY))

    def test_factory_local_definition_cannot_overwrite_constructed_receiver(self):
        files = self.field()
        files["tests/test_worker.py"] = (
            "from p.worker import Worker\n"
            "def build():\n    owner = Worker()\n    def owner():\n        return None\n    return owner\n"
            "def test_counter():\n    worker = build()\n    worker.reset()\n    assert worker.counter == 0\n"
        )
        self.assertIsNone(witness(field_witness, files, FIELD_QUERY))
        for suffix in [
            "def unused(value=unknown()):\n    pass\n",
            "@unknown\ndef unused():\n    pass\n",
        ]:
            files = self.field()
            files["p/worker.py"] += suffix
            self.assertIsNone(witness(field_witness, files, FIELD_QUERY))

    def test_file_creation_positive_has_both_source_dependencies(self):
        files = self.file()
        result = witness(file_witness, files, FILE_QUERY)
        self.assertIsNotNone(result)
        self.assertEqual(
            {d["path"] for d in result["behavior_proof"]["dependencies"]}, set(files)
        )

    def test_file_requires_fresh_fixture_exact_signature_and_supported_prefix(self):
        for path, old, new in [
            ("p/writer.py", "def save(directory):", "def save(directory, required):"),
            (
                "p/writer.py",
                "def save(directory):",
                "def save(directory, /, required):",
            ),
            ("p/writer.py", "    with", "    failure = unknown()\n    with"),
            (
                "tests/test_writer.py",
                "    save(tmp_path)",
                "    (tmp_path / 'receipt.json').write_text('old')\n    save(tmp_path)",
            ),
            (
                "tests/test_writer.py",
                "    save(tmp_path)",
                "    save(tmp_path / 'other')",
            ),
        ]:
            with self.subTest(new=new):
                files = self.file()
                files[path] = files[path].replace(old, new)
                self.assertIsNone(witness(file_witness, files, FILE_QUERY))

    def test_file_payload_open_mode_and_escape_paths_must_be_safe(self):
        for old, new in [
            ("json.dump({}, handle)", "json.dump(unknown(), handle)"),
            ("open('w')", "open('r')"),
            ("open('w')", "open('w', encoding=unknown())"),
            ("receipt.json", "../receipt.json"),
            ("receipt.json", "/receipt.json"),
        ]:
            files = self.file()
            for path in files:
                files[path] = files[path].replace(old, new)
            self.assertIsNone(witness(file_witness, files, FILE_QUERY))

    def test_autouse_fixtures_and_library_shadows_abstain(self):
        for fn, base, question in [
            (field_witness, self.field(), FIELD_QUERY),
            (file_witness, self.file(), FILE_QUERY),
        ]:
            files = dict(base)
            files["tests/conftest.py"] = "def setup_function():\n    unknown()\n"
            self.assertIsNone(witness(fn, files, question))
        files = self.file()
        files["pathlib.py"] = "class Path:\n    pass\n"
        self.assertIsNone(witness(file_witness, files, FILE_QUERY))


if __name__ == "__main__":
    unittest.main()
