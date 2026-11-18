"""Independent publication-boundary tests using Git-object-shaped immutable fixtures."""
import hashlib
from pathlib import PurePosixPath
from types import SimpleNamespace
import unittest

from nexa_code.pairing import cached_source
from nexa_code.proof_integrity import fingerprint, verify
from nexa_code.evidence import verified_blob


def oid(raw):
    return hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()


class Sources:
    def __init__(self, files, committed):
        self.cache={}
        for path,text in files.items():
            self.cache[PurePosixPath(path)]=None if text is None else (oid(committed[path]),*cached_source(PurePosixPath(path),text.removesuffix('\n')))
    def load(self,path):
        path=PurePosixPath(path)
        self.cache.setdefault(path,None)
        return self.cache[path]


class Revision:
    sha='pinned-commit'
    def __init__(self,files,excluded=()):self.files=files;self.excluded=set(excluded)
    def tree_entries(self,sha,*paths,exact):
        assert sha==self.sha and exact
        for path in paths:
            if path in self.files:
                yield path,None if path in self.excluded else SimpleNamespace(path=path,oid=oid(self.files[path]))
    def read(self,entry):return self.files[entry.path]


class PublicationIntegrityIndependentReview(unittest.TestCase):
    def fixture(self):
        return {'tests/test_packet.py':b'def test_packet():\n    pass\n','pkg/guard.py':b'def reject():\n    raise ValueError("missing parcel checksum")\n','pkg/wrapper.py':b'def submit():\n    return reject()\n','pkg/factory.py':b'def build():\n    return Reader()\n','pkg/__init__.py':b''}
    def records(self,committed,indexed=None,declared=True):
        indexed=indexed or {p:v.decode() for p,v in committed.items()}
        proof={'test_path':'tests/test_packet.py','target_path':'pkg/guard.py'}
        if declared:proof['dependencies']=[{'path':p,'blob':oid(v)} for p,v in committed.items() if indexed.get(p) is not None]
        return fingerprint(Sources(indexed,committed),{'behavior_proof':proof})['proof_verification']
    def check(self,committed,records,scope='',excluded=()):
        rev=Revision(committed,excluded)
        verify(rev,rev.read,records,scope,verified_blob)
    def test_verified_positive_closure_accepts_and_internal_fingerprints_present(self):
        files=self.fixture();records=self.records(files)
        self.check(files,records)
        self.assertEqual({r['path'] for r in records},set(files))
        self.assertTrue(all('text_sha256' in r for r in records))
    def test_corrupt_unexcerpted_wrapper_text_with_unchanged_git_oid_rejected(self):
        files=self.fixture();indexed={p:v.decode() for p,v in files.items()};indexed['pkg/wrapper.py']='def submit():\n    return None\n'
        with self.assertRaisesRegex(ValueError,'index text disagrees'):
            self.check(files,self.records(files,indexed))
    def test_corrupt_unexcerpted_factory_fallback_cache_closure_rejected(self):
        files=self.fixture();indexed={p:v.decode() for p,v in files.items()};indexed['pkg/factory.py']='def build():\n    return None\n'
        with self.assertRaisesRegex(ValueError,'index text disagrees'):
            self.check(files,self.records(files,indexed,declared=False))
    def test_excluded_package_initializer_cannot_be_treated_as_absent(self):
        files=self.fixture();indexed={p:v.decode() for p,v in files.items()};indexed['pkg/__init__.py']=None
        with self.assertRaisesRegex(ValueError,'missing indexed dependency exists'):
            self.check(files,self.records(files,indexed),excluded={'pkg/__init__.py'})
    def test_unindexed_conftest_cannot_be_treated_as_absent(self):
        files=self.fixture();files['tests/conftest.py']=b'def fixture():\n    pass\n';indexed={p:v.decode() for p,v in files.items()};indexed['tests/conftest.py']=None
        with self.assertRaisesRegex(ValueError,'missing indexed dependency exists'):
            self.check(files,self.records(files,indexed))
    def test_out_of_scope_causal_dependency_rejected(self):
        files=self.fixture()
        with self.assertRaisesRegex(ValueError,'outside the selected scope'):
            self.check(files,self.records(files),scope='tests')
    def test_declared_dependency_oid_mismatch_rejected_before_publication(self):
        files=self.fixture();records=self.records(files);records[0]['blob']='0'*40
        with self.assertRaisesRegex(ValueError,'eligible Git tree'):
            self.check(files,records)


