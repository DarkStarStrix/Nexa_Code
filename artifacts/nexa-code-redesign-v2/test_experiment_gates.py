"""Adversarial semantic scores must never override admission or proof checks."""
import functools
import unittest
from unittest.mock import patch
import test_source_search
import nexa_code.service as service
from nexa_code.source_search import source_search


class ExperimentGateTests(unittest.TestCase):
    setUp = test_source_search.SourceSearchTests.setUp
    git = test_source_search.SourceSearchTests.git
    snapshot = test_source_search.SourceSearchTests.snapshot

    def test_semantic_rank_cannot_admit_inverse_or_comment_only_operation(self):
        self.snapshot({'engine.py':'''def save_archive(state):
    # restore archive state
    save_bytes(state)
def archive(state):
    """Restores archive state."""
    save_bytes(state)
def restore_archive(target, payload):
    target.load_state_dict(payload)
'''})
        def semantic(revision,question,scope):
            return [],{('engine.py','save_archive'):10000.0,('engine.py','archive'):10000.0}
        with patch.object(service,'source_search',functools.partial(source_search,semantic=semantic)):
            result=service.retrieve(self.config,'How does archive restoration work?')
        self.assertEqual([h['symbol'] for h in result['excerpts']],['restore_archive'])
        self.assertFalse(result['runtime_verified']);self.assertFalse(result['test_relationship_verified'])

    def test_proof_route_never_calls_semantic_source_search(self):
        self.snapshot({'engine.py':'def restore_archive(target, payload):\n    target.load_state_dict(payload)\n'})
        with patch.object(service,'source_search',side_effect=AssertionError('Proof must not invoke semantic source path')):
            result=service.retrieve(self.config,'Which test proves archive restoration always succeeds?')
        self.assertEqual(result['status'],'insufficient_evidence');self.assertEqual(result['excerpts'],[])
