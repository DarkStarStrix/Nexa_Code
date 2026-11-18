"""Independent adjudication of inherited fixtures, without changing their tests.

These tests distinguish runnable fixture semantics, source navigation, and proof
publication. Passing a semantic witness does NOT qualify the retrieval engine to
publish a proof. The unresolved positive proof obligations remain in the original
tests; no test is skipped or marked expected-failure here.
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_nexa_code as legacy
from nexa_code import read_evidence
from nexa_code.evidence import read_revision_evidence
from nexa_code.repository import Revision
from nexa_code.service import retrieve


class Captured(Exception):
    pass


class LegacyContractAdjudicationTests(unittest.TestCase):
    # Reuse only fixture setup, never inherit the original test methods.
    setUp = legacy.SnapshotTests.setUp
    git = legacy.SnapshotTests.git
    commit = legacy.SnapshotTests.commit
    index = legacy.SnapshotTests.index
    make_forwarding_fixture = legacy.SnapshotTests.make_forwarding_fixture

    def capture(self, method):
        """Stop the unchanged legacy method at its first read_evidence call."""
        captured = {}

        def stop(config, repo, sha, question, *args, **kwargs):
            captured.update(sha=sha, question=question)
            raise Captured()

        with patch.object(legacy, "read_evidence", stop):
            with self.assertRaises(Captured):
                getattr(legacy.SnapshotTests, method)(self)
        return captured["sha"], captured["question"]

    def run_snapshot(self, sha, script, success=True):
        """Run actual fixture modules in a fresh interpreter, using pinned bytes."""
        with tempfile.TemporaryDirectory() as folder:
            for name in self.git("ls-tree", "-r", "--name-only", sha).splitlines():
                path = Path(folder) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(subprocess.check_output(
                    ["git", "show", f"{sha}:{name}"], cwd=self.repo))
            result = subprocess.run([sys.executable, "-c", script], cwd=folder,
                                    capture_output=True, text=True)
            if success:
                self.assertEqual(result.returncode, 0, result.stderr)
            else:
                self.assertNotEqual(result.returncode, 0)
            return result

    def abstains(self, sha, question):
        result = read_evidence(self.config, "demo", sha, question)
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["excerpts"], [])
        self.assertIsNone(result["link"])
        self.assertNotIn("behavior_proof", result)

    def test_checksum_original_is_unhandled_raise_corrected_fixture_is_runnable(self):
        sha, question = self.capture("test_read_evidence_pins_pair_and_preserves_unresolved_scope")
        failed = self.run_snapshot(sha,
            "from p.test_worker import test_packet_checksum\ntest_packet_checksum()", False)
        self.assertIn("ValueError: missing checksum", failed.stderr)
        self.abstains(sha, question)
        # Repair the test rather than publishing a relationship from a bare call.
        (self.repo / "pp/worker.py").write_text(
            "def validate(packet):\n    raise ValueError('missing checksum')\n")
        (self.repo / "p/test_worker.py").write_text(
            "import unittest\nfrom pp.worker import validate as verify\n"
            "def test_packet_checksum():\n"
            "    with unittest.TestCase().assertRaisesRegex(ValueError, 'missing checksum'):\n"
            "        verify(packet={})\n")
        fixed = self.commit()
        self.index(fixed)
        self.run_snapshot(fixed, "from p.test_worker import test_packet_checksum\ntest_packet_checksum()")

    def test_imported_helper_original_empty_and_continue_do_not_filter(self):
        sha, question = self.capture("test_imported_helper_guard_uses_the_selected_receiver_and_file")
        self.run_snapshot(sha, """
from p.publish import Publisher
class Item:
    calls = 0
    def mark_redirected(self): self.redirected = True
    def is_redirected(self): self.calls += 1; return self.redirected
