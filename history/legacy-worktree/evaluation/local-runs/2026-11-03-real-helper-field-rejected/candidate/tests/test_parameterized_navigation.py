import unittest
from nexa_code.helper_candidates import parameterized_candidates
from test_candidate_selection import SourceFiles


class ParameterizedNavigationTests(unittest.TestCase):
    def test_named_methods_are_read_even_when_only_test_is_in_shortlist(self):
        test = ('import pytest\nfrom engine import Worker\n'
                '@pytest.mark.parametrize("method", ["sorted", "grouped"])\n'
                'def test_outputs(method):\n    fn = getattr(Worker, method)\n'
                '    assert_close(actual, reference)')
        impl = ('class Worker:\n    def sorted(self, items):\n'
                '        return items.argsort(stable=True)\n'
                '    def grouped(self, items):\n        return items.argsort(stable=True)')
        files = SourceFiles({'test_worker.py': test, 'engine.py': impl})
        row = (b'test_worker.py', 'blob', 'text', 'test_outputs', 5, 6, test)
        pair = parameterized_candidates(files, [row], 'Compare worker outputs with the reference ordered stably')
        self.assertEqual((pair[0][4], pair[1][0], pair[1][4]), (6, b'engine.py', 3))
        self.assertIsNone(parameterized_candidates(files, [row], "Compare an unknown architecture with the reference registry"))
        # A shadowed class reference must not supply an imported implementation.
        files = SourceFiles({'test_worker.py': test.replace('def test_outputs(method):','def test_outputs(method, Worker):'), 'engine.py': impl})
        self.assertIsNone(parameterized_candidates(files,[row],'Compare worker outputs with the reference ordered stably'))
