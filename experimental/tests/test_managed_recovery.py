"""Exercise the real source index and publication boundary under controlled contention."""

from concurrent.futures import wait
from contextlib import closing
import os
import sqlite3
from threading import Event
import unittest
from unittest.mock import patch

from nexa_code.evidence import result_size
from experimental.decision_view import DecisionView
from experimental.navigator import managed_read
from experimental.navigator.maintenance import Maintenance, health, repair, resolve
from experimental.navigator.managed import ManagedServer
from experimental.navigator.projection import path_for
from experimental.tests import test_connect


class Recovery(unittest.TestCase):
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo

    def setUp(self):
        test_connect.Connected.setUp(self)
        os.environ["NEXA_CODE_NAVIGATION_ROOT"] = str(self.base / "nav")
        self.setup_repo(
            "from lib import pick\ndef launch(value):\n    return pick(value)\n",
            **{"lib.py": "def pick(value):\n    return value + 1\n"},
        )
        self.a = resolve(self.cfg, repo="demo", sha=self.sha)
        self.served = []
        self.started, self.release = Event(), Event()

        def worker(rev):
            self.served.append(rev.sha)
            self.started.set()
            if not self.release.wait(timeout=6):
                raise TimeoutError("Blocked fixture")
            return repair(rev)

        self.server = ManagedServer(
            self.base, self.cfg, route=True, maintenance=Maintenance(worker)
        )
        self.addCleanup(self.server.close)
        self.addCleanup(self.release.set)

    def ask(self, **kwargs):
        args = self.args | {"context": []} | kwargs
        if "path" in args or args.get("symbols") is None:
            args.pop("symbols", None)
        return self.server.call("investigate", args)

    def collect(self, page):
        future = self.server.pending[page["resume"]].future
        self.assertTrue(wait([future], timeout=6).done)
        return self.server.call("investigate", {"resume": page["resume"]})

    def invalidate(self):
        with closing(sqlite3.connect(path_for(self.a))) as db, db:
            db.execute("UPDATE meta SET stamp = 'stale'")

    def new_commit(self):
        (self.root / "app.py").write_text("def launch(value):\n    return 808\n")
        self.git("add", "app.py")
        self.git("commit", "-m", "B")
        return self.git("rev-parse", "HEAD").decode().strip()

    def test_cold_read_expiring_in_git_cannot_publish_or_start_a_repair(self):
        self.invalidate()
        original = managed_read.partial_read

        def slow_read(s, *args):
            item = original(s, *args)
            self.assertTrue(item)
            s.deadline = 0
            return item

        with (
            patch.object(managed_read, "partial_read", slow_read),
            patch.object(self.server.maintenance, "submit") as submit,
            self.assertRaisesRegex(ValueError, "Time limit"),
        ):
            self.ask(path="lib.py", start=1, end=10)
        submit.assert_not_called()
        self.assertFalse(self.server.pending)
        self.assertFalse(self.server.sessions)

    def test_warmup_lead_is_not_reissued_as_supplemental_source(self):
        self.invalidate()
        first = self.ask(symbols=None, question="How does launch pick a value?")
        self.assertEqual(first["origin"], "index_lead")
        self.release.set()
        follow = self.collect(first)
        self.assertTrue(follow["items"])
        for p, a, b, _ in first["items"]:
            for q, lo, hi, _ in follow["items"]:
                self.assertTrue(p != q or hi < a or lo > b)

    def test_two_waiters_switch_checkout_and_keep_old_pin(self):
        self.invalidate()
        self.assertEqual(health(self.a)["navigation"], "mismatch")
        # The legacy in-memory fallback is deliberately allowed on discover.
        self.server.call("discover", self.args | {"context": []})
        self.assertFalse(next(iter(self.server._catalogs.values())).prepared)
        first = self.ask(relation="callees", max_calls=3, max_bytes=8192)
        self.assertTrue(self.started.wait(1))
        self.assertEqual(first["origin"], "index_lead")
        self.assertIn("pick(value)", str(first["items"]))
        second = self.ask(path="lib.py")
        self.assertEqual(second["origin"], "git")
        self.assertEqual(self.served, [self.sha])
        poll = self.server.investigate({"resume": first["resume"]})
        self.assertEqual(poll["state"], "pending")
        with self.assertRaisesRegex(ValueError, "reserved"):
            self.server.investigate({"resume": first["resume"]})
        with self.assertRaises(ValueError):
            self.server.investigate({"resume": first["resume"], "scope": "elsewhere"})
        new = self.new_commit()
        self.release.set()
        result = self.collect(first)
        self.assertEqual(result["sha"], self.sha)
        self.assertIn("value + 1", str(result["items"]))
        self.assertNotIn("808", str(result))
        self.assertEqual(result["calls_left"], 0)
        self.assertEqual(
            result["bytes_left"], 8192 - sum(map(result_size, (first, poll, result)))
        )
        self.assertEqual(self.collect(second)["sha"], self.sha)
        self.assertEqual(self.served, [self.sha])
        with self.assertRaises(ValueError):
            self.server.investigate({"resume": first["resume"]})
        new_page = self.ask()
        self.assertEqual(new_page["sha"], new)
        self.assertIn("808", str(self.collect(new_page)["items"]))
        self.assertEqual(self.served, [self.sha, new])

    def test_decision_view_follows_verified_recovery_after_session_transfer(self):
        view = DecisionView(repo="demo", sha=self.sha)

        def call(name, **args):
            return self.server.call(name, args)

        next(
            view.investigate(
                call, question="Launch", path="app.py", start=1, end=3, context=[]
            )
        )
        previous = view.session
        self.invalidate()
        stream = view.investigate(
            call, question="Pick", path="lib.py", start=1, end=2, context=[]
        )
        self.assertIn("navigation_pending", next(stream))
        self.assertIsNone(view.session)
        self.assertNotIn(previous, self.server.sessions)
        with self.assertRaisesRegex(ValueError, "pending"):
            next(view.investigate(call, question="Another request"))
        self.release.set()
        self.assertEqual(len(list(stream)), 1)
        self.assertNotEqual(previous, view.session)
        self.assertIn(view.session, self.server.sessions)
        self.assertEqual(
            view.citations(["A3", "B2"]), [["app.py", 3, 3], ["lib.py", 2, 2]]
        )

    def test_missing_snapshot_known_path_and_partial_budget(self):
        new = self.new_commit()
        (self.root / "app.py").write_text("dirty")
        page = self.ask(path="app.py", max_calls=2, max_bytes=1024)
        self.assertEqual(page["origin"], "git")
        self.assertEqual(page["sha"], new)
        self.assertIn("808", str(page["items"]))
        self.assertNotIn("dirty", str(page))
        self.release.set()
        final = self.collect(page)
        self.assertTrue(final["already_opened"])
        self.assertEqual(final["calls_left"], 0)
        self.assertEqual(
            final["bytes_left"], 1024 - result_size(page) - result_size(final)
        )
        self.assertEqual(self.ask(sha=self.sha)["sha"], self.sha)

    def test_failure_before_publish_and_negative_cache(self):
        self.invalidate()
        with patch("experimental.prepare.publish", side_effect=OSError("unavailable")):
            page = self.ask()
            self.release.set()
            self.assertEqual(self.collect(page)["state"], "failed")
        self.assertEqual(health(self.a)["navigation"], "mismatch")
        again = self.ask()
        self.assertIn("repair_throttled", again["gaps"])
        self.assertNotIn("resume", again)
        self.assertEqual(self.served, [self.sha])
        self.assertEqual(repair(self.a)["extracted_blobs"], 0)
        self.assertEqual(self.ask()["state"], "ready")

    def test_expired_waiter_never_revives_and_valid_waiter_survives(self):
        self.invalidate()
        a = self.ask()
        b = self.ask()
        self.server.pending[a["resume"]].session.deadline = 0
        with self.assertRaises(ValueError):
            self.server.investigate({"resume": a["resume"]})
        self.release.set()
        self.assertEqual(self.collect(b)["state"], "ready")
        self.assertEqual(self.served, [self.sha])

    def test_missing_navigation_no_inline_build(self):
        path_for(self.a).unlink()
        with patch("experimental.navigator.corpus.build", side_effect=AssertionError):
            page = self.ask(symbols=None, question="launch")
            self.assertEqual(page["navigation"], "missing")
            self.assertEqual(page["origin"], "index_lead")
        self.release.set()
        self.assertEqual(self.collect(page)["sha"], self.sha)

    def test_no_work_on_invalid_arguments_or_unsafe_database(self):
        self.invalidate()
        with self.assertRaises(ValueError):
            self.ask(path="../lib.py")
        with self.assertRaises(ValueError):
            self.ask(path="lib.py", scope="pkg")
        with self.assertRaises(ValueError):
            self.ask(relation="test", symbols=["a", "b"])
        self.assertFalse(self.server.pending)
        path_for(self.a).with_name(path_for(self.a).name + "-wal").symlink_to(
            self.config
        )
        page = self.ask(path="app.py")
        self.assertEqual(page["navigation"], "unavailable")
        self.assertIn("repair_unavailable", page["gaps"])
        self.assertFalse(self.server.pending)

    def test_batch_validates_the_last_address_before_retiring_a_session(self):
        page = self.ask(path="app.py", start=1, end=1)
        sid = page["session"]
        self.invalidate()
        batch = dict(
            session=sid,
            question="Which functions?",
            context=[],
            ranges=[
                dict(path="app.py", start=2, end=3),
                dict(path="lib.py", start=44, end=46),
            ],
        )
        with self.assertRaises(ValueError):
            self.server.investigate(batch)
        self.assertFalse(self.server.pending)
        self.assertFalse(self.started.is_set())
        s = self.server.sessions[sid]
        self.assertEqual(s.opened_rows, page["items"])
        self.assertEqual(s.calls_left, page["calls_left"])
        self.assertEqual(s.remaining, page["bytes_left"])
        batch["ranges"][1].update(start=1, end=2)
        pending = self.server.investigate(batch)
        self.assertEqual(pending["items"], [])
        self.release.set()
        final = self.collect(pending)
        self.assertEqual(
            [row[:3] for row in final["items"]], [["app.py", 2, 3], ["lib.py", 1, 2]]
        )
        self.assertEqual(final["sha"], page["sha"])

    def test_repair_reissues_session_and_invalidates_labels(self):
        page = self.ask()
        old = page["session"]
        labels = self.server.call("check_decision", dict(session=old))
        self.invalidate()
        msg = dict(
            session=old, at=0, relation="callees", question="Which call is made?"
        )
        deferred = self.server.investigate(msg)
        with self.assertRaises(ValueError):
            self.server.investigate(msg)
        self.release.set()
        result = self.collect(deferred)
        self.assertNotEqual(result["session"], old)
        self.assertEqual(result["sha"], self.sha)
        self.assertIn("value + 1", str(result["items"]))
        fresh = self.server.call("check_decision", dict(session=result["session"]))
        self.assertNotEqual(labels["packet"], fresh["packet"])
        self.assertEqual(len(fresh["ranges"]), 2)

    def test_never_offer_an_uncollectible_token(self):
        self.invalidate()
        page = self.ask(max_bytes=1024, scope="/".join(["d" * 99] * 6))
        self.assertNotIn("resume", page)
        self.assertIn("continuation_exceeds_budget", page["gaps"])
        self.assertLessEqual(result_size(page), 1024)
        self.assertFalse(self.server.pending)

    def test_automatic_client_collects_once_without_reasking(self):
        from experimental.managed_client import investigate

        self.invalidate()
        sent = []

        def call(name, **args):
            sent.append(args)
            return self.server.call(name, args)

        pages = investigate(call, **self.args, context=[])
        partial = next(pages)
        self.release.set()
        self.assertTrue(
            wait([self.server.pending[partial["resume"]].future], timeout=6).done
        )
        with patch("experimental.managed_client.time.sleep") as pause:
            (final,) = pages
        pause.assert_called_once_with(partial["retry_ms"] / 1000)
        self.assertEqual(sent[1:], [dict(resume=partial["resume"], collect="wait")])
        self.assertEqual(final["sha"], self.sha)
        self.assertIn(final["session"], self.server.sessions)

    def test_generic_test_request_keeps_selected_definition_and_updates_facts(self):
        self.setup_repo(
            **{
                "test_one.py": "from app import launch as go\ndef test_go(): assert go(4)==5\n",
                "other.py": "def launch(value): return 7\n",
                "test_other.py": "from other import launch\ndef test_launch(): assert launch(4)==7\n",
            }
        )
        first = self.ask(required_outcomes=["action"])
        chosen = first["session"]
        old = self.server.call("check_decision", dict(session=chosen))
        tests = self.server.investigate(
            dict(
                session=chosen,
                question="Which test covers this?",
                context=[],
                add_outcomes=["regression coverage"],
            )
        )
        self.assertIn("test_one.py", str(tests["links"]))
        self.assertNotIn("test_other.py", str(tests))
        labels = self.server.call("check_decision", dict(session=chosen))
        self.assertNotEqual(old["packet"], labels["packet"])
        self.assertEqual(labels["required_outcomes"], ["action", "regression coverage"])
        with self.assertRaises(ValueError):
            self.server.investigate(
                dict(
                    session=chosen, question="Any other tests?", add_outcomes=["ACTION"]
                )
            )

    def test_exact_and_reverse_pages_do_not_change_choice(self):
        self.setup_repo(
            **{
                f"test_{i}.py": f"from app import launch\ndef test_x(): assert launch({i}) == {i + 1}\n"
                for i in range(5)
            }
        )
        first = self.ask(symbols=["test_x"])
        self.assertEqual(first["symbols"]["test_x"]["next_offset"], 4)
        more = self.server.investigate(
            dict(
                session=first["session"],
                question="Other matches?",
                symbols=["test_x"],
                offset=4,
            )
        )
        self.assertEqual(more["symbols"]["test_x"]["status"], "ambiguous")
        self.assertFalse(more["items"])
        start = self.ask(relation="test")
        self.assertEqual(start["next_offset"], 4)
        rest = self.server.investigate(
            dict(
                session=start["session"],
                question="Other tests?",
                at=0,
                relation="test",
                offset=4,
            )
        )
        self.assertEqual(
            [e["site"][0] for e in start["links"] + rest["links"]],
            [f"test_{i}.py" for i in range(5)],
        )
        self.assertNotIn("next_offset", rest)

    def test_source_removed_mid_investigation_reopens_same_commit(self):
        from nexa_code.index import db_path

        first = self.ask()
        db_path(self.cfg).rename(self.base / "old.sqlite")
        self.new_commit()
        partial = self.server.investigate(
            dict(
                session=first["session"],
                question="What does launch do?",
                path="app.py",
                context=[],
            )
        )
        self.assertEqual(partial["source"], "missing")
        self.release.set()
        final = self.collect(partial)
        self.assertEqual(final["sha"], self.sha)
        self.assertNotEqual(final["session"], first["session"])
        self.assertEqual(self.served, [self.sha])

    def test_final_collection_can_wait_without_spending_poll_calls(self):
        from experimental.managed_client import investigate
        from threading import Timer

        self.invalidate()
        sent = []

        def call(name, **args):
            sent.append(args)
            return self.server.call(name, args)

        stream = investigate(call, **self.args, context=[], max_calls=2)
        partial = next(stream)
        self.assertTrue(self.started.wait(1))
        self.assertEqual(partial["calls_left"], 1)
        timer = Timer(0.1, self.release.set)
        timer.start()
        self.addCleanup(timer.cancel)
        with patch("experimental.managed_client.time.sleep"):
            (final,) = stream
        self.assertEqual(len(sent), 2)
        self.assertEqual(final["calls_left"], 0)
        self.assertEqual(final["state"], "ready")

    def test_generations_cannot_be_mixed_and_review_context_uses_each_side(self):
        from experimental.navigator.context_index import prepare

        self.setup_repo(
            **{
                "spec.md": "# Launch contract\nLaunch must retain one checkpoint.\n",
                "extra.md": "# Launch\nLaunch another.\n",
            }
        )
        before = resolve(self.cfg, repo="demo", sha=self.sha)
        prepare(self.base, before, ["spec.md"])
        page = self.ask(question="Launch contract", context=["recall"])
        self.assertIn("retain one", str(page["context"]))
        prepare(self.base, before, ["spec.md", "extra.md"])
        result = self.server.investigate(
            dict(
                session=page["session"],
                question="Launch contract",
                path="lib.py",
                context=["recall"],
            )
        )
        self.assertIn("context:generation_changed", result["gaps"])
        self.assertNotIn("another", str(result["context"]))
        self.assertIn("value + 1", str(result["items"]))
        self.setup_repo(
            "def launch(value): return 3\n",
            **{"spec.md": "# Launch contract\nLaunch must retain three checkpoints.\n"},
        )
        after = resolve(self.cfg, repo="demo", sha=self.sha)
        prepare(self.base, after, ["spec.md"])
        report = self.server.call(
            "review_change",
            dict(
                repo="demo",
                base=before.sha,
                head=after.sha,
                comparison="direct",
                topic="Launch contract",
            ),
        )
        self.assertIn("retain one", str(report["contracts"]["before"]))
        self.assertNotIn("retain three", str(report["contracts"]["before"]))
        self.assertIn("retain three", str(report["contracts"]["head"]))
        self.assertEqual(report["contracts"]["head"]["sha"], after.sha)
        self.assertLessEqual(result_size(report), 16384)
