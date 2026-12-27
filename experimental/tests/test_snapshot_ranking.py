"""Compare a real single-snapshot FTS index with the same pin in a shared store."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from nexa_code.config import load_config
from nexa_code.index import CALL_INVENTORY_TABLE, build_index
from nexa_code.repository import Revision
from nexa_code.retrieval import (
    index_reader_session,
    lexical_plan,
    ranked_candidates,
    revision_snapshot,
)

from experimental.navigator.projection import path_for
from experimental.navigator.search import Catalog
from experimental.prepare import prepare

RUN = Path(__file__).resolve().parents[1] / "run"


class SnapshotRanking(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name).resolve()
        self.root = folder / "working tree"
        self.root.mkdir()
        self.index = folder / "shared.sqlite"
        self.config = folder / "fixture.toml"
        self.config.write_text(f'[repositories.demo]\npath = "{self.root}"\n')
        self.cfg = load_config(self.config)
        env = patch.dict(os.environ, NEXA_CODE_INDEX_PATH=str(self.index))
        env.start()
        self.addCleanup(env.stop)
        self.git("init", "-b", "main")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Fixture")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", str(self.root / ".git/hooks"))
        (self.root / "handler.py").write_text(
            "def rollback():\n    return 'quartz'\n"
            + "".join(f"def routine_{i}():\n    return {i}\n" for i in range(60))
        )
        self.first = self.commit()

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.root, text=True, stderr=subprocess.PIPE
        ).strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-m", "fixture")
        return Revision(self.cfg, "demo", self.git("rev-parse", "HEAD"))

    @staticmethod
    def scores(rev):
        with revision_snapshot(rev, "", 10) as (db, params, _):
            plan = lexical_plan(db, ["quartz", "routine", "absent"], "original")
            hits = ranked_candidates(db, params, 'body : "quartz"', 10, with_rank=True)
            return plan, hits

    def add_noise(self):
        (self.root / "other.py").write_text(
            "".join(f"def noisy_{i}():\n    return 'quartz'\n" for i in range(100))
        )
        return self.commit()

    def test_definition_search_does_not_rebuild_unused_ranked_corpus(self):
        from experimental.navigator.server import Navigator
        from experimental.navigator.corpus import build

        build_index(self.cfg, "demo", self.first.sha)
        build_index(self.cfg, "demo", self.add_noise().sha)
        args = dict(repo="demo", sha=self.first.sha, question="routine", compact=True)
        server = Navigator(self.cfg)
        with patch("experimental.navigator.corpus.build", wraps=build) as rebuild:
            d = server.call("discover", args)
            self.assertTrue(d["items"])
            rebuild.assert_not_called()
            server.call("discover", args | {"text": True})
            rebuild.assert_called_once()

    def test_hot_postings_respect_limits_and_recheck_generation(self):
        a = self.first
        build_index(self.cfg, "demo", a.sha)
        prepare(self.cfg, repo="demo", sha=a.sha)
        prepared = Catalog(a).prepared
        prepared.MAX_TERMS = 1
        hits = prepared.terms(["routine"])["routine"]
        self.assertIs(hits, prepared.terms(["routine"])["routine"])
        self.assertTrue(prepared.terms(["rollback"]))
        self.assertIsNot(hits, prepared.terms(["routine"])["routine"])
        with closing(sqlite3.connect(path_for(a))) as db, db:
            db.execute("UPDATE meta SET stamp='invalid'")
        with self.assertRaisesRegex(ValueError, "Projection changed"):
            prepared.terms(["routine"])

    def test_scores_and_terms_are_stable_with_and_without_projection(self):
        a = self.first
        build_index(self.cfg, "demo", a.sha)
        with index_reader_session():
            original = self.scores(a)
            self.assertTrue(original[1])
            self.assertNotIn("quartz", original[0][2])
            b = self.add_noise()
            build_index(self.cfg, "demo", b.sha)
            self.assertEqual(self.scores(a), original)
            self.assertFalse(path_for(a).exists())
            other = self.scores(b)
            self.assertIn("quartz", other[0][2])
            self.assertGreater(other[0][1], original[0][1])
            for rev in (a, b):
                prepare(self.cfg, repo="demo", sha=rev.sha)
            for rev, expected in ((a, original), (b, other), (a, original)):
                self.assertIsNotNone(Catalog(rev).prepared)
                self.assertEqual(self.scores(rev), expected)
                self.assertEqual(self.scores(rev), expected)

    def test_refresh_reuses_only_unchanged_inputs_and_publishes_atomically(self):
        a = self.first
        build_index(self.cfg, "demo", a.sha)
        target = dict(repo="demo", sha=a.sha)
        self.assertFalse(prepare(self.cfg, **target)["reused"])
        original = path_for(a).read_bytes()
        b = self.add_noise()
        build_index(self.cfg, "demo", b.sha)
        self.assertTrue(prepare(self.cfg, **target)["reused"])
        with closing(sqlite3.connect(self.index)) as db, db:
            db.execute(f"DELETE FROM {CALL_INVENTORY_TABLE}")
        self.assertIsNone(Catalog(a).prepared)
        with patch(
            "experimental.navigator.projection.build", side_effect=OSError("full")
        ):
            with self.assertRaisesRegex(OSError, "full"):
                prepare(self.cfg, **target)
        self.assertEqual(path_for(a).read_bytes(), original)
        self.assertFalse(prepare(self.cfg, **target)["reused"])
        self.assertIsNotNone(Catalog(a).prepared)

    def test_worktrees_refresh_and_catalog_invalidation(self):
        from experimental.prepare import worktrees
        from experimental.navigator.server import Navigator

        a = self.first
        self.git("worktree", "add", "--detach", str(self.root.parent / "linked"), a.sha)
        self.assertEqual([r["sha"] for r in worktrees(self.cfg, "demo")], [a.sha])
        server = Navigator(self.cfg)
        original = server.catalog_for(a)
        b = self.add_noise()
        rows = list(worktrees(self.cfg, "demo"))
        self.assertEqual(
            {r["sha"]: r["reused"] for r in rows}, {a.sha: True, b.sha: False}
        )
        server.catalog_for(b)
        self.assertIs(server.catalog_for(a), original)
        self.assertTrue(all(r["reused"] for r in worktrees(self.cfg, "demo")))
        path_for(b).unlink()
        self.assertEqual(
            [r["sha"] for r in worktrees(self.cfg, "demo") if not r["reused"]], [b.sha]
        )
        with closing(sqlite3.connect(self.index)) as db, db:
            db.execute(f"DELETE FROM {CALL_INVENTORY_TABLE}")
        self.assertFalse(original.current(a))

    def test_isolated_registry(self):
        from experimental.evaluation_policy import policy, preflight

        for name in (
            "results/scores.py",
            "archive/trials.py",
            "cases.py",
            "docs/design.md",
            "tests/check.py",
        ):
            file = self.root / name
            file.parent.mkdir(exist_ok=True)
            file.write_text("fixture")
        rev = self.commit()
        with self.assertRaises(ValueError):
            preflight(rev)
        isolated = Revision(policy(self.root), "self", rev.sha)
        self.assertEqual(preflight(isolated), 3)
        self.assertEqual(
            {e.path for e in isolated.entries()},
            {"docs/design.md", "tests/check.py", "handler.py"},
        )

    def test_reclaim_and_continue(self):
        from experimental.navigator.context import ContextNavigator
        from nexa_code.evidence import result_size

        build_index(self.cfg, "demo", self.first.sha)
        server = ContextNavigator(self.root.parent, self.cfg, route=True)
        args = dict(
            repo="demo",
            sha=self.first.sha,
            question="routine",
            limit=32,
            compact=True,
            budget=2048,
            reserve_bytes=2560,
            context=["recall"],
        )
        legacy = server.call(
            "discover", dict(args, context=[], budget=2048 - 2048 * 45 // 100)
        )
        with patch.object(
            server, "_context_page", wraps=server._context_page
        ) as lookup:
            data = server.call("discover", args)
        self.assertEqual(lookup.call_args.args[3], 2048 - result_size(legacy) - 24)
        self.assertGreater(len(data["items"]), len(legacy["items"]))
        self.assertEqual(data["context"]["gaps"], ["context:unavailable"])
        self.assertGreater(result_size(data), 1350)
        self.assertLessEqual(result_size(data), 2048)
        session = server.sessions[data["session"]]
        self.assertEqual(session.remaining, 8192 - result_size(data))
        refs = {r[1] for r in data["items"]}
        self.assertEqual(set(session.locations), refs)
        self.assertEqual(data["next_offset"], len(refs))
        page = server.call(
            "discover",
            dict(
                session=data["session"],
                question="routine",
                limit=32,
                compact=True,
                offset=data["next_offset"],
            ),
        )
        self.assertTrue(page["items"])
        self.assertFalse(refs.intersection(r[1] for r in page["items"]))

    def test_cli_and_real_post_commit_refresh(self):
        def cli(*args):
            return subprocess.run(
                [RUN, "-m", "nexa_code.cli", "--config", self.config, *args],
                text=True,
                capture_output=True,
                cwd=self.root,
            )

        a = self.first
        first = cli("index", "demo", a.sha)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertFalse(json.loads(first.stdout)["navigation"]["reused"])
        self.assertTrue(
            json.loads(cli("index", "demo", a.sha).stdout)["navigation"]["reused"]
        )
        installed = cli("install-hooks", "demo")
        self.assertEqual(installed.returncode, 0, installed.stderr)
        self.assertNotEqual(cli("install-hooks", "demo").returncode, 0)
        b = self.add_noise()
        deadline = time.monotonic() + 8
        while not path_for(b).is_file() and time.monotonic() < deadline:
            time.sleep(0.05)
        log = self.root / ".git/nexa-code-refresh.log"
        self.assertTrue(
            path_for(b).is_file(), log.read_text() if log.exists() else "No worker log"
        )
        for rev in (a, b):
            self.assertIsNotNone(Catalog(rev).prepared)
            self.assertEqual(path_for(rev).stat().st_mode & 0o777, 0o600)
