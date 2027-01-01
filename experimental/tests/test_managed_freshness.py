"""Test reuse at the filesystem, source, navigation and Git event boundaries."""

from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from experimental.navigator import maintenance as m, projection, retention
from experimental.navigator.managed import ManagedServer
from experimental.tests import test_managed_health


class Freshness(unittest.TestCase):
    git = test_managed_health.Health.git
    commit = test_managed_health.Health.commit
    cli = test_managed_health.Health.cli

    def setUp(self):
        test_managed_health.Health.setUp(self)
        m.configure(self.home)

    def test_remount_reuses_original_but_replacement_invalidates(self):
        original = Path.stat
        device = 101

        def stat(path, *args, **kwargs):
            info = original(path, *args, **kwargs)
            if path != self.index:
                return info
            return SimpleNamespace(
                **{
                    k: getattr(info, k)
                    for k in dir(info)
                    if k.startswith("st_") and k not in ("st_birthtime", "st_dev")
                },
                st_birthtime=1234567.125,
                st_dev=device,
            )

        with patch.object(Path, "stat", stat):
            m.repair(self.rev)
            nav = m.path_for(self.rev)
            first = nav.stat()
            device = 202
            with patch.object(m, "prepare", side_effect=AssertionError("rebuilt")):
                self.assertEqual(m.health(self.rev)["navigation"], "ready")
                self.assertTrue(m.repair(self.rev)["reused"])
            self.assertTrue(os.path.samestat(first, nav.stat()))
            replacement = self.home / "replacement"
            shutil.copyfile(self.index, replacement)
            os.replace(replacement, self.index)
            self.assertEqual(m.health(self.rev)["navigation"], "mismatch")

    def test_birth_time_and_redirected_origin(self):
        info = SimpleNamespace(st_dev=100, st_ino=7, st_birthtime=22.5)
        self.assertEqual(projection.source_device(self.index, info, register=True), 100)
        info.st_birthtime += 1
        self.assertNotEqual(projection.source_device(self.index, info), 100)
        origin = self.index.with_suffix(".sqlite.origin")
        origin.unlink()
        origin.symlink_to(self.config)
        with self.assertRaises(OSError):
            projection.source_device(self.index, info)

    def test_incremental_identical_ast_and_no_stale_facts(self):
        (self.root / "shared.py").write_text("def shared():\n    return 99\n")
        first = self.commit(2)
        m.repair(first)
        second = self.commit(3)
        result = m.repair(second)
        self.assertEqual(result["update_mode"], "incremental")
        self.assertEqual(result["extracted_blobs"], 1)
        self.assertEqual(result["statement_blobs_reused"], 1)
        self.assertEqual(result["statement_blobs_extracted"], 1)

        def facts():
            with closing(sqlite3.connect(m.path_for(second))) as db:
                return db.execute(
                    "SELECT * FROM statements ORDER BY oid,owner"
                ).fetchall()

        incremental = facts()
        m.path_for(second).unlink()
        with closing(sqlite3.connect(m.path_for(first))) as db, db:
            db.execute("UPDATE statements SET facts=x'00'")
        self.assertEqual(m.repair(second)["statement_blobs_reused"], 0)
        self.assertEqual(facts(), incremental)
        m.path_for(second).unlink()
        with closing(sqlite3.connect(m.path_for(first))) as db, db:
            db.execute("UPDATE meta SET stamp='stale'")
        rebuilt = m.repair(second)
        self.assertEqual(rebuilt["statement_blobs_reused"], 0)
        self.assertEqual(rebuilt["statement_blobs_extracted"], 2)
        self.assertEqual(facts(), incremental)

    def test_delayed_event_is_skipped_and_duplicate_does_not_publish(self):
        newest = self.commit(2)
        args = ("refresh", "--workspace", self.root, "--if-current", "--sha")
        stale = self.cli(*args, self.rev.sha)
        self.assertEqual(stale["skipped"], "superseded")
        self.assertFalse(self.index.exists())
        self.assertFalse(self.cli(*args, newest.sha)["reused"])
        last = m._receipt_path(newest).read_bytes()
        self.assertTrue(self.cli(*args, newest.sha)["reused"])
        self.assertEqual(m._receipt_path(newest).read_bytes(), last)
        self.assertEqual(json.loads(last)["reason"], "published")
        self.assertEqual(m.health(self.rev)["source"], "missing")

    def test_admission_preserves_usable_pins(self):
        m.repair(self.rev)
        other = self.commit(2)
        with patch.object(retention, "PROFILE_BUDGET", 1):
            with self.assertRaisesRegex(OSError, "budget reached"):
                m.repair(other)
            self.assertTrue(m.repair(self.rev)["reused"])
        self.assertEqual(m.health(other)["source"], "missing")
        self.assertEqual(m.health(self.rev)["navigation"], "ready")

    def test_idle_source_only_then_just_in_time_and_warm_commit(self):
        args = (
            "refresh",
            "--workspace",
            self.root,
            "--if-current",
            "--when-active",
            "--sha",
        )
        cold = self.cli(*args, self.rev.sha)
        self.assertTrue(cold["navigation_deferred"])
        self.assertEqual((cold["source"], cold["navigation"]), ("ready", "missing"))
        self.assertFalse(m.path_for(self.rev).exists())
        server = ManagedServer(self.context, self.cfg, route=True)
        self.addCleanup(server.close)
        page = server.call(
            "investigate",
            dict(
                workspace=str(self.root),
                question="What does value return?",
                context=[],
                path="app.py",
                start=1,
                end=1,
            ),
        )
        self.assertIn("return 1", page["items"][0][-1])
        self.assertEqual(page["origin"], "git")
        answer = server.call(
            "investigate", {"resume": page["resume"], "collect": "wait"}
        )
        self.assertEqual(answer["state"], "ready")
        self.assertTrue(retention.recently_used(self.root, self.home))
        next_rev = self.commit(2)
        self.assertEqual(self.cli(*args, next_rev.sha)["navigation"], "ready")
        with patch.object(retention.time, "time", return_value=time.time() + 1801):
            later = self.commit(3)
            self.assertTrue(
                m.repair(later, current_workspace=str(self.root), when_active=True)[
                    "navigation_deferred"
                ]
            )
            self.assertFalse(m.path_for(later).exists())

    def test_trimming_preserves_linked_detached_and_unowned(self):
        m.repair(self.rev)
        self.git("worktree", "add", "--detach", str(self.base / "linked"), self.rev.sha)
        stale = self.commit(2)
        m.repair(stale)
        legacy = self.commit(3)
        m.repair(legacy)
        with closing(sqlite3.connect(m.path_for(legacy))) as db:
            db.execute("PRAGMA application_id=0")
        current = self.commit(4)
        m.repair(current)
        with patch.object(retention, "RECENT", 0):
            self.assertEqual(retention.retire_navigation(current), 0)
            with patch.object(retention, "GRACE_SECONDS", 0):
                self.assertGreater(retention.retire_navigation(current), 0)
        for pin in (self.rev, current, legacy):
            self.assertEqual(m.health(pin)["navigation"], "ready")
        self.assertEqual(m.health(stale)["navigation"], "missing")
        self.assertEqual(m.health(stale)["source"], "ready")
