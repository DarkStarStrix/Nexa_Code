"""Managed diagnostics and explicit preparation use only temporary local data."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from nexa_code.index import build_index
from nexa_code.repository import Revision
from experimental.local_storage import CloudPlaceholder
from experimental.navigator import maintenance as m
from experimental.navigator.search import Catalog
from experimental.tests import test_connect


class Health(unittest.TestCase):
    git = test_connect.Connected.git

    def setUp(self):
        test_connect.Connected.setUp(self)
        self.home = self.base / "managed"
        self.index = self.home / "source.sqlite"
        self.context = self.home / "context"
        (self.root / "guide.md").write_text("# Guide\nDo the work.\n")
        self.rev = self.commit(1)
        m.configure(self.home, create=False)

    def commit(self, value):
        (self.root / "app.py").write_text(f"def value(): return {value}\n")
        self.git("add", ".")
        self.git("commit", "-m", "fixture")
        return Revision.at_head(self.cfg, "demo")

    def cli(self, *args):
        run = subprocess.run(
            [
                test_connect.RUN,
                "-m",
                "experimental.managed",
                "--home",
                self.home,
                *args,
            ],
            env=dict(os.environ, HOME=str(self.base)),
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_read_only_cli_distinguishes_missing_git_and_missing_cache(self):
        self.assertEqual(os.environ["GIT_NO_LAZY_FETCH"], "1")
        cold = self.cli("health", "--workspace", self.root)
        self.assertEqual((cold["sha"], cold["git"]), (self.rev.sha, "ready"))
        self.assertIn("source_missing", cold["repair_reasons"])
        self.assertIsNone(cold["last_preparation"])
        gone = self.cli("health", "--repo", "demo", "--sha", "a" * 40)
        self.assertEqual(gone["repair_reasons"], ["git_unavailable"])
        self.assertIsNone(gone["sha"])
        self.assertEqual(gone["source"], "unknown")
        self.assertFalse(self.home.exists())

    def test_private_receipts_are_revision_bound_and_failures_are_recorded(self):
        m.configure(self.home)
        with patch.object(m.shutil, "disk_usage", return_value=SimpleNamespace(free=1)):
            with self.assertRaisesRegex(OSError, "Insufficient space"):
                m.repair(self.rev)
        failed = m.health(self.rev)["last_preparation"]
        self.assertEqual(
            (failed["status"], failed["reason"]), ("failed", "insufficient_storage")
        )
        m.repair(self.rev)
        path = m._receipt_path(self.rev)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        ready = m.health(self.rev, self.context)
        self.assertEqual(ready["last_preparation"]["status"], "ready")
        self.assertEqual(ready["repair_reasons"], [])
        self.assertEqual(
            ready["storage_bytes"]["navigation"], m.path_for(self.rev).stat().st_size
        )
        self.assertGreaterEqual(
            ready["storage_bytes"]["source"], self.index.stat().st_size
        )
        other = self.commit(2)
        self.assertIsNone(m.health(other)["last_preparation"])
        spoof = m._receipt_path(other)
        spoof.write_bytes(path.read_bytes())
        spoof.chmod(0o600)
        state = m.health(other)
        self.assertIsNone(state["last_preparation"])
        self.assertIn("receipt_unavailable", state["repair_reasons"])
        self.assertEqual(state["source"], "missing")

    def test_missing_mismatch_and_unprepared_cached_catalog(self):
        m.configure(self.home)
        build_index(self.cfg, "demo", self.rev.sha)
        self.assertEqual(m.health(self.rev)["repair_reasons"], ["navigation_missing"])
        m.repair(self.rev)
        with closing(sqlite3.connect(m.path_for(self.rev))) as db, db:
            db.execute("UPDATE meta SET stamp='stale'")
        cached = Catalog(self.rev)
        self.assertIsNone(cached.prepared)
        self.assertTrue(cached.current(self.rev))
        state = m.health(self.rev, cached=cached)
        self.assertEqual(state["navigation"], "mismatch")
        self.assertIn("navigation_mismatch", state["repair_reasons"])
        m.repair(self.rev)
        self.assertEqual(m.health(self.rev)["navigation"], "ready")

    def test_quiescent_health_creates_no_files_and_live_wal_is_visible(self):
        m.configure(self.home)
        build_index(self.cfg, "demo", self.rev.sha)
        before = set(self.home.rglob("*"))
        self.assertEqual(m.health(self.rev)["source"], "ready")
        self.assertEqual(set(self.home.rglob("*")), before)
        other = self.commit(2)
        with closing(sqlite3.connect(self.index)) as reader:
            reader.execute("BEGIN")
            reader.execute("SELECT id FROM snapshots").fetchall()
            build_index(self.cfg, "demo", other.sha)
            self.assertGreater(Path(str(self.index) + "-wal").stat().st_size, 0)
            self.assertEqual(m.health(other)["source"], "ready")

    def test_no_unsafe_database_or_sidecar_open(self):
        m.configure(self.home)
        with patch.object(
            m.sqlite3, "connect", side_effect=AssertionError("unsafe open")
        ):
            for suffix in ("", "-shm", "-wal", "-journal"):
                with self.subTest(suffix=suffix):
                    link = Path(str(self.index) + suffix)
                    link.symlink_to(self.config)
                    self.assertEqual(m.health(self.rev)["source"], "unavailable")
                    with self.assertRaises(OSError):
                        m.repair(self.rev)
                    link.unlink()
            with patch.object(m, "local_db", side_effect=CloudPlaceholder()):
                health = m.health(self.rev)
                self.assertIn("source_cloud_placeholder", health["repair_reasons"])

    def test_manifest_is_explicit_and_commit_bound(self):
        manifest = self.base / "approved.json"
        collection = dict(
            repo="demo", sha=self.rev.sha, documents=["guide.md"], receipts=[]
        )
        manifest.write_text(json.dumps(collection))
        fresh = self.cli("refresh", "--workspace", self.root, "--manifest", manifest)
        self.assertEqual(fresh["context"], "ready")
        self.assertGreater(fresh["storage_bytes"]["context"], 0)
        self.assertTrue(fresh["context_generation"])
        redirected = self.base / "redirect.json"
        redirected.symlink_to(manifest)
        with self.assertRaisesRegex(ValueError, "Redirected"):
            m.repair(self.rev, manifest=redirected)
        manifest.write_text(json.dumps(dict(collection, sha="a" * 40)))
        with self.assertRaisesRegex(ValueError, "commit"):
            m.repair(self.rev, manifest=manifest)
        health = m.health(self.rev, self.context)
        self.assertEqual(health["context"], "ready")
        self.assertEqual(health["last_preparation"]["reason"], "context_failed")

    def test_receipt_publication_error_preserves_prior_receipt(self):
        m.configure(self.home)
        m.repair(self.rev)
        receipt = m._receipt_path(self.rev)
        before = receipt.read_bytes()
        with patch.object(m.os, "replace", side_effect=OSError("publication failed")):
            with self.assertRaisesRegex(OSError, "publication failed"):
                m.repair(self.rev)
        self.assertEqual(receipt.read_bytes(), before)
        receipt.unlink()
        receipt.symlink_to(self.config)
        self.assertIn("receipt_unavailable", m.health(self.rev)["repair_reasons"])
        with self.assertRaisesRegex(OSError, "Redirected preparation receipt"):
            m.repair(self.rev)
        self.assertTrue(receipt.is_symlink())

    def test_unsafe_derived_sidecars_do_not_hide_healthy_source(self):
        m.configure(self.home)
        m.repair(self.rev)
        nav = m.path_for(self.rev)
        context = m.location(self.context, self.rev)
        Path(str(nav) + "-shm").symlink_to(self.config)
        Path(str(context) + "-journal").symlink_to(self.config)
        with patch.object(m.sqlite3, "connect", wraps=sqlite3.connect) as connect:
            report = m.health(self.rev, self.context)
        self.assertEqual(report["source"], "ready")
        self.assertEqual(report["navigation"], "unavailable")
        self.assertEqual(report["context"], "unavailable")
        self.assertEqual(connect.call_count, 1)
        self.assertTrue(connect.call_args.args[0].startswith(self.index.as_uri() + "?"))
