import unittest

from nexa_code.block_candidates import selected_block
from nexa_code.pairing import tokens
from test_candidate_selection import SourceFiles


class ExceptionBlockTests(unittest.TestCase):
    def select(self, call_helper, shadow=False):
        test = ('import pytest\nfrom catalog import bind\n'
                'def test_catalog_conflict(' + ('bind' if shadow else '') + '):\n'
                '    with pytest.raises(ValueError, match="conflict"):\n'
                '        bind("flag")\n')
        impl = ('def bind(name):\n    def check():\n'
                '        raise ValueError("catalog flag conflict")\n'
                + ('    check()' if call_helper else '    return'))
        files = SourceFiles({'test_catalog.py': test, 'catalog.py': impl})
        row = (b'test_catalog.py', 'test', 'text', 'test_catalog_conflict', 4, 5, test)
        return selected_block(files, [row], tokens('Which catalog flag triggers the conflict?'))

    def test_only_follow_called_helper_in_imported_function(self):
        test, impl = self.select(True)
        self.assertEqual((test[4], impl[4]), (5, 3))
        self.assertIsNone(self.select(False))
        self.assertIsNone(self.select(True, shadow=True))

    def test_literal_selects_its_own_exception_block(self):
        test = ('import pytest\nfrom records import Measurement\n'
                'def test_measurement_rejects_invalid_values():\n'
                '    with pytest.raises(ValueError):\n        Measurement("nan").validate()\n'
                '    with pytest.raises(ValueError, match="unknown"):\n        Measurement("missing").validate()')
        impl = ('class Measurement:\n    def validate(self):\n'
                '        if self.status == "valid" and not finite(self.value):\n'
                '            raise ValueError("valid measurement requires finite values")\n'
                '        if self.unknown:\n            raise ValueError("unknown measurement")')
        files = SourceFiles({'test_records.py': test, 'records.py': impl})
        row = (b'test_records.py', 'test', 'text', 'test_measurement_rejects_invalid_values', 3, 7, test)
        testrow, guard = selected_block(files, [row], tokens('which valid measurement rejects nan?'))
        self.assertEqual((testrow[4], guard[4]), (5, 4))

    def test_duplicate_candidate_requires_repeated_input_and_matching_raise(self):
        src = ('import pytest\nfrom records import Bundle\n'
               'def test_duplicate_observation():\n    item = object()\n    other = object()\n'
               '    with pytest.raises(ValueError):\n        Bundle((item, item)).validate()')
        impl = ('class Bundle:\n    def validate(self):\n'
                '        if self.seen:\n            raise ValueError("duplicate observation")\n'
                '        if self.missing:\n            raise ValueError("unknown observation")')
        q = tokens('where is the duplicate observation rejected?')
        for items, error, expected in [('item, item', 'duplicate', True),
                                       ('item, other', 'duplicate', False),
                                       ('item, item', 'invalid', False)]:
            with self.subTest(items=items, error=error):
                text = src.replace('item, item', items)
                files = SourceFiles({'test_bundle.py': text, 'records.py': impl.replace('duplicate', error)})
                row = (b'test_bundle.py', 'test', 'text', 'test_duplicate_observation', 7, 7, text)
                hit = selected_block(files, [row], q)
                self.assertEqual(bool(hit), expected)
                if hit:
                    self.assertEqual((hit[0][4], hit[1][4]), (7, 4))

    def test_locally_constructed_receiver_must_keep_its_method(self):
        test = ('import pytest\nfrom writers import Ledger\n'
                'def test_stale_epoch():\n    writer = Ledger()\n'
                '    with pytest.raises(ValueError):\n        writer.append(1)')
        impl = ('class Ledger:\n    def append(self, epoch):\n'
                '        if epoch != self.current:\n            raise ValueError("stale epoch")')
        for replace in (False, True):
            text = test.replace('    with', '    writer.append = fake\n    with') if replace else test
            files = SourceFiles({'test_writer.py': text, 'writers.py': impl})
            row = (b'test_writer.py', 'test', 'text', 'test_stale_epoch', 4, 4, text)
            hit = selected_block(files, [row], tokens('which append guard rejects a stale epoch?'))
            self.assertEqual(bool(hit), not replace)

    def test_collected_method_reaches_only_generated_dataclass_initializer(self):
        from nexa_code.pairing import Sources

        class StaticFiles(SourceFiles):
            resolve = Sources.resolve

            @property
            def cache(self):
                return self.sources

        test = ('import pytest\nfrom jobs import Group\n'
                'class TestGroups:\n    def test_duplicate_group_name(self):\n'
                '        with pytest.raises(ValueError, match="duplicate name"):\n'
                '            Group(["a", "a"])')
        for decorator, init, container, expected in [
                ('@dataclass', '', 'TestGroups', True),
                ('@dataclass(init=False)', '', 'TestGroups', False),
                ('@dataclass', '    def __init__(self, names): pass\n', 'TestGroups', False),
                ('@dataclass', '', 'Helper', False)]:
            with self.subTest(decorator=decorator, init=init, container=container):
                impl = ('from dataclasses import dataclass\n' + decorator + '\nclass Group:\n'
                        '    names: list\n' + init + '    def __post_init__(self):\n'
                        '        if len(set(self.names)) != len(self.names):\n'
                        '            raise ValueError("duplicate name")')
                files = StaticFiles({'test_groups.py': test.replace('TestGroups', container), 'jobs.py': impl})
                row = (b'test_groups.py', 'test', 'text', 'test_duplicate_group_name', 6, 6, '')
                pair = selected_block(files, [row], tokens('Which group rejects a duplicate name?'))
                self.assertEqual(bool(pair), expected)
                if pair:
                    self.assertEqual((pair[0][4], pair[1][4]), (6, 7))
