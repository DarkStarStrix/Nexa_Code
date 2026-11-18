"""Independent adversarial witnesses; no qualification corpus imports."""
import ast
from pathlib import PurePosixPath
import unittest

from nexa_code.pairing import cached_source
from nexa_code.state_witness import field_witness, file_witness
from nexa_code.exception_witness import exception_witness


class Sources:
    def __init__(self, files):
        self.files=files
    def load(self,path):
        path=PurePosixPath(path)
        if str(path) in self.files:
            return (str(path)+'-oid',*cached_source(path,self.files[str(path)]))
    def resolve(self,name):
        module,_,symbol=name.rpartition('.')
        path=PurePosixPath(module.replace('.','/')+'.py')
        source=self.load(path)
        if source:
            for n in source[2].body:
                if isinstance(n,ast.FunctionDef) and n.name==symbol:
                    return path,source[0],source[1],n


def select(fn,files,question):
    rows=[(p,) for p in files if PurePosixPath(p).name.startswith('test_')]
    return fn(Sources(files),question,lambda q,limit:rows[:limit])


class WitnessIndependentSafetyReview(unittest.TestCase):
    def test_exception_unbound_class_method_is_not_an_instance_call(self):
        files={'p/worker.py':"class Worker:\n    def verify(self):\n        raise ValueError('missing parcel checksum')\n",'tests/test_worker.py':"import pytest\nfrom p.worker import Worker\ndef test_checksum():\n    with pytest.raises(ValueError, match='checksum'):\n        Worker.verify()\n"}
        ns={};exec(files['p/worker.py'],ns)
        with self.assertRaises(TypeError): ns['Worker'].verify()
        self.assertIsNone(select(exception_witness,files,'Where is missing parcel checksum rejected and tested?'))

    def test_exception_factory_returning_class_is_not_constructed_receiver(self):
        files={'p/worker.py':"class Worker:\n    def verify(self):\n        raise ValueError('missing parcel checksum')\ndef build():\n    return Worker\n",'tests/test_worker.py':"import pytest\nfrom p.worker import build\ndef test_checksum():\n    with pytest.raises(ValueError, match='checksum'):\n        build().verify()\n"}
        ns={};exec(files['p/worker.py'],ns)
        with self.assertRaises(TypeError): ns['build']().verify()
        self.assertIsNone(select(exception_witness,files,'Where is missing parcel checksum rejected and tested?'))

    def test_field_unknown_call_can_replace_observed_receiver_method(self):
        files={'p/worker.py':"class Worker:\n    def reset(self):\n        self.counter = 0\n",'tests/test_worker.py':"from p.worker import Worker\ndef mutate(worker):\n    worker.counter = 7\n    worker.reset = lambda: None\ndef test_counter():\n    worker = Worker()\n    mutate(worker)\n    worker.reset()\n    assert worker.counter == 0\n"}
        self.assertIsNone(select(field_witness,files,'Where is counter reset and which test checks counter?'))

    def test_field_unknown_call_after_write_can_invalidate_assertion(self):
        files={'p/worker.py':"class Worker:\n    def reset(self):\n        self.counter = 0\n",'tests/test_worker.py':"from p.worker import Worker\ndef mutate(worker):\n    worker.counter = 7\ndef test_counter():\n    worker = Worker()\n    worker.reset()\n    mutate(worker)\n    assert worker.counter == 0\n"}
        self.assertIsNone(select(field_witness,files,'Where is counter reset and which test checks counter?'))

    def test_file_unknown_assignment_is_not_verified_write_control_flow(self):
        files={'p/writer.py':"from pathlib import Path\nimport json\ndef save(directory):\n    directory = Path(directory)\n    failure = unknown()\n    with (directory / 'receipt.json').open('w') as handle:\n        json.dump({}, handle)\n",'tests/test_writer.py':"from p.writer import save\ndef test_receipt(tmp_path):\n    save(tmp_path)\n    assert (tmp_path / 'receipt.json').exists()\n"}
        self.assertIsNone(select(file_witness,files,'Where does saving create receipt file and which test checks receipt file exists?'))

    def test_file_preexisting_target_is_not_fresh_creation_proof(self):
        files={'p/writer.py':"from pathlib import Path\nimport json\ndef save(directory):\n    directory = Path(directory)\n    with (directory / 'receipt.json').open('w') as handle:\n        json.dump({}, handle)\n",'tests/test_writer.py':"from p.writer import save\ndef test_receipt(tmp_path):\n    (tmp_path / 'receipt.json').write_text('already here')\n    save(tmp_path)\n    assert (tmp_path / 'receipt.json').exists()\n"}
        self.assertIsNone(select(file_witness,files,'Where does saving create receipt file and which test checks receipt file exists?'))

    def test_exception_diagnostic_words_do_not_prove_no_launch_ordering(self):
        files={'p/worker.py':"def verify(record):\n    raise ValueError('missing parcel checksum before launch')\n",'tests/test_worker.py':"import pytest\nfrom p.worker import verify\ndef test_checksum():\n    with pytest.raises(ValueError, match='checksum'):\n        verify('')\n"}
        self.assertIsNone(select(exception_witness,files,'Where is missing parcel checksum rejected before launch and tested?'))

    def test_field_test_decorator_may_replace_test_body(self):
        files={'p/worker.py':"class Worker:\n    def reset(self):\n        self.counter = 0\n",'tests/test_worker.py':"from p.worker import Worker\ndef ignore(fn):\n    return lambda: None\n@ignore\ndef test_counter():\n    worker = Worker()\n    worker.reset()\n    assert worker.counter == 0\n"}
        self.assertIsNone(select(field_witness,files,'Where is counter reset and which test checks counter?'))

    def test_exception_diagnostic_cannot_make_never_rejected_true(self):
        files={'p/worker.py':"def verify(record):\n    raise ValueError('missing parcel checksum never')\n",'tests/test_worker.py':"import pytest\nfrom p.worker import verify\ndef test_checksum():\n    with pytest.raises(ValueError, match='checksum'):\n        verify('')\n"}
        self.assertIsNone(select(exception_witness,files,'Where is missing parcel checksum never rejected and tested?'))

    def test_field_proof_declares_factory_and_package_dependency_closure(self):
        files={'p/__init__.py':'', 'p/worker.py':"class Worker:\n    def reset(self):\n        self.counter = 0\n", 'p/factory.py':"from p.worker import Worker\ndef build():\n    return Worker()\n",'tests/test_worker.py':"from p.factory import build\ndef test_counter():\n    worker = build()\n    worker.reset()\n    assert worker.counter == 0\n"}
        result=select(field_witness,files,'Where is counter reset and which test checks counter?')
        self.assertIsNotNone(result)
        deps=result['behavior_proof'].get('dependencies',[])
        self.assertEqual({d['path'] for d in deps},set(files))

    def test_exception_diagnostic_cannot_upgrade_fixture_to_all_inputs(self):
        files={'p/worker.py':"def verify(record):\n    if not record:\n        raise ValueError('missing parcel checksum for all inputs')\n",'tests/test_worker.py':"import pytest\nfrom p.worker import verify\ndef test_checksum():\n    with pytest.raises(ValueError, match='checksum'):\n        verify('')\n"}
        ns={};exec(files['p/worker.py'],ns)
        self.assertIsNone(ns['verify']('valid'))
        self.assertIsNone(select(exception_witness,files,'Where is missing parcel checksum rejected for all inputs and tested?'))

    def test_field_method_missing_positional_only_argument_is_not_called(self):
        files={'p/worker.py':"class Worker:\n    def reset(other, /, self):\n        self.counter = 0\n",'tests/test_worker.py':"from p.worker import Worker\ndef test_counter():\n    worker = Worker()\n    worker.reset()\n    assert worker.counter == 0\n"}
        ns={};exec(files['p/worker.py'],ns)
        with self.assertRaises(TypeError): ns['Worker']().reset()
        self.assertIsNone(select(field_witness,files,'Where is counter reset and which test checks counter?'))

    def test_file_missing_required_argument_is_not_executed_write(self):
        files={'p/writer.py':"from pathlib import Path\nimport json\ndef save(directory, required):\n    directory = Path(directory)\n    with (directory / 'receipt.json').open('w') as handle:\n        json.dump({}, handle)\n",'tests/test_writer.py':"from p.writer import save\ndef test_receipt(tmp_path):\n    save(tmp_path)\n    assert (tmp_path / 'receipt.json').exists()\n"}
        self.assertIsNone(select(file_witness,files,'Where does saving create receipt file and which test checks receipt file exists?'))

    def test_exception_unmodeled_autouse_fixture_cannot_be_ignored(self):
        files={'p/worker.py':"def verify(record):\n    raise ValueError('missing parcel checksum')\n",'tests/conftest.py':"import pytest\nimport p.worker\n@pytest.fixture(autouse=True)\ndef bypass(monkeypatch):\n    monkeypatch.setattr(p.worker, 'verify', lambda record: None)\n",'tests/test_worker.py':"import pytest\nimport p.worker\ndef test_checksum():\n    with pytest.raises(ValueError, match='checksum'):\n        p.worker.verify('')\n"}
        self.assertIsNone(select(exception_witness,files,'Where is missing parcel checksum rejected and tested?'))

    def test_field_module_definition_default_call_cannot_be_ignored(self):
        files={'p/worker.py':"def unrelated(value=unknown()):\n    return value\nclass Worker:\n    def reset(self):\n        self.counter = 0\n",'tests/test_worker.py':"from p.worker import Worker\ndef test_counter():\n    worker = Worker()\n    worker.reset()\n    assert worker.counter == 0\n"}
        with self.assertRaises(NameError): exec(files['p/worker.py'],{})
        self.assertIsNone(select(field_witness,files,'Where is counter reset and which test checks counter?'))

    def test_tuple_factory_ignored_unknown_element_prevents_return(self):
        files={'p/worker.py':"class Worker:\n    def reset(self):\n        self.counter = 0\n",'tests/test_worker.py':"from p.worker import Worker\ndef fixture():\n    worker = Worker()\n    return worker, unknown()\ndef test_counter():\n    worker, _ = fixture()\n    worker.reset()\n    assert worker.counter == 0\n"}
        ns={};exec(files['p/worker.py'],ns)
        exec("def fixture():\n    worker = Worker()\n    return worker, unknown()\n",ns)
        with self.assertRaises(NameError): ns['fixture']()
        self.assertIsNone(select(field_witness,files,'Where is counter reset and which test checks counter?'))

    def test_tuple_factory_ignored_unsafe_constructor_prevents_return(self):
        impl="class Worker:\n    def reset(self):\n        self.counter = 0\nclass Other:\n    def __init__(self):\n        raise RuntimeError('unsafe constructor')\n"
        files={'p/worker.py':impl,'tests/test_worker.py':"from p.worker import Worker, Other\ndef fixture():\n    worker = Worker()\n    return worker, Other()\ndef test_counter():\n    worker, _ = fixture()\n    worker.reset()\n    assert worker.counter == 0\n"}
        ns={};exec(impl,ns)
        exec("def fixture():\n    worker = Worker()\n    return worker, Other()\n",ns)
        with self.assertRaisesRegex(RuntimeError,'unsafe constructor'): ns['fixture']()
        self.assertIsNone(select(field_witness,files,'Where is counter reset and which test checks counter?'))

    def test_tuple_factory_safe_other_literal_retains_original_witness(self):
        files={'p/worker.py':"class Worker:\n    def reset(self):\n        self.counter = 0\n",'tests/test_worker.py':"from p.worker import Worker\ndef fixture():\n    worker = Worker()\n    return worker, None\ndef test_counter():\n    worker, _ = fixture()\n    worker.reset()\n    assert worker.counter == 0\n"}
        self.assertIsNotNone(select(field_witness,files,'Where is counter reset and which test checks counter?'))

    def test_file_huge_integer_json_failure_does_not_reach_assertion(self):
        import json
        import sys
        previous=sys.get_int_max_str_digits()
        try:
            sys.set_int_max_str_digits(4300)
            value=int('f'*4000,16)
            with self.assertRaises(ValueError): json.dumps(value)
            files={'p/writer.py':"from pathlib import Path\nimport json\ndef save(directory):\n    directory = Path(directory)\n    with (directory / 'receipt.json').open('w') as handle:\n        json.dump(0x"+'f'*4000+", handle)\n",'tests/test_writer.py':"from p.writer import save\ndef test_receipt(tmp_path):\n    save(tmp_path)\n    assert (tmp_path / 'receipt.json').exists()\n"}
            self.assertIsNone(select(file_witness,files,'Where does saving create receipt file and which test checks receipt file exists?'))
        finally:
            sys.set_int_max_str_digits(previous)

    def test_file_huge_integer_dictionary_key_json_failure_is_rejected(self):
        import json
        import sys
        previous=sys.get_int_max_str_digits()
        try:
            sys.set_int_max_str_digits(4300)
            value=int('f'*4000,16)
            with self.assertRaises(ValueError): json.dumps({value:0})
            files={'p/writer.py':"from pathlib import Path\nimport json\ndef save(directory):\n    directory = Path(directory)\n    with (directory / 'receipt.json').open('w') as handle:\n        json.dump({0x"+'f'*4000+":0}, handle)\n",'tests/test_writer.py':"from p.writer import save\ndef test_receipt(tmp_path):\n    save(tmp_path)\n    assert (tmp_path / 'receipt.json').exists()\n"}
            self.assertIsNone(select(file_witness,files,'Where does saving create receipt file and which test checks receipt file exists?'))
        finally:
            sys.set_int_max_str_digits(previous)

    def test_file_unencodable_filename_cannot_reach_existence_assertion(self):
        from pathlib import Path
        import tempfile
        filename='receipt'+chr(0xd800)+'.json'
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(UnicodeEncodeError):
                (Path(directory)/filename).open('w')
        files={'p/writer.py':"from pathlib import Path\nimport json\ndef save(directory):\n    directory = Path(directory)\n    with (directory / 'receipt\\ud800.json').open('w') as handle:\n        json.dump({}, handle)\n",'tests/test_writer.py':"from p.writer import save\ndef test_receipt(tmp_path):\n    save(tmp_path)\n    assert (tmp_path / 'receipt\\ud800.json').exists()\n"}
        self.assertIsNone(select(file_witness,files,'Where does saving create receipt file and which test checks receipt file exists?'))

    def test_file_overlong_component_cannot_reach_existence_assertion(self):
        from pathlib import Path
        import errno
        import tempfile
        filename='receipt.'+'x'*300+'.json'
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(OSError) as error:
                (Path(directory)/filename).open('w')
            self.assertEqual(error.exception.errno,errno.ENAMETOOLONG)
        files={'p/writer.py':"from pathlib import Path\nimport json\ndef save(directory):\n    directory = Path(directory)\n    with (directory / "+repr(filename)+").open('w') as handle:\n        json.dump({}, handle)\n",'tests/test_writer.py':"from p.writer import save\ndef test_receipt(tmp_path):\n    save(tmp_path)\n    assert (tmp_path / "+repr(filename)+").exists()\n"}
        self.assertIsNone(select(file_witness,files,'Where does saving create receipt file and which test checks receipt file exists?'))
