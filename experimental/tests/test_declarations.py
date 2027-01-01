"""Optional discovery context must not consume already promised source."""

import os
import unittest
from copy import deepcopy
from unittest.mock import patch

from nexa_code.evidence import result_size
from experimental.decision_view import DecisionView
from experimental.navigator.managed import ManagedServer
from experimental.navigator.managed_read import _add_declarations
from experimental.navigator.search import Location
from experimental.tests import test_connect

OWNER = """class Loader:
    # The comment and decorator are not part of the class header.
    @staticmethod
    def load():
        return 2

class Later(
    Loader,
):
    def close(self):
        return None
"""
TEST = """from pkg.worker import Loader as Run
from unrelated import other

def test_actual():
    assert Run() == 2
    assert other()

def test_shadow(Run):
    assert Run()

def test_inner():
    def check():
        return Run()
    return check()
"""
CODE = "pkg/worker.py"
CHECK = "tests/test_worker.py"
BOUND = "client/encode.py"
INIT = "client/__init__.py"
BOUND_BODY = (
    "from formats.wire import encode\n\ndef emit(value):\n    return encode(value)\n"
    "\ndef encode_many(values):\n    return [emit(value) for value in values]\n"
)
REQUIREMENT = """from formats.version import release as api

if api != 'v2':
    raise ImportError("v2 required")
"""
LARGE = "pkg/large.py"
RECEIVER = "store/cache.py"
RECEIVER_BODY = """class Entry:
    def __init__(self, directory, revision):
        self.location = directory.name
        self.snapshot = revision
        self.unrelated = compute()

def valid(path, expected):
    entry = Entry(path, expected)
    return entry.snapshot == current()

def injected(path, expected, Entry):
    entry = Entry(path, expected)
    return entry.snapshot == current()

def replaced(path, expected):
    entry = Entry(path, expected)
    entry = cached()
    return entry.snapshot == current()

def overwritten(path, expected):
    entry = Entry(path, expected)
    entry.snapshot = different()
    return entry.snapshot == current()
"""
LONG_OWNER = (
    "class Loader"
    + "X" * 300
    + ":\n    def load(self):\n        return "
    + repr("y" * 450)
    + "\n"
)


def row(path, n):
    return [path, n, n, (OWNER if path == CODE else TEST).splitlines()[n - 1]]


