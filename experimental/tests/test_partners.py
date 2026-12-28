"""Exercise supplemental reads against a scoped, committed catalog."""

import unittest

from nexa_code.evidence import result_size
from experimental.tests import test_connect


class Partners(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo

    def fixture(self, module="east.flags", **additional):
        self.setup_repo(
            **{
                "east/tests/test_packet.py": f"""from {module} import RESTORE_AVAILABLE

from east.checks import validate
@pytest.mark.parametrize("threshold", [32, 33])
def test_packet_restore_threshold(threshold):
    assert RESTORE_AVAILABLE
    assert validate(threshold)
""",
                "east/packet.py": """def packet_restore(value):
    return value

def restore_threshold(value):
    return value > 32
""",
                "east/flags.py": "RESTORE_AVAILABLE = True\n",
                **additional,
            }
        )

    def page(self, **opts):
        d = self.server.call(
            "discover",
            dict(
                repo="demo",
                workspace=str(self.root),
                question="Which test checks the packet restore threshold of 32?",
                scope="east",
                compact=True,
                limit=8,
                budget=2800,
                max_bytes=16384,
            )
            | opts,
        )
        refs = [r[1] for r in d["items"]]
        self.assertGreaterEqual(len(refs), 3)
        self.assertEqual(d["items"][0][0], "east/tests/test_packet.py")
        return dict(session=d["session"], refs=refs, compact=True, budget=4096)

    def inputs(self, result):
        return [
            x["text"]
            for x in result.get("expansion", {}).get("items", [])
            if x["match"] == "test_input"
        ]

    def test_scoped_committed_inputs_and_byte_limit(self):
        self.fixture()
        (self.root / "east/flags.py").write_text("RESTORE_AVAILABLE = False\n")
        args = self.page()
        original = self.server.call("inspect", args)
        result = self.server.call("inspect", args | dict(expand="flow"))
        self.assertEqual(original["items"], result["items"])
        self.assertEqual(
            self.inputs(result),
            [
                '@pytest.mark.parametrize("threshold", [32, 33])',
                "RESTORE_AVAILABLE = True",
            ],
        )
        self.assertEqual(result["expansion"]["coverage"], "lexical_candidates_only")
        cap = result_size(original) + 200
        tight = self.server.call(
            "inspect", self.page() | dict(expand="flow", budget=cap)
        )
        self.assertLessEqual(result_size(tight), cap)
        self.assertEqual(tight["items"], original["items"])
        self.assertFalse(self.inputs(tight))

    def test_import_outside_scope(self):
        self.fixture("west.flags", **{"west/flags.py": "RESTORE_AVAILABLE = False\n"})
        result = self.server.call("inspect", self.page() | dict(expand="flow"))
        self.assertEqual(len(self.inputs(result)), 1)
        self.assertNotIn("west/", str(result))

    def test_ambiguous_root_and_src_import(self):
        self.fixture(**{"src/east/flags.py": "RESTORE_AVAILABLE = False\n"})
        result = self.server.call("inspect", self.page(scope="") | dict(expand="flow"))
        self.assertEqual(
            self.inputs(result), ['@pytest.mark.parametrize("threshold", [32, 33])']
        )

    def test_diagnostic_finds_implementation_and_rejects_ties(self):
        from experimental.navigator.assertion_links import _observations

        self.fixture(
            **{
                "east/checks.py": """def validate(value):
    raise ValueError("packet threshold exceeded")

def first(value):
    raise ValueError("restore threshold invalid")

def second(value):
    raise ValueError("restore threshold invalid")
"""
            }
        )
        request = self.page()
        session = self.server.sessions[request["session"]]
        loc = session._dereference(request["refs"][0])
        src = session._read(loc)

        def observed(message):
            return [
                (node.name, n)
                for node, n in _observations(
                    session,
                    loc,
                    src,
                    f'from east.checks import validate\nwith raises(ValueError, match="{message}"): pass',
                    {"packet", "threshold", "restore"},
                )
            ]

        self.assertEqual(observed("packet threshold exceeded"), [("validate", 2)])
        self.assertFalse(observed("restore threshold invalid"))
        self.assertFalse(observed("unrelated error"))
