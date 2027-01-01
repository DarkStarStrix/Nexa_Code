"""Paired state transitions on real Git repositories and SQLite indexes."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.index import build_index, CALL_INVENTORY_TABLE
from nexa_code.repository import Revision
from experimental.navigator.server import Navigator
from experimental.navigator.search import Catalog
from experimental.navigator import Session


class Incremental(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.repo = self.dir / "example"
        self.repo.mkdir()
        self.config = CodeConfig(
            sources=[RegistrySource("example", self.repo)], default_repo="example"
        )
        self.db = self.dir / "index.sqlite"
        env = patch.dict(os.environ, NEXA_CODE_INDEX_PATH=str(self.db))
        env.start()
        self.addCleanup(env.stop)
        self.git("init", "-b", "main")
        for pkg in ("a", "b"):
            folder = self.repo / pkg
            folder.mkdir()
            (folder / "__init__.py").touch()
            (folder / "provider.py").write_text("def supply():\n    return 1\n")
            (folder / "consumer.py").write_text(
                "from .provider import supply as local\n\ndef use():\n    return local()\n"
            )
        self.first = self.commit("base")
        build_index(self.config, "example", self.first)

    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "user.name=Fixture",
                *args,
            ],
            cwd=self.repo,
            text=True,
            stderr=subprocess.PIPE,
        ).strip()

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-m", message)
        return self.git("rev-parse", "HEAD")

    def trace(self, sha):
        rev = Revision(self.config, "example", sha)
        s = Session(self.config, repo=rev.repo, sha=sha, catalog=Catalog(rev))
        defs = s.run("discover", question="supply", symbols=["supply"], limit=2)
        callers = s.run(
            "follow", direction="callers", refs=[x["ref"] for x in defs["items"]]
        )
        return defs, callers

    def test_rename_invalidates_unchanged_importers(self):
        _, old = self.trace(self.first)
        self.assertEqual(
            [x["path"] for x in old["items"]], ["a/consumer.py", "b/consumer.py"]
        )
        (self.repo / "a/provider.py").rename(self.repo / "a/replacement.py")
        second = self.commit("move")
        self.assertEqual(
            build_index(self.config, "example", second)["update_mode"], "incremental"
        )
        incremental = self.trace(second)
        self.assertEqual(
            [x["path"] for x in incremental[1]["items"]], ["b/consumer.py"]
        )
        self.assertEqual(self.trace(self.first)[1], old)
        with patch.dict(
            os.environ, NEXA_CODE_INDEX_PATH=str(self.dir / "clean.sqlite")
        ):
            self.assertEqual(
                build_index(self.config, "example", second)["update_mode"], "full"
            )
            self.assertEqual(self.trace(second), incremental)

    def test_unpublished_membership_invisible_and_partial_inventory(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM members")
            self.assertEqual(len(self.trace(self.first)[1]["items"]), 2)
            db.rollback()
            db.execute(f"DELETE FROM {CALL_INVENTORY_TABLE}")
        self.assertEqual(self.trace(self.first)[1]["coverage"], "partial_index")

    def test_no_silent_retarget_after_missing_index(self):
        (self.repo / "other.py").write_text("def other(): pass\n")
        second = self.commit("second")
        server = Navigator(self.config)
        r = server.handle(
            dict(
                id=1,
                jsonrpc="2.0",
                method="tools/call",
                params=dict(
                    name="discover",
                    arguments=dict(repo="example", sha=second, question="other"),
                ),
            )
        )
        self.assertTrue(r["result"]["isError"])
        self.assertIn("Index unavailable", r["result"]["content"][0]["text"])
        self.assertFalse(server.sessions)

    def test_reject_stale_catalog_after_inventory_changed(self):
        server = Navigator(self.config)
        args = dict(
            repo="example",
            sha=self.first,
            question="supply",
            symbols=["supply"],
            limit=1,
        )
        first = server.call("discover", args)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(f"DELETE FROM {CALL_INVENTORY_TABLE}")
        with self.assertRaisesRegex(ValueError, "index changed"):
            server.call(
                "inspect",
                dict(session=first["session"], refs=[first["items"][0]["ref"]]),
            )
        fresh = server.call("discover", args)
        result = server.call(
            "follow",
            dict(
                session=fresh["session"],
                refs=[fresh["items"][0]["ref"]],
                direction="callers",
            ),
        )
        self.assertEqual(result["coverage"], "partial_index")

    def test_context_boundaries_do_not_replace_the_callee_identity(self):
        (self.repo / "a/provider.py").write_text(
            '"""Supply module."""\nfrom functools import lru_cache\nLIMIT = 4\n\n'
            "# Avoid recomputing the default.\n@lru_cache(\n    maxsize=LIMIT\n)\n"
            "def supply():\n    return 1\n\n\ndef another():\n    return 2\n"
        )
        sha = self.commit("decorate provider")
        build_index(self.config, "example", sha)
        n = Navigator(self.config)
        first = n.call(
            "discover",
            dict(
                question="supply",
                repo="example",
                scope="a",
                sha=sha,
                symbols=["supply"],
                limit=1,
                max_calls=6,
            ),
        )
        sid = first["session"]
        original = first["items"][0]
        self.assertEqual(original["span"], [9, 10])
        args = dict(session=sid, direction="outline", refs=[original["ref"]])
        page = n.call("follow", dict(**args, limit=1))
        other = n.call("follow", dict(**args, offset=page["next_offset"]))
        items = page["items"] + other["items"]
        self.assertEqual(
            [x["name"] for x in items], ["supply", "<module setup>", "another"]
        )
        self.assertEqual(items[0]["span"], [4, 12])
        read = n.call("inspect", dict(session=sid, refs=[x["ref"] for x in items]))
        self.assertIn("@lru_cache(\n    maxsize=LIMIT\n)", read["items"][0]["text"])
        self.assertNotIn("another", read["items"][0]["text"])
        self.assertIn(
            "from functools import lru_cache\nLIMIT = 4", read["items"][1]["text"]
        )
        callers = n.call(
            "follow", dict(session=sid, direction="callers", refs=[items[0]["ref"]])
        )
        # A decorator may replace the function. Keep the static resolver conservative.
        self.assertEqual(callers["items"], [])
        with self.assertRaises(ValueError):
            n.call(
                "inspect",
                dict(session=sid, refs=[dict(ref=original["ref"], start=6, end=9)]),
            )
