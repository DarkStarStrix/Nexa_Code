import unittest

from nexa_code.observed_candidates import literal_result_candidates
from nexa_code.pairing import tokens
from test_candidate_selection import SourceFiles


class LiteralResultTests(unittest.TestCase):
    def candidate(self, statement='return re.sub("x", scrub, text)', prefix=''):
        test = ('from clean import clean\ndef test_clean_url_marker():\n'
                '    assert clean("bad") == "prefix [REMOVED_URL]"')
        source = ('import re\ndef clean(text):\n' + prefix +
                  '    def scrub(match):\n        return "[REMOVED_URL]"\n    ' + statement)
        sources = SourceFiles({'test_clean.py': test, 'clean.py': source})
        row = (b'test_clean.py', 'blob', 'text', 'test_clean_url_marker', 3, 3, test)
        return literal_result_candidates(sources, [row], tokens('Which clean URL marker is returned?'))

    def test_regex_callback_return_matches_observed_string(self):
        pair = self.candidate()
        self.assertEqual((pair[0][4], pair[1][4]), (3, 4))

    def test_unused_callback_and_replaced_regex_binding_are_not_followed(self):
        self.assertIsNone(self.candidate('return text'))
        self.assertIsNone(self.candidate(prefix='    re = other\n'))
        self.assertIsNone(self.candidate('return re.sub("x", other, text)'))
