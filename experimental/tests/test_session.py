import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.evidence import result_size
from nexa_code.index import build_index
from nexa_code.repository import Revision
from experimental.navigator import Session
from experimental.navigator.search import Catalog


class Pilot(unittest.TestCase):
    @classmethod
    def git(cls, *args):
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=/dev/null", *args],
            cwd=cls.root,
            stderr=subprocess.PIPE,
            text=True,
        ).strip()

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        cls.root = root / "main"
        cls.root.mkdir()
        env = patch.dict(os.environ, NEXA_CODE_INDEX_PATH=str(root / "private.sqlite"))
        env.start()
        cls.addClassCleanup(env.stop)
        cls.git("init", "-b", "main")
        cls.git("config", "user.email", "fixture@example.invalid")
        cls.git("config", "user.name", "Fixture")
        cls.git("config", "commit.gpgsign", "false")
        for pkg in ("east", "west"):
            folder = cls.root / pkg
            folder.mkdir()
            (folder / "__init__.py").touch()
            (folder / "run.py").write_text(
                "from .provider import choose\n\ndef restore():\n    return choose()\n\ndef unknown(policy):\n    return policy.pick()\n"
            )
            (folder / "provider.py").write_text(f'def choose():\n    return "{pkg}"\n')
        (cls.root / "kernel.cu").write_text("void dispatch_gpu() {}\n")
        (cls.root / ".env").write_text("dispatch_gpu = never\n")
        (cls.root / "broken.py").write_text("def badSyntax(:\n")
        cls.git("add", ".")
        cls.git("commit", "-m", "one")
        cls.a = cls.git("rev-parse", "HEAD")
        cls.other = root / "linked"
        cls.git("worktree", "add", "--detach", str(cls.other), cls.a)
        (cls.root / "east/provider.py").write_text('def choose():\n    return "next"\n')
        cls.git("commit", "-am", "two")
        cls.b = cls.git("rev-parse", "HEAD")
        (cls.root / "east/provider.py").write_text(
            'def choose():\n    return "dirty"\n'
        )
        cls.cfg = CodeConfig(
            sources=[RegistrySource("fixture", cls.root)], default_repo="fixture"
        )
        for sha in [cls.a, cls.b]:
            build_index(cls.cfg, "fixture", sha)
        cls.catalog = Catalog(Revision(cls.cfg, "fixture", cls.a))

    def pinned(self, **kw):
        return Session(self.cfg, repo="fixture", sha=self.a, catalog=self.catalog, **kw)

    def discover(self, s, symbol, **kw):
        return s.run("discover", question=symbol, symbols=[symbol], **kw)

    def test_identical_blobs_distinct_relative_imports(self):
        s = self.pinned()
        defs = self.discover(s, "restore", limit=2)["items"]
        self.assertEqual([d["path"] for d in defs], ["east/run.py", "west/run.py"])
        edges = s.run("follow", refs=[d["ref"] for d in defs])["items"]
        self.assertEqual([e["status"] for e in edges], ["static", "static"])
        text = s.run("inspect", refs=[e["ref"] for e in edges])["items"]
        self.assertEqual(
            [x["text"].strip().splitlines()[-1].strip() for x in text],
            ['return "east"', 'return "west"'],
        )

    def test_switched_detached_dirty_and_explicit_pin(self):
        s = Session(self.cfg, workspace=str(self.other), repo="fixture", scope="east")
        ref = self.discover(s, "choose", limit=1)["items"][0]["ref"]
        self.git("-C", str(self.other), "switch", "--detach", self.b)
        self.addCleanup(self.git, "-C", str(self.other), "switch", "--detach", self.a)
        old = s.run("inspect", refs=[ref])
        self.assertEqual(old["sha"], self.a)
        self.assertIn('"east"', old["items"][0]["text"])
        for path in (self.root, self.other):
            with self.subTest(path=path):
                new = Session(self.cfg, workspace=str(path), scope="east")
                self.assertEqual(new.rev.sha, self.b)
                self.assertEqual(
                    Session(self.cfg, workspace=str(path), sha=self.a).rev.sha, self.a
                )
                hit = self.discover(new, "choose", limit=1)["items"][0]
                self.assertIn(
                    '"next"', new.run("inspect", refs=[hit["ref"]])["items"][0]["text"]
                )
                with self.assertRaises(ValueError):
                    new.run("inspect", refs=[ref])

    def test_scoped_dynamic_and_out_of_bounds(self):
        s = self.pinned(scope="west")
        rows = self.discover(s, "unknown")["items"]
        self.assertTrue(all(x["path"].startswith("west/") for x in rows))
        ref = rows[0]["ref"]
        self.assertEqual(
            s.run("follow", refs=[ref])["items"][0]["status"], "unresolved"
        )
        with self.assertRaises(ValueError):
            s.run("inspect", refs=[dict(ref=ref, start=1, end=3)])
        with self.assertRaises(ValueError):
            self.pinned(scope="../east")

    def test_pagination_and_budget(self):
        s = self.pinned(max_bytes=1500, max_calls=3)
        a = self.discover(s, "restore", limit=1)
        b = self.discover(s, "restore", limit=1, offset=a["next_offset"])
        self.assertNotEqual(a["items"][0]["ref"], b["items"][0]["ref"])
        c = s.run("inspect", refs=[a["items"][0]["ref"]])
        self.assertEqual(sum(map(result_size, (a, b, c))) + s.remaining, 1500)
        with self.assertRaises(ValueError):
            self.discover(s, "restore")
        self.assertEqual(a, self.discover(self.pinned(), "restore", limit=1))

    def test_no_stale_catalog_or_null_pin(self):
        with self.assertRaises(ValueError):
            Session(self.cfg, repo="fixture", sha="", workspace=str(self.root))
        with self.assertRaises(ValueError):
            self.discover(
                Session(self.cfg, repo="fixture", sha=self.b, catalog=self.catalog),
                "choose",
            )

    def test_language_and_failure_boundaries(self):
        for question, coverage in (("dispatch_gpu", "text"), ("badSyntax", "unparsed")):
            result = self.pinned().run("discover", question=question)
            self.assertTrue(result["items"], question)
            self.assertEqual(result["items"][0]["coverage"], coverage)
            self.assertNotIn(".env", [d["path"] for d in result["items"]])

    def test_reverse_resolves_against_package(self):
        s = self.pinned(scope="east")
        target = self.discover(s, "choose", limit=1)["items"][0]
        result = s.run("follow", refs=[target["ref"]], direction="callers")
        self.assertEqual(
            [(x["path"], x["line"]) for x in result["items"]], [("east/run.py", 4)]
        )
        self.assertEqual(result["coverage"], "static_calls_only")
        s = self.pinned()
        target = self.discover(s, "choose", limit=1)["items"][0]
        result = s.run("follow", refs=[target["ref"]], direction="callers")
        self.assertEqual(result["coverage"], "partial_index")
        self.assertEqual(len(result["items"]), 1)

    def test_protocol_is_separate_and_pins_sessions(self):
        from experimental.navigator.server import Navigator

        server = Navigator(self.cfg)

        def rpc(method, **params):
            return server.handle(
                dict(jsonrpc="2.0", id=1, method=method, params=params)
            )["result"]

        self.assertEqual(
            [x["name"] for x in rpc("tools/list")["tools"]],
            ["discover", "inspect", "follow"],
        )
        for case in (
            dict(question="restore", scope="../east"),
            dict(question="restore", symbols=None),
        ):
            self.assertTrue(
                rpc("tools/call", name="discover", arguments=case)["isError"]
            )
        args = dict(
            question="restore",
            repo="fixture",
            sha=self.a,
            scope="east",
            limit=1,
            max_calls=2,
        )
        data = rpc("tools/call", name="discover", arguments=args)["structuredContent"]
        follow = dict(session=data["session"], refs=[data["items"][0]["ref"]])
        for altered in (
            dict(sha=self.b),
            dict(scope=""),
            dict(repo="other"),
            dict(session="missing"),
        ):
            self.assertTrue(
                rpc("tools/call", name="inspect", arguments={**follow, **altered})[
                    "isError"
                ]
            )
        out = rpc("tools/call", name="follow", arguments=follow)["structuredContent"]
        self.assertEqual(out["items"][0]["path"], "east/provider.py")
        self.assertTrue(rpc("tools/call", name="inspect", arguments=follow)["isError"])

    def test_cumulative_budget_partial_and_exact_source(self):
        session = self.pinned(max_bytes=3000)
        d = self.discover(session, "restore", limit=1)
        ref = d["items"][0]["ref"]
        missing = session.run("inspect", refs=[ref], budget=310)
        self.assertEqual(missing["omitted"], [ref])
        bounds = dict(ref=ref, start=4, end=4)
        one = session.run("inspect", refs=[bounds])
        self.assertEqual(one["items"][0]["text"], "    return choose()")
        self.assertEqual(
            session.remaining, 3000 - sum(result_size(r) for r in [d, missing, one])
        )
        with self.assertRaises(ValueError):
            session.run("inspect", refs=[ref], budget=session.remaining + 1)

    def test_mcp_detached_checkout_switch_during_investigation(self):
        from experimental.navigator.server import Navigator

        server = Navigator(self.cfg)
        args = dict(
            question="choose",
            workspace=str(self.other),
            scope="east",
            symbols=["choose"],
            limit=1,
        )
        d = server.call("discover", args)
        self.git("-C", str(self.other), "switch", "--detach", self.b)
        self.addCleanup(self.git, "-C", str(self.other), "switch", "--detach", self.a)
        new = server.call("discover", args)
        self.assertEqual((d["sha"], new["sha"]), (self.a, self.b))
        for data, expected in ((d, "east"), (new, "next")):
            item = server.call(
                "inspect", dict(session=data["session"], refs=[data["items"][0]["ref"]])
            )
            self.assertEqual(item["sha"], data["sha"])
            self.assertIn('return "' + expected + '"', item["items"][0]["text"])

    def test_expired_and_evicted_sessions(self):
        from experimental.navigator.server import Navigator

        server = Navigator(self.cfg)
        with patch("experimental.navigator.session.time.monotonic", return_value=100):
            first = server.call(
                "discover",
                dict(repo="fixture", sha=self.a, question="choose", seconds=1),
            )
        with patch("experimental.navigator.session.time.monotonic", return_value=102):
            with self.assertRaisesRegex(ValueError, "expired"):
                server.call(
                    "inspect",
                    dict(session=first["session"], refs=[first["items"][0]["ref"]]),
                )
        pages = [
            server.call(
                "discover", dict(question="restore", repo="fixture", sha=self.a)
            )
            for _ in range(5)
        ]
        self.assertEqual(len(server.sessions), 4)
        self.assertNotIn(pages[0]["session"], server.sessions)

    def test_identifier_uses_and_scope(self):
        s = self.pinned(scope="east")
        item = self.discover(s, "choose", limit=1)["items"][0]
        result = s.run(
            "follow", direction="mentions", refs=[item["ref"]], identifier="choose"
        )
        self.assertEqual(
            [(i["path"], i["line"], i["status"]) for i in result["items"]],
            [("east/run.py", 1, "lexical"), ("east/run.py", 4, "lexical")],
        )
        with self.assertRaises(ValueError):
            s.run(
                "follow", direction="mentions", refs=[item["ref"]], identifier="unknown"
            )
        with self.assertRaises(ValueError):
            s.run(
                "follow",
                direction="mentions",
                refs=[item["ref"]],
                identifier="choose OR x",
            )

    def test_malformed_symbols(self):
        from experimental.navigator.server import Navigator

        server = Navigator(self.cfg)
        for symbols in ([], ["x", "x"], ["a..b"], ["."], ["0wrong"], [{}], "bad"):
            with self.assertRaises(ValueError):
                server.call("discover", dict(question="choose", symbols=symbols))
        self.assertIsNone(server.catalog)

    def test_page_must_match_query(self):
        s = self.pinned()
        result = self.discover(s, "choose", limit=1)
        offset = result["next_offset"]
        with self.assertRaisesRegex(ValueError, "same query"):
            self.discover(s, "restore", offset=offset)
        with self.assertRaisesRegex(ValueError, "same query"):
            self.discover(self.pinned(), "choose", offset=offset)
        self.assertNotEqual(
            result["items"][0]["path"],
            self.discover(s, "choose", offset=offset)["items"][0]["path"],
        )

    def test_stdio_worktree_switch(self):
        import sys
        from experimental.replay import rpc

        # Inject a private fixture registry in the child without touching the user's config.
        code = """import sys
from pathlib import Path
from nexa_code.config import CodeConfig, RegistrySource
from experimental.navigator.server import Navigator
Navigator(CodeConfig(sources=[RegistrySource("fixture",Path(sys.argv[1]))], default_repo="fixture")).serve_stdio()
"""
        with subprocess.Popen(
            [sys.executable, "-P", "-B", "-c", code, str(self.root)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as child:

            def call(name, **args):
                return rpc(child, "tools/call", name=name, arguments=args)[
                    "structuredContent"
                ]

            try:
                rpc(child, "initialize")
                args = dict(
                    question="choose", symbols=["choose"], limit=1, scope="east"
                )
                main = call("discover", workspace=str(self.root), **args)
                self.assertEqual(main["sha"], self.b)
                source = call(
                    "inspect", session=main["session"], refs=[main["items"][0]["ref"]]
                )
                self.assertIn('return "next"', source["items"][0]["text"])
                self.git(
                    "-C", str(self.other), "switch", "-c", "fixture-linked", self.a
                )
                self.addCleanup(
                    self.git, "-C", str(self.other), "switch", "--detach", self.a
                )
                old = call("discover", workspace=str(self.other), **args)
                self.git("-C", str(self.other), "switch", "--detach", self.b)
                new = call("discover", workspace=str(self.other), **args)
                pinned = call("discover", workspace=str(self.other), sha=self.a, **args)
                self.assertEqual(
                    [old["sha"], new["sha"], pinned["sha"]], [self.a, self.b, self.a]
                )
                source = call(
                    "inspect", session=old["session"], refs=[old["items"][0]["ref"]]
                )
                self.assertIn('return "east"', source["items"][0]["text"])
                self.assertNotIn("dirty", str(source))
                evidence = call(
                    "discover",
                    workspace=str(self.other),
                    question="Prove choose passed its test",
                )
                self.assertFalse(
                    set(evidence).intersection(
                        {
                            "test_relationship_verified",
                            "runtime_verified",
                            "behavior_proof",
                        }
                    )
                )
            finally:
                child.stdin.close()
        self.assertEqual(child.returncode, 0)

    def test_outline_alternatives_are_inspectable(self):
        s = self.pinned()
        defs = self.discover(s, "restore", limit=2)["items"]
        result = s.run("follow", refs=[x["ref"] for x in defs], direction="outline")
        self.assertEqual(
            [(x["path"], x["name"]) for x in result["items"]],
            [
                ("east/run.py", "<imports>"),
                ("west/run.py", "<imports>"),
                ("east/run.py", "unknown"),
                ("west/run.py", "unknown"),
            ],
        )
        src = s.run("inspect", refs=[result["items"][3]["ref"]])
        self.assertIn("policy.pick()", src["items"][0]["text"])

    def test_compact_outline_roundtrip(self):
        from experimental.navigator.server import Navigator

        server = Navigator(self.cfg)
        result = server.call(
            "discover",
            dict(
                repo="fixture",
                sha=self.a,
                question="restore",
                symbols=["restore"],
                limit=2,
                max_calls=6,
            ),
        )
        refs = [item["ref"] for item in result["items"]]
        args = dict(session=result["session"], refs=refs, direction="outline")
        full = server.call("follow", args)
        brief = server.call("follow", dict(**args, compact=True))
        self.assertEqual(
            brief["columns"], ["input_ref_index", "ref", "start", "end", "name"]
        )
        self.assertEqual(
            brief["items"],
            [
                [refs.index(item["origin"]), item["ref"], *item["span"], item["name"]]
                for item in full["items"]
            ],
        )
        self.assertLess(result_size(brief), result_size(full))
        items = server.call(
            "inspect",
            dict(session=result["session"], refs=[row[1] for row in brief["items"]]),
        )
        for row, item in zip(brief["items"], items["items"], strict=True):
            self.assertEqual(item["path"], result["items"][row[0]]["path"])
            self.assertEqual(row[2:4], [item["start_line"], item["end_line"]])
        with self.assertRaises(ValueError):
            server.call("follow", {**args, "direction": "callees", "compact": True})

    def test_omitted_range_position_with_repeated_handle(self):
        s = self.pinned()
        ref = self.discover(s, "restore", limit=1)["items"][0]["ref"]
        requests = [dict(ref=ref, start=i, end=i) for i in (3, 4)]
        result = s.run("inspect", refs=requests, budget=470)
        self.assertEqual([x["start_line"] for x in result["items"]], [3])
        self.assertEqual(result["omitted"], [ref])
        self.assertEqual(result["omitted_indices"], [1])
        self.assertLessEqual(result_size(result), 470)

    def test_related_is_scoped_and_inspectable(self):
        s = self.pinned(scope="east")
        first = self.discover(s, "restore", limit=1)
        args = dict(direction="related", refs=[first["items"][0]["ref"]])
        related = s.run("follow", **args)
        self.assertEqual(related["coverage"], "candidate_files_only")
        self.assertEqual(
            [(r["path"], r["name"], r["match"]) for r in related["items"]],
            [("east/provider.py", "choose", "import")],
        )
        brief = s.run("follow", compact=True, **args)
        row = brief["items"][0]
        self.assertEqual(
            row,
            ["east/provider.py", related["items"][0]["ref"], 1, 2, "choose", "import"],
        )
        source = s.run("inspect", refs=[row[1]])
        self.assertIn('return "east"', source["items"][0]["text"])
        self.assertEqual(
            sum(map(result_size, (first, related, brief, source))) + s.remaining, 8192
        )

    def test_related_pages_and_unknown_handles(self):
        s = self.pinned(max_calls=6)
        first = self.discover(s, "restore", limit=2)
        args = dict(direction="related", refs=[item["ref"] for item in first["items"]])
        page = s.run("follow", limit=1, **args)
        next_page = s.run("follow", offset=page["next_offset"], **args)
        self.assertEqual(
            [i["path"] for i in page["items"] + next_page["items"]],
            ["east/provider.py", "west/provider.py"],
        )
        with self.assertRaisesRegex(ValueError, "Unknown reference"):
            s.run("follow", refs=["unissued"], direction="related")

    def test_prepared_parity_and_generation_fence(self):
        import sqlite3
        from contextlib import closing
        from experimental.navigator.projection import publish
        from experimental.navigator.search import search

        rev = self.catalog._rev
        path = publish(self.catalog)
        self.addCleanup(path.unlink, missing_ok=True)
        prepared = Catalog(rev)
        self.assertIsNotNone(prepared.prepared)
        self.assertFalse(prepared.postings)
        self.assertIsNone(Catalog(Revision(self.cfg, "fixture", self.b)).prepared)
        for scope in ("", "east"):
            for query in ("restore choose", "provider", "dispatch_gpu"):
                args = (rev, scope, query, (), 8)
                self.assertEqual(search(*args, prepared), search(*args, self.catalog))
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE meta SET stamp='old'")
        with self.assertRaisesRegex(ValueError, "Projection changed"):
            prepared.match(rev, "", {"restore"}, 8)
        fallback = Catalog(rev)
        self.assertIsNone(fallback.prepared)
        self.assertEqual(fallback.nodes, self.catalog.nodes)

    def test_discovery_only_previews_visible_page(self):
        s = self.pinned()
        with patch.object(s, "_preview", wraps=s._preview) as preview:
            page = self.discover(s, "choose", limit=1)
            self.assertEqual(preview.call_count, 1)
            second = self.discover(s, "choose", limit=1, offset=page["next_offset"])
            self.assertEqual(preview.call_count, 2)
            self.assertNotEqual(page["items"], second["items"])

    def test_reserve_releases_only_for_reads(self):
        s = self.pinned(max_calls=6, max_bytes=2000, reserve_bytes=900)
        first = self.discover(s, "restore", limit=1, compact=True)
        ref = first["items"][0][1]
        self.assertEqual(first["items"][0][0], "east/run.py")
        self.assertEqual(first["items"][0][-2], "def restore():")
        with self.assertRaisesRegex(ValueError, "budget"):
            self.discover(s, "choose", budget=s.remaining - 899)
        before = s.remaining
        guide = s.run("follow", direction="guide", refs=[ref])
        self.assertLessEqual(result_size(guide), before - 900)
        self.assertGreaterEqual(s.remaining, 900)
        self.assertEqual(s.reserve_bytes, 900)
        read = s.run("inspect", refs=[ref], compact=True)
        self.assertEqual(
            read["items"], [[0, 3, 4, "def restore():\n    return choose()", "utf-8"]]
        )
        self.assertEqual(s.reserve_bytes, 900 - result_size(read))
        self.assertEqual(
            s.remaining + sum(map(result_size, [first, guide, read])), 2000
        )
        for bad in (-1, True, 1750):
            with self.assertRaisesRegex(ValueError, "reserve"):
                self.pinned(max_bytes=2000, reserve_bytes=bad)

    def test_guide_compact_read_stays_in_pinned_scope(self):
        from experimental.navigator.server import Navigator

        server = Navigator(self.cfg)
        page = server.call(
            "discover",
            dict(
                repo="fixture",
                sha=self.a,
                scope="east",
                question="restore",
                limit=1,
                compact=True,
                reserve_bytes=3072,
            ),
        )
        sid = page["session"]
        guide = server.call(
            "follow", dict(session=sid, refs=[page["items"][0][1]], direction="guide")
        )
        self.assertNotIn("west", str(guide))
        self.assertEqual(guide["files"], ["east/provider.py"])
        row = next(x for x in guide["items"] if x[0] == -1 and x[4] == "choose")
        read = server.call("inspect", dict(session=sid, refs=[row[1]], compact=True))
        self.assertIn('return "east"', read["items"][0][3])
        self.assertEqual(read["sha"], self.a)
        with self.assertRaisesRegex(ValueError, "Cannot change"):
            server.call(
                "discover", dict(session=sid, question="restore", reserve_bytes=0)
            )

    def test_passage_bodies_come_from_git_and_admit_no_proof_claim(self):
        fake = dict(
            repo="fixture",
            sha=self.a,
            excerpts=[
                dict(
                    path="east/provider.py",
                    blob=self.catalog.by_path["east/provider.py"][0].blob,
                    start_line=1,
                    end_line=2,
                    symbol="choose",
                    text="wrong",
                )
            ],
            status="supported_relationship",
            runtime_verified=True,
        )
        s = self.pinned(scope="east", max_calls=6)
        with patch(
            "experimental.navigator.budget.retrieve_from_index", return_value=fake
        ):
            args = dict(question="show choose", passages=True)
            brief = s.run("discover", **args, compact=True)
            full = s.run("discover", **args)
            self.assertIsNone(brief["items"][0][-1])
            self.assertEqual(brief["items"][0][:-1], full["items"][0][:-1])
            self.assertEqual(full["coverage"], "source_only")
            self.assertNotIn("runtime_verified", full)
            self.assertIn('return "east"', full["items"][0][-1])
            fake["excerpts"][0]["path"] = "west/provider.py"
            with self.assertRaisesRegex(ValueError, "scope"):
                s.run("discover", **args)
            fake["sha"] = self.b
            with self.assertRaisesRegex(ValueError, "changed"):
                s.run("discover", **args)

    def test_read_compact_omissions_keep_original_indices(self):
        s = self.pinned()
        ref = self.discover(s, "restore", limit=1)["items"][0]["ref"]
        requests = [dict(ref=ref, start=i, end=i) for i in (3, 4)]
        out = s.run("inspect", refs=requests, compact=True)
        self.assertEqual([r[:3] for r in out["items"]], [[0, 3, 3], [1, 4, 4]])
        with self.assertRaisesRegex(ValueError, "outside"):
            s.run("inspect", refs=[dict(ref=ref, start=1, end=4)], compact=True)

    def test_guide_invalid_and_truncated_handles(self):
        s = self.pinned(max_calls=6)
        ref = self.discover(s, "restore", limit=1)["items"][0]["ref"]
        guide = s.run("follow", direction="guide", refs=[ref], limit=1)
        self.assertTrue(guide["truncated"])
        self.assertEqual(set(s.locations), {ref, guide["items"][0][1]})
        with self.assertRaisesRegex(ValueError, "reference"):
            s.run("follow", direction="guide", refs=["bad"])
        with self.assertRaisesRegex(ValueError, "unhinted"):
            self.discover(s, "restore", passages=True)

    def test_lookup_bundles_reads_without_changing_scope(self):
        from experimental.lookup import lookup
        from experimental.navigator.server import Navigator

        server = Navigator(self.cfg)
        for mode in (True, False):
            out = lookup(
                server,
                "choose",
                sha=self.a,
                repo="fixture",
                scope="east",
                definitions=mode,
            )
            self.assertEqual(
                (out["sha"], out["scope"], out["calls"]),
                (self.a, "east", 2 if mode else 3),
            )
            self.assertIn('return "east"', str(out["items"]))
            self.assertNotIn("west", str(out["items"]))
            self.assertNotIn("dirty", str(out["items"]))
            self.assertLessEqual(out["bytes"], 8192)
        result = lookup(server, "missingQXJTZ123", repo="fixture", sha=self.b)
        self.assertFalse(result["items"])
        self.assertEqual(result["calls"], 1)
