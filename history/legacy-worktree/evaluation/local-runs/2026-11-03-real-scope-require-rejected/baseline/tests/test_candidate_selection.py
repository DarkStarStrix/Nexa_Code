import ast
from pathlib import PurePosixPath
import unittest
from nexa_code.assertions import refine_unlinked
from nexa_code.pairing import bindings,tokens


class SourceFiles:
    def __init__(self, files):
        self.sources = {}
        for path, text in files.items():
            tree = ast.parse(text)
            path = PurePosixPath(path)
            self.sources[path] = (str(path), text.splitlines(), tree, *bindings(tree, path))

    def load(self, path):
        return self.sources.get(path)


class CandidateSelectionTests(unittest.TestCase):
    def select_guard(self, invoked):
        test = 'import pytest\nfrom formats import dial\ndef test_mode():\n    with pytest.raises(ValueError, match="conflict"):\n        dial()'
        impl = 'def dial():\n    def check():\n        raise ValueError("mode conflict")\n    ' + ('check()' if invoked else 'return None')
        files = SourceFiles({'test_modes.py': test, 'formats.py': impl})
        testrow = (b'test_modes.py', 'test_modes.py','text','test_mode',4,5,test)
        other = (*testrow[:4],3,3,'def test_mode():')
        guard = (b'formats.py','formats.py','text','dial.check',2,3,impl)
        return refine_unlinked(files,[testrow,other,guard],tokens('Which guard rejects the mode conflict?'))

    def test_matching_guard_in_called_helper_precedes_duplicate_test_context(self):
        self.assertEqual(self.select_guard(True)[1][0:1], (b'formats.py',))
        self.assertEqual(self.select_guard(False)[1][0:1], (b'test_modes.py',))

    def test_comparison_must_be_inside_the_selected_test(self):
        body='def test_first():\n    prepare()\n\ndef test_second():\n    torch.testing.assert_close(out, ref)'
        files=SourceFiles({'test_work.py':body})
        setup=(b'test_work.py','a','text','test_first',1,2,'prepare()')
        source=(b'worker.py','b','text','run',1,2,'run()')
        comparison=(b'test_work.py','a','text','test_second',5,5,'torch.testing.assert_close(out, ref)')
        rows=[setup,source,comparison]
        self.assertEqual(refine_unlinked(files,rows,tokens('compare the outputs')),rows)
