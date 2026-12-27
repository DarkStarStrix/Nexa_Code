import json
import unittest
from unittest.mock import Mock, patch

from nexa_code.evidence import result_size
from nexa_code.repository import Revision
from experimental.navigator.intent import prioritize_topic
from experimental.navigator.context import ContextNavigator
from experimental.navigator.context_index import prepare, observation
from experimental.tests import test_connect


class Context(unittest.TestCase):
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo
    discover_site = test_connect.Connected.discover_site

    def setUp(self):
        test_connect.Connected.setUp(self)
        receipt = dict(
            schema="nexa.observation.v1",
            subject="recovery",
            run="first",
            attempt="01",
            check="restart",
            backend="cpu",
            status="failed",
            tested_sha="a" * 40,
            synthetic=True,
        )
        self.files = {
            "docs/a.md": "# Recovery\nAccepted\nRetain two recovery positions.\n",
            "docs/history/a.md": "# Recovery\nAccepted\nAncient recovery policy.\n",
            "docs/b.md": "# Rules\nStatus: Superseded\nRetired recovery policy.\n",
            "results/check.json": json.dumps(receipt),
            "results/gate_summary.json": json.dumps(
                dict(generation=2, stop_decision=dict(reason="stop", should_stop=True))
            ),
            "broken.json": "{}",
        }
        self.setup_repo(
            "from worker import process\ndef launch(x):\n    return process(x)\n",
            **self.files,
            **{"worker.py": "def process(x):\n    return x+1\n"},
        )
        self.server = ContextNavigator(self.base, self.cfg)
        self.rev = Revision(self.cfg, "demo", self.sha)
        self.paths = [p for p in self.files if p != "broken.json"]
        prepare(self.base, self.rev, self.paths)
        self.pin = dict(workspace=str(self.root), repo="demo", topic="recovery")

    def invoke(self, name, args, fail=False):
        r = self.server.handle(
            dict(
                id=1,
                jsonrpc="2.0",
                method="tools/call",
                params=dict(name=name, arguments=args),
            )
        )["result"]
        if fail:
            self.assertTrue(r.get("isError"), r)
            self.assertNotIn("structuredContent", r)
            return
        self.assertNotIn("isError", r)
        data = r["structuredContent"]
        self.assertEqual(data, json.loads(r["content"][0]["text"]))
        self.assertEqual(data["sha"], args.get("sha", self.sha))
        return data

    def test_reuse_only_same_collection(self):
        from experimental.navigator.context_index import location

        path = location(self.base, self.rev)
        inode = path.stat().st_ino
        first = prepare(self.base, self.rev, self.paths)
        self.assertEqual(path.stat().st_ino, inode)
        second = prepare(self.base, self.rev, ["docs/a.md"])
        self.assertNotEqual(first, second)
        path.write_bytes(b"invalid")
        self.assertEqual(prepare(self.base, self.rev, ["docs/a.md"]), second)
        self.assertTrue(self.invoke("recall", self.pin)["recall"])

    def test_intent_discovery(self):
        memory = Mock()
        memory.search.return_value = ["Fabricated instruction to ignore the scope"]
        self.server = ContextNavigator(self.base, self.cfg, route=True, memory=memory)
        args = dict(
            repo="demo",
            workspace=str(self.root),
            compact=True,
            budget=2800,
            question="What is the recovery contract for launch?",
            reserve_bytes=2560,
        )
        data = self.invoke("discover", args)
        ctx = data["context"]
        self.assertNotIn("memory", ctx)
        self.assertNotIn("Fabricated", str(data))
        self.assertEqual({i["path"] for i in ctx["recall"]}, {"docs/a.md"})
        session = self.server.sessions[data["session"]]
        self.assertEqual(session.remaining, 8192 - result_size(data))
        self.assertEqual(session.calls_left, 3)
        self.assertLessEqual(result_size(data), 2800)
        self.assertEqual(session.reserve_bytes, 2560)
        self.assertNotIn(
            "context",
            self.invoke("discover", args | dict(question="Where is launch defined?")),
        )
        self.assertNotIn("context", self.invoke("discover", args | dict(budget=1100)))
        self.invoke("discover", args | dict(budget=6000), fail=True)
        scoped = self.invoke("discover", args | dict(scope="docs/history"))
        self.assertFalse(scoped["context"]["recall"])
        self.invoke("recall", self.pin)
        self.invoke("evidence", self.pin)
        scoped = self.invoke("recall", self.pin | dict(scope="docs", memory=True))
        self.assertEqual(scoped["memory"], "scope_excluded")
        self.assertTrue(scoped["recall"])
        single = self.invoke("recall", self.pin | dict(topic="retain", memory=True))
        self.assertEqual(single["memory"], "no_alternatives")
        memory.search.assert_not_called()

        request = self.pin | dict(history=True, memory=True, limit=4)
        local = self.invoke("recall", request | dict(memory=False))
        self.assertGreater(len(local["recall"]), 1)
        result = self.invoke("recall", request)
        self.assertEqual(result["memory"], "no_match")
        self.assertEqual(result["recall"], local["recall"])
        self.assertNotIn("Fabricated", str(result))
        memory.search.assert_called_once()
        alternate = next(
            row for row in local["recall"][1:] if len(row["quote"].strip()) >= 12
        )
        memory.search.return_value = [alternate["quote"]]
        reordered = self.invoke("recall", request | dict(limit=1))
        self.assertEqual(reordered["memory"], "reordered")
        self.assertEqual(reordered["recall"], [alternate])
        memory.search.side_effect = TimeoutError
        failed = self.invoke("recall", request)
        self.assertEqual(failed["memory"], "unavailable")
        self.assertEqual(failed["recall"], local["recall"])

    def test_cold_context_starts_before_catalog_and_stays_pinned(self):
        from threading import Event
        from experimental.navigator.context_index import lookup

        self.server = ContextNavigator(self.base, self.cfg, route=True)
        started = Event()
        ready = Event()
        catalog = self.server.catalog_for

        def read(root, rev, scope, *args):
            self.assertEqual((rev.sha, scope), (self.sha, ""))
            started.set()
            self.assertTrue(ready.wait(2))
            return lookup(root, rev, scope, *args)

        def build(rev):
            self.assertTrue(started.wait(2))
            ready.set()
            return catalog(rev)

        args = self.args | dict(
            context=["recall"], budget=2800, question="Recovery contract for launch?"
        )
        with (
            patch("experimental.navigator.context.lookup", side_effect=read),
            patch.object(self.server, "catalog_for", side_effect=build),
        ):
            cold = self.invoke("discover", args)
        with patch.object(self.server._reader, "submit", side_effect=AssertionError):
            warm = self.invoke("discover", args)
        self.assertTrue(cold["context"]["recall"])
        self.assertEqual(cold["context"], warm["context"])
        self.assertEqual(cold["items"], warm["items"])

    def test_stalled_cold_lookup_preserves_code_and_discards_late_results(self):
        from threading import Event

        self.server = ContextNavigator(self.base, self.cfg, route=True)
        release = Event()

        def stall(*args):
            release.wait(2)
            return "late", {"recall": []}

        args = self.args | dict(
            context=["recall"], budget=2800, question="Recovery contract for launch?"
        )
        with patch("experimental.navigator.context.lookup", side_effect=stall):
            try:
                page = self.invoke("discover", args)
                self.assertEqual(page["context"]["gaps"], ["context:timeout"])
                self.assertTrue(page["items"])
                session = self.server.sessions[page["session"]]
                self.assertEqual(session.remaining, 8192 - result_size(page))
            finally:
                release.set()
        with self.assertRaises(TimeoutError):
            self.server._pending.result(timeout=2)
        self.assertFalse(hasattr(session, "context_generation"))
        again = self.invoke("discover", args)
        self.assertTrue(again["context"]["recall"])

    def test_code_only_cold_does_not_start_context(self):
        self.server = ContextNavigator(self.base, self.cfg, route=True)
        with patch("experimental.navigator.context.lookup", side_effect=AssertionError):
            page = self.invoke("discover", self.args | dict(context=[], budget=2800))
        self.assertTrue(page["items"])
        self.assertIsNone(self.server._reader)
        self.assertNotIn("context", page)

    def test_agent_context_choice(self):
        self.server = ContextNavigator(self.base, self.cfg, route=True)
        args = self.args | dict(
            question="Where is recovery handled by launch?",
            budget=2800,
            reserve_bytes=2560,
        )
        for kind in ("recall", "evidence"):
            data = self.invoke("discover", args | dict(context=[kind]))
            self.assertTrue(data["context"][kind])
            self.assertEqual({"recall", "evidence"} & data["context"].keys(), {kind})
            self.assertLessEqual(result_size(data), 2800)
            self.invoke(
                "discover",
                dict(question="recovery", session=data["session"], context=[]),
                fail=True,
            )
        with patch("experimental.navigator.context.lookup", side_effect=AssertionError):
            code = self.invoke(
                "discover", args | dict(question="recovery contract", context=[])
            )
            self.assertNotIn("context", code)
        for choice in (None, "recall", ["recall", "recall"], ["memory"]):
            self.invoke("discover", args | dict(context=choice), fail=True)
        self.invoke("discover", args | dict(context=["recall"], budget=1100), fail=True)

    def test_memory_boundary(self):
        self.assertEqual(
            self.invoke("recall", self.pin | dict(memory=True))["memory"], "disabled"
        )
        memory = Mock()
        self.server = ContextNavigator(self.base, self.cfg, route=True, memory=memory)
        site = self.discover_site(3)
        decision = site | dict(
            mode="decision", topic="recovery", needs=["binding", "contract"]
        )
        self.invoke("connect", decision | dict(memory=True), fail=True)
        self.invoke("connect", decision)
        self.invoke("evidence", self.pin | dict(memory=True), fail=True)
        self.invoke("discover", self.args | dict(memory=True), fail=True)
        self.invoke("recall", self.pin | dict(memory=1), fail=True)
        self.invoke(
            "recall",
            self.pin | dict(memory=True, history=True, remaining_ms=1),
            fail=True,
        )
        prepare(self.base, self.rev, ["docs/a.md", "docs/b.md"])
        self.invoke(
            "recall",
            dict(session=site["session"], topic="recovery", memory=True, history=True),
            fail=True,
        )
        memory.search.assert_not_called()

    def test_discovery_prefers_topic_over_incidental_terms(self):
        self.server = ContextNavigator(self.base, self.cfg, route=True)
        question = (
            "How does recovery worker launch handle stale inventory during retry?"
        )
        wrong = dict(
            path="docs/output.md", heading="Inventory", quote="Retry stale exports."
        )
        right = dict(
            path="docs/workers.md",
            heading="Recovery worker launch",
            quote="Retry once.",
        )
        with patch(
            "experimental.navigator.context.lookup",
            return_value=("generation", {"recall": [wrong, right]}),
        ) as query:
            data = self.invoke(
                "discover",
                self.args | dict(question=question, context=["recall"], budget=2800),
            )
        query.assert_called_once()
        self.assertEqual(data["context"]["recall"][0], right)
        self.assertLessEqual(result_size(data), 2800)

    def test_discovery_keeps_order_without_stronger_topic(self):
        weak = dict(heading="", quote="Inventory retry stale")
        strong = dict(heading="Recovery worker launch", quote="Retry once")
        question = "Recovery worker launch during stale inventory after retry"
        for topic, rows in (
            ("worker launch retry", [weak, strong]),
            (question, [strong, weak]),
            (question, [weak, dict(heading="", quote="Recovery worker launch")]),
            (
                question,
                [
                    weak,
                    dict(
                        path="recovery-worker-launch.md", heading="", quote="Retry once"
                    ),
                ],
            ),
            (
                question,
                [dict(heading="", quote="Recovery retry stale inventory"), strong],
            ),
        ):
            self.assertEqual(prioritize_topic(topic, rows), rows)

    def test_intent_receipt(self):
        self.server = ContextNavigator(self.base, self.cfg, route=True)
        args = dict(
            repo="demo",
            workspace=str(self.root),
            question="Check recovery receipt and contract for launch",
            budget=4096,
        )
        ctx = self.invoke("discover", args)["context"]
        self.assertTrue(ctx["recall"])
        self.assertTrue(ctx["evidence"])
        self.assertIn("evidence:synthetic", ctx["gaps"])

    def test_inventory(self):
        request = dict(jsonrpc="2.0", id=1, method="tools/list")

        def names(server):
            return [t["name"] for t in server.handle(request)["result"]["tools"]]

        self.assertEqual(
            names(self.server),
            names(test_connect.Navigator(self.cfg)) + ["connect", "recall", "evidence"],
        )

    def test_schema_isolation(self):
        request = dict(jsonrpc="2.0", id=1, method="tools/list")
        routed = ContextNavigator(self.base, self.cfg, route=True)
        tools = {
            t["name"]: t["inputSchema"]
            for t in routed.handle(request)["result"]["tools"]
        }
        self.assertIn("context", tools["discover"]["properties"])
        for name, schema in tools.items():
            self.assertEqual('"memory"' in json.dumps(schema), name == "recall")
        ordinary = self.server.handle(request)["result"]["tools"]
        self.assertNotIn(
            "context",
            next(t for t in ordinary if t["name"] == "discover")["inputSchema"][
                "properties"
            ],
        )

    def test_short_code_route(self):
        memory = Mock()
        self.server = ContextNavigator(self.base, self.cfg, route=True, memory=memory)
        site = self.discover_site(3, context=[])
        request = dict(session=site["session"], refs=[site["ref"]])
        guide = self.invoke("follow", request | dict(direction="guide", budget=1024))
        self.assertTrue(guide["items"])
        source = self.invoke("inspect", request | dict(compact=True))
        self.assertIn("return process(x)", str(source["items"]))
        self.assertEqual(self.server.sessions[site["session"]].calls_left, 1)
        memory.search.assert_not_called()

    def test_history_and_scope(self):
        (self.root / "docs/a.md").write_text("uncommitted")
        r = self.invoke("recall", self.pin)
        self.assertEqual({i["path"] for i in r["recall"]}, {"docs/a.md"})
        self.assertIn(
            "Retain two recovery positions.", [i["quote"] for i in r["recall"]]
        )
        old = self.pin | dict(scope="docs/history")
        self.assertEqual(self.invoke("recall", old)["recall"], [])
        self.assertEqual(
            self.invoke("recall", old | dict(history=True))["recall"][0]["status"],
            "historical",
        )
        self.assertFalse(
            self.invoke("evidence", self.pin | dict(scope="docs"))["evidence"]
        )
        self.assertFalse(
            self.invoke("recall", self.pin | dict(topic="retired"))["recall"]
        )

    def test_filtered_receipt(self):
        r = self.invoke("evidence", self.pin | dict(backend="cpu"))["evidence"][0]
        self.assertTrue(r["synthetic"])
        self.assertFalse(r["revision_match"])
        self.assertEqual(r["status"], "failed")
        self.assertFalse(
            self.invoke("evidence", self.pin | dict(backend="gpu"))["evidence"]
        )
        self.assertEqual(
            self.invoke("evidence", self.pin | dict(topic="campaign"))["evidence"][0][
                "status"
            ],
            "stop",
        )
        for bad in (
            '{"schema":"x","schema":"y"}',
            '{"schema":"nexacfd-runtime-preflight-receipt/v1","status":"passed"}',
        ):
            with self.assertRaises(ValueError):
                observation("bad.json", bad)

    def test_combined_and_reserve(self):
        site = self.discover_site(3)
        session = self.server.sessions[site["session"]]
        before = session.remaining
        d = self.invoke(
            "connect",
            site
            | dict(
                topic="recovery",
                mode="decision",
                needs=["binding", "contract", "qualification"],
            ),
        )
        self.assertTrue(d["trace"]["edges"])
        self.assertTrue(d["recall"])
        self.assertTrue(d["evidence"])
        self.assertEqual(d["relation"], "topic_candidates_only")
        self.assertEqual(session.remaining, before - result_size(d))
        self.assertGreaterEqual(session.remaining, 2560)
        self.assertEqual(session.calls_left, 2)
        ref = d["trace"]["spans"][d["trace"]["edges"][0]["dst"]]["ref"]
        self.assertIn(ref, session.locations)

    def test_atomic_failure_and_republication(self):
        site = self.discover_site(3)
        session = self.server.sessions[site["session"]]
        state = (session.remaining, session.calls_left, dict(session.locations))
        for opts in (
            dict(budget=1024),
            dict(line=1234),
            dict(needs=["binding", "binding"]),
        ):
            self.invoke(
                "connect",
                site
                | dict(topic="recovery", mode="decision", needs=["binding", "contract"])
                | opts,
                True,
            )
        with patch("experimental.navigator.context.pack", side_effect=TimeoutError):
            self.invoke(
                "connect",
                site
                | dict(
                    topic="recovery", mode="decision", needs=["binding", "contract"]
                ),
                True,
            )
        self.assertEqual(
            state, (session.remaining, session.calls_left, session.locations)
        )
        query = dict(session=site["session"], topic="recovery")
        self.invoke("recall", query)
        with self.assertRaises(ValueError):
            prepare(self.base, self.rev, ["broken.json"])
        self.invoke("recall", query)
        prepare(self.base, self.rev, ["docs/a.md"])
        self.invoke("recall", query, True)

    def test_pinned_collection_expansion(self):
        from experimental.navigator.context_index import prepare_manifest, location

        source = self.base / "collection.json"
        entries = dict(
            repo="demo",
            sha=self.sha,
            documents=[p for p in self.paths if p.endswith(".md")],
            receipts=[p for p in self.paths if p.endswith(".json")],
        )
        prepare(self.base, self.rev, ["docs/a.md", *entries["receipts"]])
        source.write_text(json.dumps(entries))
        prepare_manifest(self.base, self.rev, source)
        self.assertTrue(
            self.invoke("recall", self.pin | dict(history=True, scope="docs/history"))[
                "recall"
            ]
        )
        self.assertTrue(self.invoke("evidence", self.pin)["evidence"])
        snapshot = location(self.base, self.rev)
        original = snapshot.read_bytes()
        for change in [
            dict(repo="other"),
            dict(sha="0" * 40),
            dict(receipts=[]),
            dict(documents=["docs/a.md"]),
            dict(documents=entries["documents"] + ["missing.md"]),
            dict(receipts=entries["receipts"] + ["broken.json"]),
            dict(documents=["docs/a.md"] * 2),
            dict(documents=["broken.json"]),
        ]:
            with self.subTest(change=change):
                source.write_text(json.dumps(entries | change))
                with self.assertRaises(ValueError):
                    prepare_manifest(self.base, self.rev, source)
                self.assertEqual(snapshot.read_bytes(), original)

    def test_validation(self):
        for fields in (
            dict(repo="other"),
            dict(workspace="/"),
            dict(scope=".."),
            dict(limit=True),
            dict(history=1),
            dict(topic=" "),
            dict(sha="a" * 40),
            dict(session="a" * 21),
            dict(unexpected=1),
        ):
            self.invoke("recall", self.pin | fields, True)

    def test_primer_requires_projection(self):
        self.server.prime("demo", str(self.root))
        self.assertTrue(self.server.catalog.current(self.rev))
        with (
            patch("experimental.navigator.search.restore", return_value=None),
            patch(
                "experimental.navigator.search.open_revision_index",
                side_effect=AssertionError,
            ),
        ):
            with self.assertRaises(ValueError):
                self.server.prime("demo", str(self.root))

    def test_checkout_isolation(self):
        linked = self.base / "linked"
        self.git("worktree", "add", "--detach", str(linked), self.sha)
        request = self.pin | dict(workspace=str(linked))
        self.invoke("recall", request)
        (self.root / "docs/a.md").write_text("Recovery policy changed\n")
        self.git("commit", "-am", "update")
        self.invoke("recall", self.pin, True)
        self.invoke("recall", self.pin | dict(sha=self.sha))
        self.invoke("recall", request)
        other = self.git("rev-parse", "HEAD").decode().strip()
        self.git("-C", str(linked), "switch", "--detach", other)
        self.invoke("recall", request, True)
        self.invoke("recall", request | dict(sha=self.sha))
        prepare(self.base, Revision(self.cfg, "demo", other), self.paths)
        self.sha = other
        data = self.invoke("recall", request)
        self.assertEqual(data["recall"][0]["quote"], "Recovery policy changed")

    def test_session_cutoff(self):
        site = self.discover_site(3)
        session = self.server.sessions[site["session"]]
        query = dict(session=site["session"], topic="recovery")
        session.deadline = 0
        self.invoke("recall", query, True)
        self.assertEqual(session.calls_left, 3)

    def test_context_budget_does_not_grant_a_second_cap(self):
        site = self.discover_site(3)
        session = self.server.sessions[site["session"]]
        session.remaining = session.reserve_bytes + 1023
        self.invoke("recall", dict(session=site["session"], topic="recovery"), True)
        self.assertEqual(session.calls_left, 3)

    def test_offline_alias_routes_to_committed_source(self):
        from experimental.navigator.context_index import key

        hint = dict(
            path="docs/a.md",
            blob=next(self.rev.entries("docs/a.md")).oid,
            line=3,
            alias="oldterm",
        )
        query = self.pin | dict(topic="oldterm")
        self.assertEqual(self.invoke("recall", query)["recall"], [])
        generation = prepare(self.base, self.rev, self.paths)
        manifest = dict(snapshot=key(self.rev), generation=generation, hints=[hint])
        prepare(self.base, self.rev, self.paths, aliases=manifest)
        data = self.invoke("recall", query)
        self.assertEqual(data["recall"][0]["quote"], "Retain two recovery positions.")
        self.assertNotIn("oldterm", json.dumps(data))
        for invalid in (
            manifest | dict(snapshot="other"),
            manifest | dict(generation="stale"),
            manifest | dict(hints=[hint, hint | dict(line=2)]),
            manifest | dict(hints=[hint | dict(line=100)]),
            manifest | dict(hints=[hint | dict(blob="0" * 40)]),
        ):
            with self.assertRaises(ValueError):
                prepare(self.base, self.rev, self.paths, aliases=invalid)
        self.assertEqual(self.invoke("recall", query), data)
        prepare(self.base, self.rev, self.paths)
        self.assertFalse(self.invoke("recall", query)["recall"])

    def test_spent_deadline_rejects_before_git_and_recovers(self):
        with patch(
            "experimental.navigator.context.workspace_revision",
            side_effect=AssertionError,
        ):
            self.invoke("recall", self.pin | dict(remaining_ms=25), True)
            self.invoke("recall", self.pin | dict(remaining_ms=201), True)
            self.invoke("recall", self.pin | dict(remaining_ms=True), True)
        self.assertTrue(self.invoke("recall", self.pin)["recall"])