class Declarations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = cls.fixture = test_connect.Connected()
        cls.addClassCleanup(f.doCleanups)
        f.setUp()
        cls.enterClassContext(
            patch.dict(os.environ, NEXA_CODE_NAVIGATION_ROOT=str(f.base / "nav"))
        )
        f.setup_repo(
            **{
                CODE: OWNER,
                CHECK: TEST,
                "src/engine/driver.py": OWNER,
                "src/pkg/worker.py": OWNER,
                "tests/test_driver.py": TEST.replace("pkg.worker", "engine.driver"),
                LARGE: LONG_OWNER,
                RECEIVER: RECEIVER_BODY,
                "store/modified.py": RECEIVER_BODY.replace(
                    "self.unrelated", "self.snapshot"
                ),
                "store/patched.py": RECEIVER_BODY + "\nEntry.__init__ = new_init\n",
                BOUND: BOUND_BODY,
                INIT: REQUIREMENT,
                "formats/wire.py": "def encode(value):\n    return 'old'\n",
                "other/encode.py": BOUND_BODY,
                "other/__init__.py": REQUIREMENT.replace(
                    "formats.version", "unrelated.version"
                ),
            }
        )
        for path in (CODE, CHECK, INIT):
            (f.root / path).write_text("dirty")

    def setUp(self):
        self.server = ManagedServer(self.fixture.base, self.fixture.cfg, route=True)
        self.addCleanup(self.server.close)

    def seed(self, items, *, leads=(), **options):
        def discover(trial, *args, **kwargs):
            for path, a, b in leads:
                src = trial.q.origin(path, a)
                trial.text_leads.append(Location(path, src.entry.oid, "", a, b))
            for path, a, b, text in items:
                source = trial.q.origin(path, a)
                self.assertEqual(b"\n".join(source.lines[a - 1 : b]).decode(), text)
            return dict(items=items)

        with patch("experimental.navigator.directed.discover", side_effect=discover):
            return self.server.investigate(
                dict(
                    repo="demo",
                    sha=self.fixture.sha,
                    question="What is loaded?",
                    context=[],
                    **options,
                )
            )

    def test_real_owner_without_displacing_members_or_repeating_lines(self):
        original = [row(CODE, 4), row(CODE, 10)]
        self.assertEqual(self.seed(original)["items"], original)
        page = self.seed(original, declarations="python")
        self.assertEqual(page["items"], original + [row(CODE, 1)])
        self.assertEqual(page["gaps"], [])
        s = self.server.sessions[page["session"]]
        self.assertEqual(s.opened_rows, page["items"])
        with_header = original + [row(CODE, 1)]
        self.assertEqual(
            self.seed(with_header, declarations="python")["items"], with_header
        )

    def test_matching_package_requirement_is_source_not_runtime_proof(self):
        seed = [[BOUND, 3, 4, "def emit(value):\n    return encode(value)"]]
        self.assertEqual(self.seed(seed)["items"], seed)
        page = self.seed(seed, declarations="python")
        self.assertEqual(page["items"], seed + [[INIT, 1, 4, REQUIREMENT.rstrip()]])
        self.assertEqual(
            page["items"], self.server.sessions[page["session"]].opened_rows
        )
        self.assertFalse(page.get("links"))
        self.assertEqual(
            self.seed(page["items"], declarations="python")["items"], page["items"]
        )

    def test_visible_constructor_and_field_reveal_only_the_local_binding(self):
        lines = RECEIVER_BODY.splitlines()
        seed = [[RECEIVER, 8, 9, "\n".join(lines[7:9])]]
        self.assertEqual(self.seed(seed)["items"], seed)
        result = self.seed(seed, declarations="python")
        self.assertEqual(
            result["items"], seed + [[RECEIVER, 1, 4, "\n".join(lines[:4])]]
        )
        self.assertNotIn("unrelated", str(result["items"]))
        self.assertEqual(
            self.server.sessions[result["session"]].opened_rows, result["items"]
        )
        for other in (
            [[RECEIVER, 12, 13, "\n".join(lines[11:13])]],
            [[RECEIVER, 9, 9, lines[8]]],
            [[RECEIVER, 8, 8, lines[7]]],
            [[RECEIVER, 16, 18, "\n".join(lines[15:18])]],
            [[RECEIVER, 21, 23, "\n".join(lines[20:23])]],
            [["store/modified.py", *seed[0][1:]]],
            [["store/patched.py", *seed[0][1:]]],
        ):
            self.assertEqual(self.seed(other, declarations="python")["items"], other)

    def test_deferred_initializer_in_same_file_requires_inspection(self):
        lines = RECEIVER_BODY.splitlines()
        owner = [RECEIVER, 1, 5, "\n".join(lines[:5])]
        use = [RECEIVER, 8, 9, "\n".join(lines[7:9])]
        with self.assertRaisesRegex(ValueError, "without a window count"):
            self.seed([use, owner], initial_windows=1, declarations="python")

    def test_deferred_consumer_guard_does_not_open_its_implementation(self):
        first = ["formats/wire.py", 1, 2, "def encode(value):\n    return 'old'"]
        consumer = [BOUND, 1, 7, BOUND_BODY.rstrip()]
        page = self.seed([first, consumer], initial_files=1, declarations="python")
        self.assertEqual(page["items"], [first, [INIT, 1, 4, REQUIREMENT.rstrip()]])
        self.assertEqual(page["deferred"][0][:3], consumer[:3])
        self.assertFalse(page.get("links"))
        self.assertNotIn(BOUND, [item[0] for item in page["items"]])
        follow = self.server.call(
            "inspect",
            dict(session=page["session"], compact=True, refs=[page["deferred"][0][-1]]),
        )
        self.assertFalse(follow["omitted"])
        self.assertEqual(
            self.server.sessions[page["session"]].opened_rows,
            [*page["items"], consumer],
        )
        unrelated = ["other/encode.py", *consumer[1:]]
        other = self.seed([first, unrelated], initial_files=1, declarations="python")
        self.assertEqual(other["items"], [first])

    def test_text_matches_do_not_hide_the_guard_or_open_the_consumer(self):
        impl = ["formats/wire.py", 1, 2, "def encode(value):\n    return 'old'"]
        consumer = [BOUND, 1, 7, BOUND_BODY.rstrip()]
        page = self.seed(
            [impl, consumer],
            initial_files=1,
            declarations="python",
            leads=[(INIT, 1, 1), (BOUND, 1, 7), (CHECK, 1, 2)],
        )
        self.assertEqual(page["items"], [impl, [INIT, 1, 4, REQUIREMENT.rstrip()]])
        self.assertEqual([lead[:3] for lead in page["deferred"]], [consumer[:3]])

    def test_only_an_actual_blank_between_visible_windows_can_join_a_citation(self):
        # Deliberately reverse rank and source order. The checkout is dirty.
        items = [row(CODE, 7), row(CODE, 5)]
        self.assertEqual(self.seed(items)["items"], items)
        page = self.seed(items, declarations="python")
        self.assertEqual(page["items"], [items[0], [CODE, 5, 6, items[1][3] + "\n"]])
        s = self.server.sessions[page["session"]]
        self.assertEqual(s.opened_rows, page["items"])
        self.assertEqual(s.remaining, 16384 - result_size(page))
        view = DecisionView(repo="demo", sha=self.fixture.sha)
        self.assertIn("A6|\n", view.deliver(page))
        self.assertEqual(view.citations(["A5-7"]), [[CODE, 5, 7]])
        with self.assertRaises(ValueError):
            view.citations(["A6"])

        # A missing assertion is never inferred from either side.
        disjoint = self.seed([row(CHECK, 4), row(CHECK, 6)], declarations="python")
        view = DecisionView(repo="demo", sha=self.fixture.sha)
        view.deliver(disjoint)
        with self.assertRaisesRegex(ValueError, "unread"):
            view.citations(["A4-6"])

    def test_separator_requires_spare_room_and_both_visible_neighbors(self):
        items = [row(CODE, 5), row(CODE, 7)]
        first = self.seed(items)
        s = self.server.sessions[first["session"]]
        prior = deepcopy(first)
        _add_declarations(s, prior, result_size(first) + 1)
        self.assertEqual(prior, first)
        only = self.seed(items[:1], declarations="python")
        self.assertEqual(only["items"], items[:1])

    def test_skip_unrelated_package_requirement(self):
        seed = [["other/encode.py", 3, 4, "def emit(value):\n    return encode(value)"]]
        self.assertEqual(self.seed(seed, declarations="python")["items"], seed)

    def test_deferred_package_check_stays_unread(self):
        first = [BOUND, 3, 4, "def emit(value):\n    return encode(value)"]
        check = [INIT, 1, 4, REQUIREMENT.rstrip()]
        page = self.seed([first, check], initial_files=1, declarations="python")
        self.assertEqual(page["items"], [first])
        self.assertEqual(page["deferred"][0][:3], check[:3])
        self.assertEqual(self.server.sessions[page["session"]].opened_rows, [first])

    def test_package_check_cannot_displace_a_followup(self):
        first = [BOUND, 3, 4, "def emit(value):\n    return encode(value)"]
        page = self.seed([first])
        s = self.server.sessions[page["session"]]
        copy = deepcopy(page)
        _add_declarations(s, copy, result_size(page) + 8)
        self.assertEqual(copy, page)

    def test_only_bound_import_preserves_unread_lead_and_reopening_budget(self):
        first = [CHECK, 5, 5, "    assert Run() == 2"]
        tail = [[CODE, 1, len(OWNER.splitlines()), OWNER.rstrip()]]
        page = self.seed(
            [first, *tail],
            initial_files=1,
            declarations="python",
            max_bytes=8192,
            max_calls=2,
        )
        self.assertEqual(page["items"], [first, row(CHECK, 1)])
        sid = page["session"]
        s = self.server.sessions[sid]
        self.assertEqual(s.opened_rows, [first, row(CHECK, 1)])
        self.assertEqual([d[:3] for d in page["deferred"]], [r[:3] for r in tail])
        follow = self.server.call(
            "inspect",
            dict(session=sid, compact=True, refs=[x[-1] for x in page["deferred"]]),
        )
        self.assertFalse(follow["omitted"])
        self.assertEqual(s.opened_rows, [first, row(CHECK, 1), *tail])
        self.assertEqual(s.remaining, 8192 - result_size(page) - result_size(follow))

    def test_skip_shadowed_nested_unrelated_and_unmatched_imports(self):
        for n in (6, 9, 13):
            with self.subTest(n=n):
                items = [row(CHECK, n), row(CODE, 5)]
                self.assertEqual(
                    self.seed(items, declarations="python")["items"], items
                )
        single = [[CHECK, 5, 5, "    assert Run() == 2"]]
        self.assertEqual(self.seed(single, declarations="python")["items"], single)

    def test_src_layout_links_only_unique_import_candidates(self):
        path = "tests/test_driver.py"
        imports = [path, 1, 1, "from engine.driver import Loader as Run"]
        test = [path, 5, 5, TEST.splitlines()[4]]
        source = ["src/engine/driver.py", 1, len(OWNER.splitlines()), OWNER.rstrip()]
        page = self.seed([test, source], initial_files=1, declarations="python")
        self.assertEqual(page["items"], [test, imports])
        self.assertEqual(page["deferred"][0][:3], source[:3])
        self.assertFalse(page.get("links"))
        # A competing root module means stripping src/ would pick a side.
        shadow = ["src/pkg/worker.py", *source[1:]]
        original = row(CHECK, 5)
        ambiguous = self.seed(
            [original, shadow], initial_files=1, declarations="python"
        )
        self.assertEqual(ambiguous["items"], [original])

    def test_no_room_or_previous_read_cannot_change_the_response(self):
        page = self.seed([row(CODE, 4)])
        s = self.server.sessions[page["session"]]
        trial = deepcopy(page)
        _add_declarations(s, trial, result_size(page) + result_size(row(CODE, 1)))
        self.assertEqual(trial, page)
        s.read_spans.append((CODE, 1, 1))
        _add_declarations(s, trial, 8192)
        self.assertEqual(trial, page)

    def test_small_session_preserves_one_line_followup(self):
        items = [[LARGE, 2, 3, "\n".join(LONG_OWNER.splitlines()[1:])]]
        for opts in ({}, {"declarations": "python"}):
            with self.subTest(opts=opts):
                start = self.seed(items, max_bytes=1200, max_calls=2, **opts)
                result = self.server.investigate(
                    dict(
                        session=start["session"],
                        question="Which import?",
                        path=CHECK,
                        start=1,
                        end=1,
                        context=[],
                    )
                )
                self.assertEqual(result["items"], [row(CHECK, 1)])

    def test_no_implicit_expansion_of_explicit_reads(self):
        for option in (
            dict(initial_windows=1),
            dict(path=CODE),
            dict(symbols=["Loader"]),
        ):
            with self.assertRaises(ValueError):
                self.seed([], declarations="python", **option)
        prev = self.seed([row(CODE, 4)])
        with self.assertRaises(ValueError):
            self.server.investigate(
                dict(
                    question="Continue", session=prev["session"], declarations="python"
                )
            )
