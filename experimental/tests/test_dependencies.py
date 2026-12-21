"""Exercise the optional navigation helper on Git and the real snapshot index."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from nexa_code.config import CodeConfig, RegistrySource
from nexa_code.evidence import result_size
from nexa_code.index import build_index
from experimental.dependencies import dependencies


class Dependencies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        env = patch.dict(os.environ, NEXA_CODE_INDEX_PATH=str(root / "db.sqlite"))
        env.start()
        cls.addClassCleanup(env.stop)
        cls.repo = root / "repo"
        pkg = cls.repo / "app"
        pkg.mkdir(parents=True)
        cls.config = CodeConfig(
            sources=[RegistrySource("fixture", cls.repo)], default_repo="fixture"
        )

        def git(*args):
            return subprocess.check_output(
                [
                    "git",
                    "-c",
                    "core.hooksPath=/dev/null",
                    "-c",
                    "commit.gpgsign=false",
                    "-c",
                    "user.email=dev@example.invalid",
                    "-c",
                    "user.name=Fixture",
                    *args,
                ],
                cwd=cls.repo,
                text=True,
                stderr=subprocess.PIPE,
            ).strip()

        git("init", "-b", "main")
        (pkg / "__init__.py").touch()
        (pkg / "run.py").write_text(
            "from .worker import execute as start\n"
            "def run():\n"
            "    return start()\n"
            "def choose(trainer):\n"
            "    provider = trainer.context\n"
            "    def save():\n"
            "        return provider.persist()\n"
            "    return save()\n"
            "def read(policy):\n"
            "    return policy.restore()\n"
            "def noisy(policy):\n"
            "    return policy.load()\n"
            "def unbound(policy):\n"
            "    return policy.missing()\n"
        )
        (pkg / "external.py").write_text(
            "import os as system\n"
            "from other import restore as outside\n"
            "def get(): pass\n"
            "def run():\n"
            "    system.environ.get('test')\n"
            "    outside()\n"
        )
        (pkg / "worker.py").write_text(
            "def execute():\n"
            "    def deferred(): return unused()\n"
            "    return step()\n"
            "def step(): return 42\n"
            "def unused(): pass\n"
            "class Provider:\n"
            "    def persist(self): return step()\n"
            "    def restore(self): pass\n"
            "def save(): pass\n"
        )
        (pkg / "dense.py").write_text(
            "def fan(policy):\n" + "    policy.restore()\n" * 40
        )
        (cls.repo / "other.py").write_text(
            "def restore(): pass\n"
            + "".join(f"class Impl{i}:\n    def load(self): pass\n" for i in range(5))
        )
        (cls.repo / ".env.py").write_text("def restore(): pass\n")
        (pkg / "types.py").write_text(
            "class Concrete:\n"
            "    def load(self): return done()\n"
            "    def dispatch(self): return self.load()\n"
            "    @classmethod\n"
            "    def build(cls): return cls.load()\n"
            "    @staticmethod\n"
            "    def pretend(self): return self.load()\n"
            "def done(): pass\n"
            "def entry(obj: Concrete): return obj.load()\n"
        )
        (pkg / "typed.py").write_text(
            "from .types import Concrete as Alias\n"
            "from other import Impl0\n"
            "def entry(obj: 'Alias'): return obj.load()\n"
            "def write(obj: Alias, new):\n"
            "    obj = new\n"
            "    return obj.load()\n"
            "def assigned(factory):\n"
            "    obj: Alias = factory()\n"
            "    return obj.load()\n"
            "def hidden(obj: Impl0): return obj.load()\n"
            "def shadow(obj: Alias):\n"
            "    def inner(obj): return obj.load()\n"
            "    return inner(obj)\n"
            "def patched(obj: Alias, override):\n"
            "    obj.load = override\n"
            "    return obj.load()\n"
        )
        (pkg / "pages.py").write_text(
            "def run(policy): return many(policy)\n"
            "def many(policy):\n"
            + "    policy.restore()\n"
            * 40
            + "def request(p): return p.process()\n"
            "class First:\n"
            "    def process(self): return slow()\n"
            "class Second:\n"
            "    def process(self):\n" + "        slow()\n" * 36 + "def slow(): pass\n"
        )
        (pkg / "inherit.py").write_text(
            "from .worker import Provider\n"
            "class Child(Provider):\n"
            "    def run(self): return self.persist()\n"
            "def build(): return Child()\n"
        )
        (pkg / "factory.py").write_text(
            "from .inherit import build\n"
            "def main():\n"
            "    x = build()\n"
            "    return x.persist()\n"
        )
        (pkg / "limits.py").write_text(
            "def run(): return step()\n"
            "def step(): return final()\n"
            "def final(): pass\n"
            "def calls():\n"
            + "    run()\n" * 32
            + "def large(): return "
            + "x" * 900
            + "()\n"
            "def choose(x): return x.Concrete()\n"
        )
        git("add", ".")
        git("commit", "-m", "fixture")
        cls.sha = git("rev-parse", "HEAD")
        build_index(cls.config, "fixture", cls.sha)
        cls.linked = root / "linked"
        git("worktree", "add", "--detach", str(cls.linked), cls.sha)
        (pkg / "worker.py").write_text("def execute(): return None\n")
        git("commit", "-am", "advance main")
        cls.new_sha = git("rev-parse", "HEAD")
        build_index(cls.config, "fixture", cls.new_sha)
        (cls.linked / "app/run.py").write_text("def run(): return 'dirty'\n")

    def trace(self, *ranges, **options):
        return dependencies(
            self.config,
            ranges,
            repo="fixture",
            workspace=str(self.linked),
            sha=self.sha,
            **options,
        )

    def test_import_and_two_hops_ignore_dirty_checkout_and_nested_body(self):
        result = self.trace("app/run.py:3", depth=2)
        self.assertEqual(result["sha"], self.sha)
        self.assertFalse(result["truncated"])
        first, second = result["items"]
        self.assertEqual(first["via"], [["app/run.py", 1, 1]])
        self.assertEqual(first["target"], ["app/worker.py", 1, 3, "execute"])
        self.assertEqual(second["target"], ["app/worker.py", 4, 4, "step"])
        self.assertEqual(second["hop"], 2)
        self.assertEqual(
            result,
            dependencies(
                self.config,
                ["app/run.py:3"],
                repo="fixture",
                workspace=str(self.repo),
                sha=self.sha,
                depth=2,
            ),
        )

    def test_dynamic_and_nested_are_leads_never_followed_as_static(self):
        outer, inner = self.trace("app/run.py:7-8", depth=2)["items"]
        self.assertEqual(outer["receiver_line_hint"], 5)
        self.assertEqual(outer["candidates"][0][:3], ["app/worker.py", 7, 7])
        self.assertEqual(inner["candidates"], [["app/run.py", 6, 7, "save"]])
        for item in (outer, inner):
            self.assertEqual(item["status"], "unresolved")
            self.assertNotIn("target", item)

    def test_competing_names_and_scope(self):
        rows = self.trace("app/run.py:10")["items"][0]["candidates"]
        self.assertEqual([r[0] for r in rows], ["app/worker.py", "other.py"])
        row = self.trace("app/run.py:10", scope="app")["items"][0]
        self.assertEqual(row["candidates"], rows[:1])
        self.assertEqual(row["status"], "unresolved")
        with self.assertRaises(ValueError):
            self.trace("other.py:1", scope="app")
        with self.assertRaises(ValueError):
            self.trace(".env.py:1")

    def test_common_method_and_no_match_do_not_invent_targets(self):
        broad, missing = self.trace("app/run.py:12", "app/run.py:14")["items"]
        self.assertTrue(broad["ambiguous"])
        self.assertNotIn("ambiguous", missing)
        for row in (broad, missing):
            self.assertNotIn("candidates", row)
            self.assertNotIn("target", row)

    def test_overlapping_sites_and_budget(self):
        request = ("app/dense.py:2-41", "app/run.py:3", "app/run.py:3")
        for budget in (1024, 2048, 8192, 65536):
            r = self.trace(*request, max_bytes=budget)
            self.assertLessEqual(result_size(r), budget)
            self.assertTrue(r["truncated"])
            self.assertEqual(r["items"][1]["target"][0], "app/worker.py")
            self.assertEqual(sum(row["call"] == "start" for row in r["items"]), 1)
            self.assertLessEqual(len(r["items"]), 32)
            self.assertEqual(
                json.dumps(r), json.dumps(self.trace(*request, max_bytes=budget))
            )

    def test_unavailable_imports_never_match_unrelated_local_names(self):
        result = self.trace("app/external.py:5-6", "app/external.py:4", scope="app")
        self.assertEqual(result["no_call_indices"], [1])
        self.assertEqual(len(result["items"]), 2)
        for row in result["items"]:
            self.assertEqual(row["status"], "unresolved")
            self.assertNotIn("candidates", row)

    def test_bad_ranges_fail(self):
        for item in (
            "app/run.py:3-",
            "app/run.py:3-1",
            "app/run.py:0",
            "app/run.py:300",
            "../app/run.py:1",
            "app/run.py",
        ):
            with self.subTest(item=item), self.assertRaises(ValueError):
                self.trace(item)

    def test_annotation_alias_and_enclosing_class_are_only_hints(self):
        for path in (
            "types.py:3",
            "types.py:5",
            "types.py:9",
            "typed.py:3",
            "typed.py:9",
        ):
            with self.subTest(path=path):
                (edge,) = self.trace("app/" + path, depth=2)["items"]
                self.assertEqual(edge["receiver_hint"], "app.types.Concrete.load")
                self.assertEqual(
                    edge["candidates"],
                    [["app/types.py", 2, 2, "app.types.Concrete.load"]],
                )
                self.assertEqual(edge["status"], "unresolved")
                self.assertNotIn("target", edge)

    def test_no_stale_or_out_of_scope_type_hints(self):
        for path in ("types.py:7", "typed.py:6", "typed.py:12", "typed.py:16"):
            (edge,) = self.trace("app/" + path)["items"]
            self.assertNotIn("receiver_hint", edge)
            self.assertTrue(edge["ambiguous"])
        (edge,) = self.trace("app/typed.py:10", scope="app", depth=2)["items"]
        self.assertNotIn("candidates", edge)
        self.assertNotIn("choices", edge)

    def collect(self, *ranges, **args):
        pages = []
        cursor = None
        for _ in range(50):
            r = self.trace(*ranges, cursor=cursor, **args)
            self.assertLessEqual(result_size(r), args["max_bytes"])
            self.assertLessEqual(len(r["items"]), 32)
            self.assertTrue(r["items"])
            self.assertEqual(r["truncated"], "next_cursor" in r)
            pages.append(r)
            if not r["truncated"]:
                return pages
            self.assertNotEqual(cursor, r["next_cursor"])
            cursor = r["next_cursor"]
        self.fail("Pagination did not terminate")

    def test_complete_pages_across_both_caps_and_overlapping_ranges(self):
        for depth, sites in (
            (1, ("app/dense.py:2-41", "app/dense.py:2-41")),
            (2, ("app/pages.py:1",)),
        ):
            large = self.collect(*sites, max_bytes=65536, depth=depth)
            small = self.collect(*sites, max_bytes=1536, depth=depth)
            self.assertEqual(len(large), 2)
            self.assertGreater(len(small), 2)
            rows = [r for p in large for r in p["items"]]
            self.assertEqual(rows, [r for p in small for r in p["items"]])
            children = rows[depth - 1 :]
            self.assertEqual(
                [x["site"][1] for x in children], list(range(depth + 1, depth + 41))
            )
            self.assertTrue(
                all(len(x["candidates"]) == 2 and x["hop"] == depth for x in children)
            )

    def test_confirm_selects_only_reviewed_body_and_remains_unresolved(self):
        site = "app/pages.py:43"
        (edge,) = self.trace(site, depth=2)["items"]
        one, two = edge["choices"]
        first = self.trace(site, depth=2, confirm=one)
        self.assertEqual(len(first["items"]), 1)
        self.assertEqual(first["items"][0]["site"][1], 45)
        second = self.collect(site, depth=2, confirm=two, max_bytes=65536)
        self.assertEqual([len(p["items"]) for p in second], [32, 4])
        for p in second:
            self.assertEqual(p["agent_choice"]["status"], "unresolved")
            self.assertEqual(p["agent_choice"]["candidate"], edge["candidates"][1])
            self.assertNotIn("target", p["agent_choice"])
            self.assertTrue(
                all(x["hop"] == 2 and x["call"] == "slow" for x in p["items"])
            )
        with self.assertRaises(ValueError):
            self.trace(site, depth=2, confirm=one, cursor=second[0]["next_cursor"])

    def test_confirmation_from_later_page_and_nested_function(self):
        rows = self.collect(
            "app/dense.py:2-41", "app/run.py:8", depth=2, max_bytes=2048
        )
        last = rows[-1]["items"][-1]
        choice = last["choices"][0]
        r = self.trace("app/dense.py:2-41", "app/run.py:8", depth=2, confirm=choice)
        self.assertEqual(r["agent_choice"]["site"], last["site"])
        self.assertEqual(r["items"], [])
        (edge,) = self.trace("app/run.py:8", depth=2)["items"]
        (item,) = self.trace("app/run.py:8", depth=2, confirm=edge["choices"][0])[
            "items"
        ]
        self.assertEqual(item["call"], "provider.persist")
        self.assertEqual(item["status"], "unresolved")

    def test_tokens_cannot_switch_pin_scope_or_request(self):
        site = "app/dense.py:2-41"
        r = self.trace(site, depth=2)
        for field, t in [
            ("cursor", r["next_cursor"]),
            ("confirm", r["items"][0]["choices"][0]),
        ]:
            args = {field: t}
            with self.assertRaises(ValueError):
                self.trace(site, depth=2, scope="app", **args)
            with self.assertRaises(ValueError):
                self.trace(site, **args)
            with self.assertRaises(ValueError):
                self.trace("app/dense.py:2-40", depth=2, **args)
            with self.assertRaises(ValueError):
                self.trace(site, depth=2, **{field: t + "a"})
            with self.assertRaises(ValueError):
                dependencies(
                    self.config,
                    [site],
                    sha=self.new_sha,
                    repo="fixture",
                    depth=2,
                    **args,
                )

    def test_unsuccessful_narrowing_preserves_inherited_and_factory_leads(self):
        for site in ("app/inherit.py:3", "app/factory.py:4"):
            with self.subTest(site=site):
                (edge,) = self.trace(site)["items"]
                self.assertEqual(edge["status"], "unresolved")
                self.assertEqual(edge["candidates"][0][:3], ["app/worker.py", 7, 7])

    def test_static_parent_frontier_survives_exact_page_boundary(self):
        for count in (31, 32):
            pages = self.collect(
                f"app/limits.py:5-{4 + count}", max_bytes=65536, depth=2
            )
            self.assertEqual(len(pages), 1 if count == 31 else 2)
            rows = [x for p in pages for x in p["items"]]
            self.assertEqual(len(rows), count + 1)
            self.assertEqual(rows[-1]["hop"], 2)
            self.assertEqual(rows[-1]["call"], "step")

    def test_oversized_edge_requires_more_room_instead_of_a_cursor_loop(self):
        with self.assertRaisesRegex(ValueError, "Increase max_bytes"):
            self.trace("app/limits.py:37", max_bytes=1024)
        (item,) = self.trace("app/limits.py:37", max_bytes=2048)["items"]
        self.assertEqual(item["call"], "x" * 900)

    def test_class_candidate_cannot_trigger_class_body_traversal(self):
        (edge,) = self.trace("app/limits.py:38", depth=2)["items"]
        with self.assertRaisesRegex(ValueError, "function or method"):
            self.trace("app/limits.py:38", depth=2, confirm=edge["choices"][0])