class ProofBudgetPublicationReview(unittest.TestCase):
    def setUp(self):
        import test_source_search
        test_source_search.SourceSearchTests.setUp(self)
    def git(self,*args):
        import test_source_search
        return test_source_search.SourceSearchTests.git(self,*args)
    def snapshot(self,files):
        import test_source_search
        return test_source_search.SourceSearchTests.snapshot(self,files)
    def test_over_budget_whole_line_drops_proof_in_direct_and_service_responses(self):
        from nexa_code import build_index, read_evidence
        from nexa_code.service import retrieve
        message='missing parcel checksum '+'x'*1800
        sha=self.snapshot({'p/guard.py':f'def verify(record):\n    if not record:\n        raise ValueError({message!r})\n','tests/test_packet.py':"import pytest\nfrom p.guard import verify\ndef test_checksum():\n    with pytest.raises(ValueError, match='checksum'):\n        verify('')\n"})
        build_index(self.config,'demo',sha)
        question='Where is missing parcel checksum rejected and tested?'
        for result in (read_evidence(self.config,'demo',sha,question,max_bytes=1024),retrieve(self.config,question,repo='demo',sha=sha,max_bytes=1024)):
            self.assertEqual(result['status'],'budget_exceeded')
            self.assertEqual(result['excerpts'],[])
            self.assertNotIn('behavior_proof',result)
            self.assertNotIn('assertion_match',result)
            self.assertNotIn('fixture_call',result)

    def test_unexcerpted_wrapper_index_tamper_rejected_by_actual_publisher(self):
        import os
        import sqlite3
        from nexa_code import build_index, read_evidence
        sha=self.snapshot({'p/guard.py':"def validate(record):\n    if not record:\n        raise ValueError('missing parcel checksum')\n",'p/wrapper.py':"from p.guard import validate\ndef submit(record):\n    return None\n",'tests/test_packet.py':"import pytest\nfrom p.wrapper import submit\ndef test_checksum():\n    with pytest.raises(ValueError, match='checksum'):\n        submit('')\n"})
        build_index(self.config,'demo',sha)
        question='Where is missing parcel checksum rejected and tested?'
        baseline=read_evidence(self.config,'demo',sha,question)
        self.assertNotEqual(baseline['status'],'supported_relationship')
        self.assertNotIn('behavior_proof',baseline)
        with sqlite3.connect(self.config.code_index_path) as db:
            changed=db.execute("UPDATE spans SET body=replace(body,'return None','return validate(record)') WHERE kind='text' AND key IN (SELECT key FROM variants WHERE path=?)",(os.fsencode('p/wrapper.py'),)).rowcount
            self.assertGreater(changed,0)
        with self.assertRaisesRegex(ValueError,'index text disagrees'):
            read_evidence(self.config,'demo',sha,question)

    def _assert_real_excluded_dependency_is_not_absent(self,path,body):
        from dataclasses import replace
        from nexa_code import build_index, read_evidence
        sha=self.snapshot({'p/guard.py':"def verify(record):\n    raise ValueError('missing parcel checksum')\n",path:body,'tests/test_packet.py':"import pytest\nfrom p.guard import verify\ndef test_checksum():\n    with pytest.raises(ValueError, match='checksum'):\n        verify('')\n"})
        config=replace(self.config,ignore_names=self.config.ignore_names|{PurePosixPath(path).name})
        build_index(config,'demo',sha)
        with self.assertRaisesRegex(ValueError,'missing indexed dependency exists'):
            read_evidence(config,'demo',sha,'Where is missing parcel checksum rejected and tested?')

    def test_actual_excluded_package_initializer_rejected_before_publication(self):
        self._assert_real_excluded_dependency_is_not_absent('p/__init__.py',"raise RuntimeError('package never initialized')\n")

    def test_actual_excluded_conftest_rejected_before_publication(self):
        self._assert_real_excluded_dependency_is_not_absent('tests/conftest.py',"raise RuntimeError('test environment never initialized')\n")
