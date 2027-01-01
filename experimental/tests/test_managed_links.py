"""Managed links use real scoped Git blobs, including colliding definitions."""

import os
import unittest
from unittest.mock import patch

from nexa_code.evidence import result_size
from experimental.navigator.connect_source import TraceQuery
from experimental.navigator.managed_links import exact_lookup, linked
from experimental.navigator.session import Session
from experimental.tests import test_connect


class ManagedLinks(unittest.TestCase):
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo

    def setUp(self):
        test_connect.Connected.setUp(self)
        self.enterContext(
            patch.dict(os.environ, NEXA_CODE_NAVIGATION_ROOT=str(self.base / "nav"))
        )

    def pinned(self, scope=""):
        s = Session(self.cfg, repo="demo", sha=self.sha, scope=scope)
        s.catalog = self.server.catalog_for(s.rev)
        return s

    def test_runtime_loader_enforces_distinct_file_limit_even_after_eviction(self):
        paths = {f"pkg/unit_{i}.py": f"VALUE = {i}\n" for i in range(65)}
        self.setup_repo(**paths, **{"pkg/test_skip.py": "pass\n"})
        query = TraceQuery(self.pinned("pkg"), tests=False)
        with query.batch_blobs():
            for path in ("app.py", "pkg/missing.py", "pkg/test_skip.py"):
                self.assertIsNone(query.load(path))
            self.assertFalse(query.opened)
            for path in list(paths)[:64]:
                self.assertIsNotNone(query.load(path))
            self.assertFalse(query.capped)
            self.assertIsNone(query.load("pkg/unit_64.py"))
            self.assertTrue(query.capped)
            self.assertEqual(query.load("pkg/unit_0.py").lines[0], b"VALUE = 0")
            self.assertEqual(query.opened, set(list(paths)[:64]))

    def test_exact_resolution_is_scoped_and_never_falls_back(self):
        self.setup_repo(
            **{
                "a/core.py": "class A:\n    def run(self): return 2\n",
                "b/core.py": "def run(): return 3\n",
                "b/test_core.py": "def test_run(): pass\n",
            }
        )
        s = self.pinned()
        self.assertEqual(exact_lookup(s, "run")["status"], "ambiguous")
        cut = exact_lookup(s, "run", limit=1)
        self.assertEqual(cut["status"], "truncated")
        self.assertTrue(cut["truncated"])
        self.assertEqual(len(cut["matches"]), 1)
        scoped = self.pinned("a")
        match = exact_lookup(scoped, "A.run")
        self.assertEqual(match["status"], "unique")
        self.assertEqual(match, exact_lookup(s, "a.core.A.run"))
        (hit,) = match["matches"]
        self.assertEqual((hit["path"], hit["start"], hit["end"]), ("a/core.py", 2, 2))
        self.assertEqual(hit["name"], "a.core.A.run")
        self.assertEqual(exact_lookup(scoped, "b.core.run")["status"], "absent")
        self.assertEqual(exact_lookup(s, "wrong.run")["matches"], [])
        with self.assertRaises(ValueError):
            exact_lookup(s, "run()")

    def test_same_scope_alias_sibling_and_injected_receiver(self):
        self.setup_repo(
            **{
                "a.py": "def settle_fee(value):\n    return value - 2\n",
                "b.py": "def settle_fee(value):\n    return value - 3\n",
                "tests/test_a.py": "from a import settle_fee as fee\n"
                "def test_invoice():\n    assert fee(10) == 8\n",
                "tests/test_b.py": "from b import settle_fee\n"
                "def test_invoice():\n    assert settle_fee(10) == 7\n",
                "tests/test_injected.py": "def test_unknown(worker):\n"
                "    assert worker.settle_fee(10) == 6\n",
                "tests/test_setup.py": "from a import settle_fee\n"
                "def fixture(): return settle_fee(10)\n",
            }
        )
        s = self.pinned()
        (self.root / "tests/test_a.py").write_text("raise RuntimeError('dirty')")
        before = s.remaining, s.calls_left, list(s.q.excerpts)
        result = linked(s, "a.py", 2)
        self.assertEqual(
            result["items"],
            [["tests/test_a.py", 2, 3, "def test_invoice():\n    assert fee(10) == 8"]],
        )
        (link,) = result["links"]
        self.assertEqual(link["site"][:2], ["tests/test_a.py", 3])
        self.assertEqual(link["via"], [["tests/test_a.py", 1, 1]])
        self.assertEqual(link["target"], ["a.py", 1, 2, "settle_fee"])
        self.assertEqual(link["status"], "static")
        (lead,) = result["leads"]
        self.assertEqual(lead["site"][0], "tests/test_injected.py")
        self.assertEqual(lead["status"], "unresolved")
        self.assertNotIn("target", lead)
        self.assertIn("unresolved_binding", result["gaps"])
        self.assertEqual(before, (s.remaining, s.calls_left, s.q.excerpts))

    def test_forward_and_reverse_preserve_actual_binding(self):
        self.setup_repo(
            **{
                "pkg/core.py": "def charge(value): return value + 1\n",
                "pkg/front.py": "from .core import charge as bill\n"
                "def run(value):\n    return bill(value)\n",
                "pkg/outer.py": "from other import charge\n"
                "def run(value): return charge(value)\n",
                "other.py": "def charge(value): return 'outside'\n",
            }
        )
        s = self.pinned("pkg")
        callers = linked(s, "pkg/core.py", 1, kind="callers")
        self.assertEqual([row[0] for row in callers["items"]], ["pkg/front.py"])
        target = linked(s, "pkg/front.py", 2, kind="callees")
        self.assertEqual(target["links"], callers["links"])
        self.assertEqual(target["items"][0][:3], ["pkg/core.py", 1, 1])
        self.assertIn("unresolved_binding", callers["gaps"])
        self.assertNotIn("outside", str(callers))
        with self.assertRaises(ValueError):
            linked(s, "other.py", 1)
        self.assertIn("no_static_link", linked(s, "pkg/core.py", 1)["gaps"])

    def test_limits_and_oversized_rows(self):
        self.setup_repo(
            **{
                "test_app.py": "from app import launch\n"
                "def test_a():\n    assert launch(5) == 5\n"
                "def test_b():\n    assert launch(6) == 6\n",
            }
        )
        s = self.pinned()
        page = linked(s, "app.py", 1, limit=1)
        self.assertTrue(page["truncated"])
        self.assertEqual(len(page["links"]), 1)
        self.assertEqual(len(page["items"]), 1)
        for cap in (128, 255, 4096):
            with self.subTest(cap=cap):
                page = linked(s, "app.py", 1, max_bytes=cap)
                self.assertLessEqual(result_size(page), cap)
                self.assertEqual(len(page["links"]), len(page["items"]))
                self.assertEqual(page["truncated"], cap < 4096)
        for args in (dict(limit=True), dict(max_bytes=-1), dict(kind="unknown")):
            with self.assertRaises(ValueError):
                linked(s, "app.py", 1, **args)

    def test_mutated_policy_invalidates_both_paths(self):
        self.setup_repo()
        s = self.pinned()
        s.rev.config.ignore_names.add("app.py")
        with self.assertRaises(ValueError):
            exact_lookup(s, "launch")
        with self.assertRaises(ValueError):
            linked(s, "app.py", 1)

    def test_injected_call_line_cannot_fall_back_to_a_different_call(self):
        self.setup_repo(
            "def charge(amount): return amount - 5\n"
            "def launch(charge):\n    result = charge(8)\n    return save(result)\n"
            "def save(value): return value\n"
        )
        s = self.pinned()
        result = linked(s, "app.py", 3, kind="callees")
        self.assertEqual(result["links"], [])
        self.assertEqual(result["items"], [])
        self.assertEqual(result["leads"][0]["call"], "charge")
        whole = linked(s, "app.py", 2, kind="callees")
        self.assertEqual(whole["links"][0]["target"], ["app.py", 5, 5, "save"])
        self.assertEqual(whole["leads"], result["leads"])

    def test_full_body_if_it_fits_and_flag_clipping(self):
        self.setup_repo(
            **{
                "test_app.py": "from app import launch\ndef test_long():\n"
                + "    x = 2\n" * 90
                + "    assert launch(x) == x\n"
            }
        )
        s = self.pinned()
        full = linked(s, "app.py", 1)
        self.assertFalse(full["truncated"])
        self.assertEqual(full["items"][0][:3], ["test_app.py", 2, 93])
        clipped = linked(s, "app.py", 1, max_bytes=400)
        self.assertTrue(clipped["truncated"])
        self.assertIn("links_truncated", clipped["gaps"])
        self.assertIn("assert launch(x)", clipped["items"][0][3])
        self.assertLessEqual(result_size(clipped), 400)

    def test_non_utf8_test_cannot_enter_managed_evidence(self):
        self.setup_repo(
            **{
                "test_legacy.py": b"# coding: latin-1\nfrom app import launch\n"
                b"def test_old():\n    assert launch('\xe9')\n"
            }
        )
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            linked(self.pinned(), "app.py", 1)

    def test_partial_inventory_and_unsupported_anchors_are_explicit(self):
        self.setup_repo(**{"bad.py": "def broken(:\n", "runner.rs": "fn launch() {}\n"})
        s = self.pinned()
        self.assertIn("partial_index", exact_lookup(s, "broken")["gaps"])
        self.assertIn("partial_index", linked(s, "app.py", 1)["gaps"])
        for path in ("bad.py", "runner.rs"):
            result = linked(s, path, 1)
            self.assertEqual(result["links"], [])
            self.assertIn("unsupported_anchor", result["gaps"])

    def test_no_substitution_when_only_sibling_and_shadowed_method_exist(self):
        self.setup_repo(
            "class Engine:\n"
            "    def __init__(self, op): self.apply = op\n"
            "    def apply(self, arg): return arg\n",
            **{
                "other.py": "def apply(x): return x\n",
                "test_app.py": "from app import Engine\nfrom other import apply\n"
                "def test_other(): assert apply(4) == 4\n"
                "def test_shadow():\n    engine = Engine(apply)\n"
                "    assert engine.apply(4) == 4\n",
            },
        )
        result = linked(self.pinned(), "app.py", 3)
        self.assertEqual(result["links"], [])
        self.assertEqual(result["items"], [])
        self.assertIn("no_static_link", result["gaps"])
        self.assertEqual(result["leads"][0]["call"], "engine.apply")
