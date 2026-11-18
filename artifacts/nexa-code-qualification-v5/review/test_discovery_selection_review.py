"""Independent v5 discovery/selection review using invented committed repositories."""
from dataclasses import replace
import unittest

import test_source_search
from nexa_code import build_index
from nexa_code.repository import Revision
from nexa_code.retrieval import ranked_candidates,revision_snapshot
from nexa_code.service import retrieve


class DiscoverySelectionReview(unittest.TestCase):
    setUp=test_source_search.SourceSearchTests.setUp
    git=test_source_search.SourceSearchTests.git
    snapshot=test_source_search.SourceSearchTests.snapshot

    def test_body_only_subject_is_discovered_without_title_pressure(self):
        sha=self.snapshot({'logic.py':"def examine(record):\n    if record['parcel']['expiry'] < 0:\n        raise ValueError('expired parcel')\n    return record\n"})
        result=retrieve(self.config,'Locate parcel expiry validation.',repo='demo',sha=sha)
        self.assertEqual(result['status'],'source_evidence')
        self.assertEqual([p['symbol'] for p in result['excerpts']],['examine'])
        self.assertNotIn('behavior_proof',result)

    def test_qualified_field_owner_cannot_come_from_unrelated_annotation(self):
        source="class WorkerSpec:\n    timeout_seconds = 5\n\nclass Noise:\n    '''WorkerSpec.reserved_slots declaration reference.'''\n    note: 'WorkerSpec.reserved_slots'\n"
        ns={};exec(source,ns)
        self.assertFalse(hasattr(ns['WorkerSpec'],'reserved_slots'))
        sha=self.snapshot({'owners.py':source})
        result=retrieve(self.config,'Show `WorkerSpec.reserved_slots` field.',repo='demo',sha=sha)
        self.assertEqual(result['status'],'insufficient_evidence')
        self.assertEqual(result['excerpts'],[])

    def test_qualified_field_positive_retains_its_actual_owner(self):
        sha=self.snapshot({'owners.py':"class WorkerSpec:\n    reserved_slots = 5\n\nclass Noise:\n    '''WorkerSpec.reserved_slots reference.'''\n    note: 'WorkerSpec.reserved_slots'\n"})
        result=retrieve(self.config,'Show `WorkerSpec.reserved_slots` field.',repo='demo',sha=sha)
        self.assertEqual(result['status'],'source_evidence')
        self.assertEqual([p['symbol'] for p in result['excerpts']],['WorkerSpec'])
        self.assertNotIn('behavior_proof',result)

    def test_role_filter_uses_basename_not_test_prefixed_directory(self):
        paths={'test_support/helpers.py','nested/test_support/other.py','normal.py','tests/test_packet.py','nested/test_packet.py'}
        sha=self.snapshot({p:'def parcel_marker():\n    pass\n' for p in paths})
        build_index(self.config,'demo',sha)
        rev=Revision(self.config,'demo',sha)
        with revision_snapshot(rev,'',1) as (db,params,_):
            impl=ranked_candidates(db,params,'"parcel_marker"',20,'definition',role='implementation')
            tests=ranked_candidates(db,params,'"parcel_marker"',20,'definition',role='test')
        self.assertEqual({p[0].decode() for p in impl},{'normal.py','test_support/helpers.py','nested/test_support/other.py'})
        self.assertEqual({p[0].decode() for p in tests},{'tests/test_packet.py','nested/test_packet.py'})

    def test_role_pool_retains_scope_and_git_policy_before_limit(self):
        sha=self.snapshot({p:'def parcel_marker():\n    pass\n' for p in ['allowed/core.py','allowed/secret.py','forbidden/core.py']})
        config=replace(self.config,ignore_names=self.config.ignore_names|{'secret.py'})
        build_index(config,'demo',sha)
        rev=Revision(config,'demo',sha)
        with revision_snapshot(rev,'allowed',1) as (db,params,_):
            rows=ranked_candidates(db,params,'"parcel_marker"',1,'definition',role='implementation')
        self.assertEqual([p[0].decode() for p in rows],['allowed/core.py'])
        result=retrieve(config,'Show parcel_marker function.',repo='demo',sha=sha,scope='allowed')
        self.assertEqual({p['path'] for p in result['excerpts']},{'allowed/core.py'})
        self.assertNotIn('behavior_proof',result)

    def test_compound_verification_request_retains_proof_obligations(self):
        from nexa_code.query_intent import intent
        for question in ['Show the test and verify it actually rejects expired parcels.','Locate test_packet and verify its failure behavior.']:
            with self.subTest(question=question):
                self.assertEqual(intent(question),'proof')
        self.assertEqual(intent('Find the test that checks expired parcel rejection.'),'test_source')
