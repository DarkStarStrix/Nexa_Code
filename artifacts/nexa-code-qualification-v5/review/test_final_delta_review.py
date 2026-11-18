"""Independent checks of final v5 nested-owner and coordinated-proof deltas."""
import unittest
import test_source_search
from nexa_code.service import retrieve
from nexa_code.query_intent import intent

class FinalDeltaReview(unittest.TestCase):
    setUp=test_source_search.SourceSearchTests.setUp
    git=test_source_search.SourceSearchTests.git
    snapshot=test_source_search.SourceSearchTests.snapshot

    def test_nested_owner_field_list_is_bound_to_nested_class(self):
        sha=self.snapshot({'owners.py':'class Outer:\n    class WorkerSpec:\n        reserved_slots = 5\n        timeout_seconds = 30\n\nclass Noise:\n    note = "Outer.WorkerSpec reserved_slots timeout_seconds"\n'})
        result=retrieve(self.config,'Show fields of `Outer.WorkerSpec`.',repo='demo',sha=sha)
        self.assertEqual(result['status'],'source_evidence')
        self.assertEqual([p['symbol'] for p in result['excerpts']],['Outer.WorkerSpec'])
        self.assertNotIn('behavior_proof',result)

    def test_missing_nested_member_cannot_be_supplied_by_other_class(self):
        sha=self.snapshot({'owners.py':'class Outer:\n    class WorkerSpec:\n        timeout_seconds = 30\n\nclass Noise:\n    reserved_slots = 5\n    note = "Outer.WorkerSpec.reserved_slots"\n'})
        result=retrieve(self.config,'Show `Outer.WorkerSpec.reserved_slots` field.',repo='demo',sha=sha)
        self.assertEqual(result['status'],'insufficient_evidence')
        self.assertEqual(result['excerpts'],[])

    def test_mixed_ensure_and_make_sure_remain_proof_requests(self):
        for question in ['Show the test and ensure it rejects expired parcels.','Locate test_packet and make sure its failure behavior is correct.','Show the test and validate its behavior.','Find the test and confirm it rejects bad packets.']:
            with self.subTest(question=question):
                self.assertEqual(intent(question),'proof')
        self.assertEqual(intent('Show the test that ensures expired parcels are rejected.'),'test_source')
        self.assertEqual(intent('Find test_packet.'),'test_source')
        self.assertEqual(intent('Does test_packet reject bad packets?'),'proof')
