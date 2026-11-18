"""Independent missing-span/empty-module tests for the index reader boundary."""

import hashlib
from pathlib import PurePosixPath
import sqlite3
import unittest

from nexa_code.pairing import Sources


class EmptyModuleIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE variants(id INTEGER, path BLOB, key TEXT, oid TEXT);
            CREATE TABLE members(snapshot INTEGER, variant INTEGER);
            CREATE TABLE blobs(key TEXT, state TEXT);
            CREATE TABLE spans(key TEXT, start INTEGER, body TEXT, kind TEXT);
        """)
        self.path = PurePosixPath("pkg/__init__.py")

    def variant(self, oid, state="ok", membership=True, metadata=True):
        self.db.execute(
            "INSERT INTO variants VALUES(1,?,?,?)",
            (bytes(str(self.path), "utf8"), "source-key", oid),
        )
        if membership:
            self.db.execute("INSERT INTO members VALUES(1,1)")
        if metadata:
            self.db.execute("INSERT INTO blobs VALUES('source-key',?)", (state,))

    def load(self, prefix=b""):
        return Sources(self.db, (1, prefix, prefix)).load(self.path)

    def test_only_exact_sha1_or_sha256_empty_blob_identity_loads_without_spans(self):
        for algorithm in ("sha1", "sha256"):
            with self.subTest(algorithm=algorithm):
                self.db.execute("DELETE FROM variants")
                self.db.execute("DELETE FROM members")
                self.db.execute("DELETE FROM blobs")
                oid = hashlib.new(algorithm, b"blob 0\0").hexdigest()
                self.variant(oid)
                source = self.load()
                self.assertIsNotNone(source)
                self.assertEqual(source[0], oid)
                self.assertEqual(source[2].body, [])
                self.assertEqual("\n".join(source[1]), "")

    def test_nonempty_blob_with_missing_spans_never_becomes_empty_module(self):
        raw = b"execute_import_side_effect()\n"
        oid = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        self.variant(oid)
        self.assertIsNone(self.load())

    def test_empty_identity_still_requires_snapshot_membership_and_blob_metadata(self):
        oid = hashlib.sha1(b"blob 0\0").hexdigest()
        for membership, metadata in [(False, True), (True, False), (False, False)]:
            with self.subTest(membership=membership, metadata=metadata):
                self.db.execute("DELETE FROM variants")
                self.db.execute("DELETE FROM members")
                self.db.execute("DELETE FROM blobs")
                self.variant(oid, membership=membership, metadata=metadata)
                self.assertIsNone(self.load())

    def test_empty_identity_does_not_override_ineligible_metadata_or_scope(self):
        oid = hashlib.sha1(b"blob 0\0").hexdigest()
        for state in ("parse_error", "binary", "excluded", "missing"):
            with self.subTest(state=state):
                self.db.execute("DELETE FROM variants")
                self.db.execute("DELETE FROM members")
                self.db.execute("DELETE FROM blobs")
                self.variant(oid, state=state)
                self.assertIsNone(self.load())
        self.db.execute("UPDATE blobs SET state='ok'")
        self.assertIsNone(self.load(b"other/"))

    def test_ambiguous_metadata_does_not_admit_empty_module(self):
        self.variant(hashlib.sha1(b"blob 0\0").hexdigest())
        self.db.execute("INSERT INTO variants SELECT 2,path,key,oid FROM variants")
        self.db.execute("INSERT INTO members VALUES(1,2)")
        self.assertIsNone(self.load())


if __name__ == "__main__":
    unittest.main()