item = Item()
item.mark_redirected()
assert Publisher().flush() == []
assert item.calls == 0
""")
        self.abstains(sha, question)
        # Supplying the missing item alone is insufficient: continue does not
        # remove it from the original collection returned by the helper.
        original = self.git("show", f"{sha}:p/selection.py")
        namespace = {}
        exec(original.replace("entries = []", "entries = [fixture_item]"), namespace)
        item = type("Item", (), {"is_redirected": lambda self: True})()
        namespace["fixture_item"] = item
        self.assertEqual(namespace["candidates"](), [item])
        (self.repo / "p/selection.py").write_text(
            "def candidates(entries):\n"
            "    return [item for item in entries if not item.is_redirected()]\n")
        (self.repo / "p/publish.py").write_text(
            "from p.selection import candidates\nclass Publisher:\n"
            "    def flush(self, entries):\n        return candidates(entries)\n")
        (self.repo / "p/test_publish.py").write_text('''from p.publish import Publisher
class Item:
    def __init__(self, redirected): self.redirected = redirected
    def is_redirected(self): return self.redirected
def test_publisher_excludes_redirected_entries():
    blocked, allowed = Item(True), Item(False)
    assert Publisher().flush([blocked, allowed]) == [allowed]
''')
        fixed = self.commit()
        self.run_snapshot(fixed,
            "from p.test_publish import test_publisher_excludes_redirected_entries\n"
            "test_publisher_excludes_redirected_entries()")
        # Negative: mutation removes filtering, so the repaired witness fails.
        (self.repo / "p/selection.py").write_text("def candidates(entries):\n    return entries\n")
        mutant = self.commit()
        self.assertIn("AssertionError", self.run_snapshot(mutant,
            "from p.test_publish import test_publisher_excludes_redirected_entries\n"
            "test_publisher_excludes_redirected_entries()", False).stderr)

    def test_named_owner_requires_existing_module_and_actual_launch_path(self):
        sha, question = self.capture("test_named_owner_import_route_cites_mock_check_and_guard")
        result = self.run_snapshot(sha, "from p import entry, mica", False)
        self.assertIn("ImportError", result.stderr)
        self.abstains(sha, "Which test proves a bad Mica option fails before launch?")
        (self.repo / "p/mica.py").write_text("def launch():\n    return 'launched'\n")
        (self.repo / "p/entry.py").write_text(
            "from p import mica\nfrom p.mica_opts import validate\n"
            "def run():\n    validate()\n    return mica.launch()\n")
        (self.repo / "tests/test_mica.py").write_text('''import unittest
from unittest.mock import patch
from p import entry, mica
def test_mica_blocks_bad_option():
    with patch.object(mica, 'launch') as job:
        with unittest.TestCase().assertRaisesRegex(ValueError, 'badkey'):
            entry.run()
        job.assert_not_called()
''')
        fixed = self.commit()
        script = "import runpy\nrunpy.run_path('tests/test_mica.py')['test_mica_blocks_bad_option']()"
        self.run_snapshot(fixed, script)
        (self.repo / "p/entry.py").write_text(
            "from p import mica\nfrom p.mica_opts import validate\n"
            "def run():\n    mica.launch()\n    validate()\n")
        mutant = self.commit()
        self.assertIn("AssertionError", self.run_snapshot(mutant, script, False).stderr)

    def test_state_original_proves_blocking_but_contains_no_error_record(self):
        sha, question = self.capture("test_state_route_requires_one_matching_package_diagnostic")
        self.run_snapshot(sha, """
