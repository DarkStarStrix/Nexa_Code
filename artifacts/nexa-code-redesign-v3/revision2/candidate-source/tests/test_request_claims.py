"""Request framing must not change claims; modifiers must not disappear."""
import unittest
from nexa_code.request_claims import parse_relationship_request

class RequestClaimTests(unittest.TestCase):
    def test_request_frames_preserve_typed_claim(self):
        prefixes = ['Which test checks that ', 'Show me the assertion verifying ',
                    'Find the regression demonstrating ', 'Locate the test reporting ',
                    'Identify the assertion confirming ', 'Point me to the regression proving ']
        claims = [
            ('checkpoint bytes stay intact after serialization failure', 'checkpoint_byte_preservation'),
            ('previous checkpoint bytes after a failed save', 'checkpoint_byte_preservation'),
            ('serialization failure leaves the old checkpoint intact', 'checkpoint_byte_preservation'),
            ('HF inspection errors have exit code 2', 'launcher_inspection_diagnostic'),
            ('HF inspection is rejected', 'launcher_inspection_diagnostic'),
            ('the launcher rejects unsupported backend inspection', 'launcher_inspection_diagnostic'),
        ]
        for claim, kind in claims:
            expected = parse_relationship_request(prefixes[0] + claim + '?')
            self.assertIsNotNone(expected, claim)
            for prefix in prefixes:
                with self.subTest(prefix=prefix, claim=claim):
                    result = parse_relationship_request(prefix + claim + '?')
                    self.assertEqual(result, expected)
                    self.assertEqual(result.kind, kind)

    def test_failure_refers_to_the_named_serialization_event(self):
        request = parse_relationship_request('Where is the checkpoint replacement after serialization, and which test checks preserved bytes after failure?')
        self.assertIsNotNone(request)
        self.assertEqual(request.condition, 'serialization_failure')
        self.assertIsNone(parse_relationship_request('Where is the checkpoint replacement after serialization, and which test checks preserved bytes after disk failure?'))

    def test_constraints_do_not_get_erased(self):
        base = ['checkpoint bytes stay intact after serialization failure',
                'HF inspection errors have exit code 2']
        modifiers = [' using encryption', ' on Windows', ' within 2 milliseconds',
                     ' every time', ' twice', ' and writes a receipt', ' with TF',
                     ' before the operation', ' using compression', ' without validation']
        for claim in base:
            for modifier in modifiers:
                with self.subTest(claim=claim, modifier=modifier):
                    self.assertIsNone(parse_relationship_request('Which test proves ' + claim + modifier + '?'))

    def test_polarity_and_unwitnessed_claims(self):
        for claim in ['HF inspection never fails', 'HF inspection accepts unsupported backends',
                      'HF inspection exits with code 99', 'Unsloth inspection is rejected',
                      'checkpoint bytes stay intact after successful serialization',
                      'checkpoint bytes stay intact after disk failure',
                      'checkpoint bytes stay intact before serialization failure',
                      'HF inspection errors have exit code 2 or 3']:
            with self.subTest(claim=claim):
                self.assertIsNone(parse_relationship_request('Which test proves ' + claim + '?'))
