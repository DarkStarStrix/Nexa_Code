import ast
from pathlib import PurePosixPath
import unittest

from nexa_code.assertions import constructor_diagnostic
from nexa_code.pairing import bindings, tokens


class FixtureSources:
    def __init__(self, files):
        self.files = {}
        for name, text in files.items():
            path = PurePosixPath(name)
            tree = ast.parse(text)
            self.files[path] = (name, text.splitlines(), tree, *bindings(tree, path))

    def load(self, path):
        return self.files[path]


class ConstructorDiagnosticTests(unittest.TestCase):
    def candidate(self, *, duplicate=False, scope_allows=True, shadow=False, question="Where does the reader reject an unknown format?"):
        files = {
            'tests/test_reader.py': (
                'import pytest\nfrom app.reader import Reader\n'
                'def test_unknown_format_codec(' + ('Reader' if shadow else '') + '):\n'
                '    with pytest.raises(KeyError, match="Unknown format \'hex\'"):\n'
                '        Reader("hex")\n'),
            'app/reader.py': 'from formats import Registry\nclass Reader:\n    def read(self): pass\n',
            'formats/errors.py': 'def lookup(key):\n    raise KeyError(f"Unknown format \'{key}\'")\n',
            'other/errors.py': 'def lookup(key):\n    raise KeyError(f"Unknown format \'{key}\'")\n',
        }
        if duplicate:
            files['formats/alternate.py'] = files['formats/errors.py']
        src = FixtureSources(files)
        rows = [(str(p).encode(), str(p), 'text', 'lookup', 1, 2, '') for p in src.files if 'errors' in p.stem or p.stem == 'alternate']
        pair = (None, None, dict(test_path='tests/test_reader.py', target_path='app/reader.py', definition_line=3))
        return constructor_diagnostic(src, pair, tokens(question),
                                      lambda q: rows if scope_allows else [])
    
    def test_unique_imported_package_can_supply_a_candidate(self):
        test, impl, proof = self.candidate()
        self.assertEqual((test[0], impl[0]), (b'tests/test_reader.py', b'formats/errors.py'))
        self.assertEqual(proof['kind'], 'constructor_diagnostic')

    def test_ambiguous_scoped_out_or_rebound_calls_supply_no_candidate(self):
        for args in [dict(duplicate=True), dict(scope_allows=False), dict(shadow=True)]:
            with self.subTest(args=args):
                self.assertIsNone(self.candidate(**args))

    def test_exception_question_requires_a_subject_from_the_negative_test(self):
        self.assertIsNotNone(self.candidate(question="Which exception covers the reader codec?"))
        self.assertIsNone(self.candidate(question="Which reader exception covers latency?"))