from p.jobs.worker import run
from p.jobs.types import State
r = run('bad packet')
assert r.state is State.BLOCKED
assert vars(r) == {'state': State.BLOCKED}
""")
        self.abstains(sha, question)
        worker = self.repo / "p/jobs/worker.py"
        worker.write_text(worker.read_text().replace("except ValueError:", "except ValueError as exc:")
            .replace("SimpleNamespace(state=State.BLOCKED)",
                     "SimpleNamespace(state=State.BLOCKED, error=str(exc))"))
        (self.repo / "p/test_packets.py").write_text('''from p.jobs.worker import run
from p.jobs.types import State
def test_invalid_packet_blocks_dependency():
    receipt = run('bad packet')
    assert receipt.state is State.BLOCKED
    assert receipt.error == 'invalid packet signature'
''')
        fixed = self.commit()
        script = "from p.test_packets import test_invalid_packet_blocks_dependency\ntest_invalid_packet_blocks_dependency()"
        self.run_snapshot(fixed, script)
        worker.write_text(worker.read_text().replace("error=str(exc)", "error=''"))
        self.assertIn("AssertionError", self.run_snapshot(self.commit(), script, False).stderr)

    def test_pyo3_original_is_navigation_candidate_not_compiled_conversion_proof(self):
        sha, question = self.capture("test_pyo3_route_returns_local_candidates_and_respects_scope")
        # Original expectation was explicitly unlinked_candidates; do not rewrite
        # its history as a demand for proof. The snippet is not a build fixture.
        paths = self.git("ls-tree", "-r", "--name-only", sha).splitlines()
        self.assertFalse(any(p.endswith("Cargo.toml") for p in paths))
        guard = self.git("show", f"{sha}:native/codec/src/guards.rs")
        self.assertIn("fn validate()", guard)
        self.assertIn("return Err(issue)", guard)
        self.abstains(sha, question)
        scoped = retrieve(self.config, "Show tests for decode invalid frame", sha=sha, scope="p")
        self.assertTrue(scoped["excerpts"])
        self.assertTrue(all(h["path"].startswith("p/") for h in scoped["excerpts"]))
        self.assertFalse(scoped["test_relationship_verified"])

    def test_valid_original_semantics_remain_positive_obligations(self):
        # All are real success witnesses. Unsupported static proof inference is
        # an open recall limit, not grounds to classify these fixtures as unsafe.
        cases = [
            ("test_matching_guard_keeps_both_citations_across_changed_snapshot",
             "from p.worker import load_parcel\ntry: load_parcel(None)\n"
             "except ValueError as e: assert str(e) == 'parcel size changed'\n"
             "else: raise AssertionError('guard did not raise')"),
            ("test_assertion_guard_anchors_survive_worktree_change",
             "from pp.checks import inspect_packet\nassert inspect_packet('demo') == ['repeated packet key demo']"),
            ("test_factory_method_diagnostic_at_pinned_revision",
             "from p.api import build\ntry: build().verify()\n"
             "except ValueError as e: assert str(e) == 'invalid envelope-size'\n"
             "else: raise AssertionError('guard did not raise')"),
            ("test_key_evidence_follows_the_called_receiver_only",
             "from p.test_packets import test_packet_manifest_records\ntest_packet_manifest_records()"),
            ("test_tuple_fixture_through_matched_lazy_export_at_pinned_revision",
             "from p.test_window import test_remaining_packets\ntest_remaining_packets()"),
            ("test_file_effect_follows_same_literal_and_directory",
             "from pathlib import Path\nimport tempfile\nfrom p.writer import save_report\n"
             "with tempfile.TemporaryDirectory() as d:\n save_report(d)\n assert (Path(d) / 'report.json').is_file()"),
        ]
        for method, script in cases:
            with self.subTest(method=method):
                # Separate fixture roots prevent accidental inherited modules.
                self.setUp()
                sha, _ = self.capture(method)
                self.run_snapshot(sha, script)

    def test_forwarding_valid_semantics_and_scope_are_distinct_from_proof(self):
        _, _, sha = self.make_forwarding_fixture()
        for args, message in [("'closed', 2", "closed ledger"), ("'open', 0", "quota exhausted")]:
            self.run_snapshot(sha, "from p.worker import submit\n"
                f"try: submit({args})\n"
                f"except ValueError as e: assert str(e) == {message!r}\n"
                "else: raise AssertionError('guard did not raise')")
        result = retrieve(self.config, "Show implementation of submit", sha=sha, scope="p")
        self.assertTrue(result["excerpts"])
        self.assertTrue(all(h["path"].startswith("p/") for h in result["excerpts"]))
        self.assertFalse(result["test_relationship_verified"])

    def test_matching_guard_navigation_preserves_snapshot_without_automatic_pair(self):
        sha, question = self.capture("test_matching_guard_keeps_both_citations_across_changed_snapshot")
        (self.repo / "p/worker.py").write_text("def load_parcel(parcel):\n    return 'changed'\n")
        newer = self.commit()
        result = retrieve(self.config, question, sha=sha, scope="p")
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual(result["sha"], sha)
        self.assertNotEqual(sha, newer)
        self.assertTrue(result["excerpts"])
        self.assertTrue(any("raise ValueError('parcel size changed')" in h["text"]
                            for h in result["excerpts"]))
        self.assertTrue(all(h["role"] == "implementation" for h in result["excerpts"]))
        self.assertFalse(result["test_relationship_verified"])
        self.assertIsNone(result["link"])
        for hit in result["excerpts"]:
            raw = subprocess.check_output(["git", "show", f"{sha}:{hit['path']}"], cwd=self.repo)
            lines = raw.splitlines(keepends=True)[hit["start_line"]-1:hit["end_line"]]
            # Source navigation may omit the final line terminator.
            self.assertEqual(hit["text"].encode(hit["encoding"]).rstrip(b"\r\n"),
                             b"".join(lines).rstrip(b"\r\n"))

    def test_corruption_must_be_tested_on_a_published_path(self):
        # Unlike the old unsupported relationship, this path actually reads a
        # source blob. The negative therefore challenges the integrity boundary.
        self.index(self.first)
        original = Revision.git
        blob = self.git("rev-parse", f"{self.first}:p/worker.py")
        def corrupt(revision, *args):
            if args == ("cat-file", "blob", blob):
                return b"tampered"
            return original(revision, *args)

        with patch.object(Revision, "git", corrupt):
            with self.assertRaisesRegex(ValueError, "Invalid Git source blob"):
                retrieve(self.config, "Show implementation of Broker.release", sha=self.first, scope="p")

    def test_encoded_whole_line_budget_independent_of_literal_discovery(self):
        # Force only the ranking boundary. Blob identity, excerpt construction,
        # serialization and budget enforcement use the real implementation.
        path = self.repo / "long/marker.txt"
        path.parent.mkdir()
        path.write_text("budgetmarker " + "é" * 3000 + "\n")
        sha = self.commit()
        self.index(sha)
        blob = self.git("rev-parse", f"{sha}:long/marker.txt")
        ranking = dict(matches=[dict(path="long/marker.txt", blob=blob,
                       start_line=1, end_line=1)], parser_failures=[])
        with patch("nexa_code.evidence.rank_revision", return_value=ranking):
            for cap, status in [(1024, "budget_exceeded"), (32768, "unlinked_candidates")]:
                result = read_revision_evidence(Revision(self.config, "demo", sha),
                                                "budgetmarker", "long", cap)
                self.assertEqual(result["status"], status)
                self.assertLessEqual(len(json.dumps(result, separators=(",", ":")).encode()), cap)
                self.assertEqual(result["excerpts"] if cap == 1024 else result["excerpts"][0]["text"],
                                 [] if cap == 1024 else path.read_text())


if __name__ == "__main__":
    unittest.main()
