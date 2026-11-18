import sqlite3
import subprocess
import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import patch

from lab_memory_mcp.config import LabMemoryConfig, RegistrySource
from lab_memory_mcp.mcp_server import McpServer
from nexa_code import build_index, find_symbol, read_code, read_evidence, retrieve_context, search_code


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "core.hooksPath", str(self.root / "no-hooks"))
        self.config = LabMemoryConfig(
            db_path=self.root / "doc.sqlite",
            sources=[RegistrySource("demo", self.repo, kind="repository")],
        )
        self.body = (
            "class Broker:\n    def release(self):\n        return 'tokenneedle'\n"
        )
        for project in ("p", "pp"):
            directory = self.repo / project
            directory.mkdir()
            (directory / "worker.py").write_text(self.body)
        (self.repo / "p" / "test_worker.py").write_text(
            "from .worker import Broker\nassert Broker().release()\n"
        )
        (self.repo / "pp" / "malformed.py").write_text("def broken(:\n")
        (self.repo / "p" / "bad.bin").write_bytes(b"\0secret")
        (self.repo / ".env.local").write_text("private")
        self.first = self.commit()

    def git(self, *args):
        return (
            subprocess.check_output(
                [
                    "git",
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=t@invalid",
                    "-c",
                    "commit.gpgSign=false",
                    *args,
                ],
                cwd=self.repo,
            )
            .decode()
            .strip()
        )

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def index(self, sha):
        return build_index(self.config, "demo", sha)

    def test_matching_guard_keeps_both_citations_across_changed_snapshot(self):
        worker = self.repo / "p" / "worker.py"
        test = self.repo / "p" / "test_worker.py"
        for message in ("parcel size changed", "parcel digest changed"):
            worker.write_text(
                "def load_parcel(parcel):\n"
                "    if not parcel:\n"
                f"        raise ValueError('{message}')\n"
            )
            test.write_text(
                "import pytest\nfrom p.worker import load_parcel\n"
                "def test_changed_parcel():\n"
                f"    with pytest.raises(ValueError, match='{message}'):\n"
                "        load_parcel(None)\n"
            )
            sha = self.commit()
            self.index(sha)
            result = read_evidence(self.config, "demo", sha, f"Where does the parcel loader reject {message}?")
            excerpts = result["excerpts"]
            self.assertEqual([h["path"] for h in excerpts], ["p/test_worker.py", "p/worker.py"])
            self.assertTrue(all(message in h["text"] for h in excerpts))
            self.assertTrue(result["link"]["diagnostic_match"])

    def test_pyo3_route_returns_local_candidates_and_respects_scope(self):
        native = self.repo / "native" / "codec" / "src"
        native.mkdir(parents=True)
        (native / "lib.rs").write_text(
            'mod guards;\n#[pymodule]\nfn codec(m: &PyModule) {\n'
            '    m.add_function(wrap_pyfunction!(decode, m)?)?;\n}\n'
            '#[pyfunction]\nfn decode() {\n    guards::validate();\n}\n'
        )
        (native / "guards.rs").write_text(
            'pub fn validate() {\n    let issue = "invalid frame";\n'
            '    if broken { return Err(issue); }\n}\n'
        )
        test = self.repo / "p" / "test_codec.py"
        test.write_text(
            'import pytest\ncodec = pytest.importorskip("codec")\n'
            'def test_decode_invalid_frame():\n'
            '    with pytest.raises(ValueError, match="invalid frame"):\n'
            '        codec.decode()\n'
        )
        sha = self.commit()
        self.index(sha)
        ask = "Which native Rust frame guard rejects an invalid frame and which Python wrapper test calls decode?"
        result = read_evidence(self.config, "demo", sha, ask)
        self.assertEqual(result["status"], "unlinked_candidates")
        self.assertEqual([h["path"] for h in result["excerpts"]], ["p/test_codec.py", "native/codec/src/guards.rs"])
        self.assertIn("return Err", result["excerpts"][1]["text"])
        scoped = read_evidence(self.config, "demo", sha, ask, scope="p")
        self.assertTrue(all(h["path"].startswith("p/") for h in scoped["excerpts"]))

        # A second crate can expose the same Python module name.
        duplicate = self.repo / "another" / "src"
        duplicate.mkdir(parents=True)
        (duplicate / "lib.rs").write_bytes((native / "lib.rs").read_bytes())
        second_sha = self.commit()
        self.index(second_sha)
        ambiguous = read_evidence(self.config, "demo", second_sha, ask)
        self.assertNotIn("PyO3 registration", ambiguous.get("reason", ""))

    def test_named_owner_import_route_cites_mock_check_and_guard(self):
        tests = self.repo / "tests"
        tests.mkdir()
        (tests / "test_mica.py").write_text(
            'import pytest\nfrom unittest.mock import patch\nfrom p import entry, mica\n'
            'def test_mica_blocks_bad_option():\n    with patch.object(mica,"launch") as job:\n'
            '        with pytest.raises(ValueError,match="badkey"):\n            entry.run()\n'
            '        job.assert_not_called()\n'
        )
        (self.repo / "p/entry.py").write_text(
            'def run():\n    from p.mica_opts import validate\n    validate()\n'
        )
        (self.repo / "p/mica_opts.py").write_text(
            'def validate():\n    raise ValueError("Mica option badkey")\n'
        )
        docs = self.repo / "docs"
        docs.mkdir()
        (docs / "guide.md").write_text("# Mica configuration\nInvalid Mica option badkey fails before launch.\n")
        sha = self.commit()
        self.index(sha)
        ask = "Where does a bad Mica option fail before launching the workload?"
        result = read_evidence(self.config, "demo", sha, ask)
        self.assertEqual(result["status"], "unlinked_candidates")
        self.assertEqual([h["path"] for h in result["excerpts"]], ["tests/test_mica.py", "p/mica_opts.py"])
        self.assertIn("assert_not_called",result["excerpts"][0]["text"])
        self.assertIn("raise ValueError",result["excerpts"][1]["text"])

        from nexa_code.workflow import evidence_workflow
        doc_ask = "Which documentation describes a bad Mica option before launch, and where does the test verify it?"
        enriched = evidence_workflow(self.config,"demo",sha,doc_ask)
        self.assertEqual([h["path"] for h in enriched["excerpts"][:2]], [h["path"] for h in result["excerpts"]])
        self.assertEqual(enriched["excerpts"][-1]["role"], "documentation")
        self.assertIn("Invalid Mica option",enriched["excerpts"][-1]["text"])
        scoped = evidence_workflow(self.config,"demo",sha,doc_ask,scope="p")
        self.assertTrue(all(h["path"].startswith("p/") for h in scoped["excerpts"]))

    def test_imported_helper_guard_uses_the_selected_receiver_and_file(self):
        (self.repo / "p/publish.py").write_text(
            'from p.selection import candidates\nclass Publisher:\n'
            '    def flush(self):\n        return candidates()\n'
        )
        (self.repo / "p/selection.py").write_text(
            'def candidates():\n    entries = []\n    for item in entries:\n'
            '        if item.is_redirected():\n            continue\n'
            '    return entries\n'
        )
        (self.repo / "p/test_publish.py").write_text(
            'from p.publish import Publisher\n'
            'def test_publisher_excludes_redirected_entries(item):\n'
            '    item.mark_redirected()\n    publisher = Publisher()\n'
            '    entries = publisher.flush()\n    assert entries == []\n'
        )
        sha = self.commit()
        self.index(sha)
        result = read_evidence(self.config,"demo",sha,
                "Where does the publisher exclude redirected entries, and which test checks the entries?")
        self.assertEqual(result["status"], "unlinked_candidates")
        self.assertEqual([h["path"] for h in result["excerpts"]],
                         ["p/test_publish.py","p/selection.py"])
        self.assertIn("if item.is_redirected()", result["excerpts"][1]["text"])

    def test_state_route_requires_one_matching_package_diagnostic(self):
        pkg = self.repo / "p" / "jobs"
        pkg.mkdir()
        test_path = self.repo / "p" / "test_packets.py"
        test_path.write_text(
            'from p.jobs.worker import run\nfrom p.jobs.types import State\n'
            'def test_invalid_packet_blocks_dependency():\n'
            '    receipt = run("bad packet")\n'
            '    assert receipt.state is State.BLOCKED\n'
        )
        body = 'def reject(packet):\n    if packet == "bad packet":\n        raise ValueError("invalid packet signature")\n'
        (pkg / "types.py").write_text("from enum import Enum\nclass State(Enum):\n    BLOCKED = 'blocked'\n")
        (pkg / "worker.py").write_text(
            "from types import SimpleNamespace\nfrom p.jobs.reader import reject\nfrom p.jobs.types import State\n"
            "def run(packet):\n    try:\n        reject(packet)\n    except ValueError:\n"
            "        return SimpleNamespace(state=State.BLOCKED)\n"
        )
        (pkg / "reader.py").write_text(body)
        (pkg / "example.py").write_text('EXAMPLE = """\nraise ValueError("invalid packet signature")\n"""\n')
        sha = self.commit()
        self.index(sha)
        question = "Which test shows a dependent task is blocked when its packet signature is invalid, and where is the error recorded?"
        result = read_evidence(self.config, "demo", sha, question)
        self.assertIn("state assertion",result.get("reason",""))
        self.assertEqual([h["path"] for h in result["excerpts"]], ["p/test_packets.py", "p/jobs/reader.py"])
        (pkg / "alternative.py").write_text(body)
        sha = self.commit()
        self.index(sha)
        result = read_evidence(self.config, "demo", sha, question)
        self.assertNotIn("state assertion",result.get("reason",""))

    def test_snapshot_reports_database_access_failure_without_hiding_cause(self):
        self.index(self.first)
        error = sqlite3.OperationalError("unable to open database file")
        with patch("nexa_code.retrieval.sqlite3.connect", side_effect=error):
            with self.assertRaisesRegex(sqlite3.OperationalError, "code index.*unable to open database file") as caught:
                find_symbol(self.config, "demo", self.first, "Broker")
        self.assertIs(caught.exception.__cause__, error)
        self.assertIn(str(self.config.db_path.parent / "nexa-code-index" / "v1.sqlite"), str(caught.exception))

    def test_index_override_build_and_query_keeps_existing_snapshot(self):
        self.index(self.first)
        original = self.config.db_path.parent / "nexa-code-index" / "v1.sqlite"
        override = self.root / "writable" / "code.sqlite"
        with patch.dict("os.environ", {"NEXA_CODE_INDEX_PATH": str(override)}):
            summary = self.index(self.first)
            self.assertEqual(summary["sha"], self.first)
            self.assertTrue(find_symbol(self.config, "demo", self.first, "Broker")["matches"])
        self.assertTrue(original.exists())
        self.assertTrue(find_symbol(self.config, "demo", self.first, "Broker")["matches"])

    def test_index_counts_membership_rename_edit_delete(self):
        summary = self.index(self.first)
        self.assertEqual(summary["reused_entries"], 1)
        self.assertEqual(summary["excluded_entries"], 2)
        self.assertEqual(summary["parse_failures"][0]["path"], "pp/malformed.py")
        with patch(
            "nexa_code.index.extract", side_effect=AssertionError("unexpected parse")
        ):
            self.assertEqual(self.index(self.first)["extracted_blobs"], 0)
            self.git("mv", "p/worker.py", "p/renamed.py")
            renamed = self.commit()
            self.assertEqual(self.index(renamed)["extracted_blobs"], 0)
        hits = find_symbol(self.config, "demo", renamed, "release")["matches"]
        self.assertEqual(
            {h["qualified_name"] for h in hits},
            {"p.renamed.Broker.release", "pp.worker.Broker.release"},
        )
        self.assertEqual(
            find_symbol(self.config, "demo", renamed, "p.worker.Broker.release")[
                "matches"
            ],
            [],
        )
        (self.repo / "p" / "renamed.py").write_text("def changed(): pass\n")
        edited = self.commit()
        self.assertEqual(self.index(edited)["extracted_blobs"], 1)
        (self.repo / "p" / "renamed.py").unlink()
        deleted = self.commit()
        self.assertEqual(self.index(deleted)["extracted_blobs"], 0)
        self.assertEqual(
            find_symbol(self.config, "demo", deleted, "changed", scope="p")["matches"],
            [],
        )
        self.assertEqual(
            find_symbol(self.config, "demo", self.first, "p.worker.Broker.release")[
                "matches"
            ][0]["start_line"],
            2,
        )
        self.assertFalse(self.config.db_path.exists())

    def test_incremental_matches_clean_rebuild(self):
        root = self.repo / "p"
        (root / "extra.txt").write_bytes(b"binary\0")
        start = self.commit()
        self.assertEqual(self.index(start)["update_mode"], "full")
        for action, changed, parsed in (("edit", 1, 1), ("rename", 2, 0), ("delete", 2, 0)):
            with self.subTest(action=action):
                if action == "edit":
                    (root / "worker.py").write_text("def lookup():\n    return 'unique_literal'\n")
                elif action == "rename":
                    self.git("mv", "p/worker.py", "p/renamed.py")
                else:
                    (root / "renamed.py").unlink()
                    (root / "extra.txt").unlink()
                sha = self.commit()
                with patch("nexa_code.repository.Revision.entries", side_effect=AssertionError("full tree walk")):
                    receipt = self.index(sha)
                self.assertEqual((receipt["update_mode"], receipt["base_sha"]), ("incremental", start))
                self.assertEqual((receipt["changed_paths"], receipt["extracted_blobs"]), (changed, parsed))
                query = "Where does lookup return unique_literal?"
                updated = read_evidence(self.config, "demo", sha, query, scope="p")
                with patch.dict("os.environ", {"NEXA_CODE_INDEX_PATH": str(self.root / f"{action}.sqlite")}):
                    clean = self.index(sha)
                    rebuilt = read_evidence(self.config, "demo", sha, query, scope="p")
                for field in ("indexed_files", "excluded_entries", "parse_failures"):
                    self.assertEqual(receipt[field], clean[field])
                self.assertEqual(updated["excerpts"], rebuilt["excerpts"])
                self.assertEqual(updated["status"], rebuilt["status"])
                self.assertEqual(bool(updated["excerpts"]), action != "delete")
                start = sha

    def test_interruption_rolls_back_the_snapshot(self):
        self.index(self.first)
        (self.repo / "p" / "worker.py").write_text("class Replacement: pass\n")
        second = self.commit()
        with patch(
            "nexa_code.index.cache_variant", side_effect=RuntimeError("interrupt")
        ):
            with self.assertRaisesRegex(RuntimeError, "interrupt"):
                self.index(second)
        with self.assertRaisesRegex(ValueError, "nexa-code index demo"):
            find_symbol(self.config, "demo", second, "Broker")
        self.assertTrue(
            find_symbol(self.config, "demo", self.first, "Broker")["matches"]
        )
        self.assertEqual(self.index(second)["extracted_blobs"], 1)

    def test_scoped_retrieval_and_read_at_old_revision(self):
        self.index(self.first)
        (self.repo / "p" / "worker.py").write_text("uncommitted\n")
        line = search_code(self.config, "demo", self.first, "tokenneedle")["matches"][
            0
        ]["line"]
        read = read_code(
            self.config, "demo", self.first, "p/worker.py", line, 10, scope="p"
        )
        self.assertEqual(read["text"], "        return 'tokenneedle'\n")
        self.assertEqual(read["end_line"], line)
        self.assertEqual(
            read["blob"], self.git("rev-parse", self.first + ":p/worker.py")
        )
        for path in ["pp/worker.py", "p/bad.bin", ".env.local", "../worker.py"]:
            with self.assertRaises(ValueError):
                read_code(self.config, "demo", self.first, path, scope="p")
        scoped = retrieve_context(
            self.config, "demo", self.first, "Broker", scope="p", limit=100
        )
        self.assertTrue(scoped["matches"])
        self.assertTrue(all(m["path"].startswith("p/") for m in scoped["matches"]))
        self.assertEqual(scoped["parser_failures"], [])
        self.assertTrue(
            any(
                m.get("candidate_module_paths") == ["p/worker.py"]
                and "test" in m["evidence"]
                for m in scoped["matches"]
            )
        )
        self.assertEqual(
            retrieve_context(self.config, "demo", self.first, "unfindableterm")[
                "matches"
            ],
            [],
        )
        for name in ["demo", "other"]:
            cfg = LabMemoryConfig(
                db_path=self.config.db_path,
                sources=[RegistrySource(name, self.repo, kind="repository")],
                ignore_dirs={"p"},
            )
            with self.assertRaisesRegex(ValueError, "No index"):
                find_symbol(cfg, name, self.first, "Broker")

    def test_renamed_import_is_resolved_in_each_snapshot(self):
        self.index(self.first)
        self.git("mv", "p/worker.py", "p/renamed.py")
        moved = self.commit()
        self.index(moved)
        for sha, expected in [(self.first, ["p/worker.py"]), (moved, [])]:
            hits = retrieve_context(
                self.config, "demo", sha, "worker", scope="p", limit=100
            )["matches"]
            imports = [
                r for r in hits if r.get("evidence", "").startswith("parsed import")
            ]
            self.assertEqual(imports[0]["candidate_module_paths"], expected)

    def test_import_evidence_uses_the_individual_statement(self):
        (self.repo / "p" / "helper.py").write_text("flag = True\n")
        (self.repo / "p" / "test_worker.py").write_text(
            "title = 'μ'; from .helper import flag; from .worker import Broker\n"
        )
        sha = self.commit()
        self.index(sha)
        hits = retrieve_context(
            self.config, "demo", sha, "Broker", scope="p", limit=100
        )["matches"]
        imports = [h for h in hits if h.get("candidate_module_paths")]
        self.assertEqual(imports[0]["preview"], "from .worker import Broker")
        self.assertEqual(imports[0]["candidate_module_paths"], ["p/worker.py"])

    def test_literal_filename_and_lossless_excerpt(self):
        path = "p/:[wild]*.txt"
        (self.repo / path).write_bytes(b"ascii\n\xff token\n")
        sha = self.commit()
        result = read_code(self.config, "demo", sha, path, 2, 2)
        self.assertEqual(result["text"].encode(result["encoding"]), b"\xff token\n")
        with self.assertRaises(ValueError):
            read_code(self.config, "demo", sha, "p/*.txt")
        with self.assertRaises(ValueError):
            read_code(self.config, "demo", sha, path, 3, 4)

    def test_ranked_body_and_related_test_citations(self):
        worker = self.repo / "p" / "worker.py"
        worker.write_text(
            'class Buffer:\n    def flush(self, pages):\n        """Write dirty pages.\n'
            + "        Details.\n" * 25
            + '        """\n        persist(dirty_pages=pages)\n'
        )
        (self.repo / "p" / "test_worker.py").write_text(
            "def test_pages():\n    buffer.flush(pages)\n    assert durable(pages)\n"
        )
        sha = self.commit()
        self.index(sha)

        def lookup(query):
            return retrieve_context(self.config, "demo", sha, query, "p", 4)["matches"]

        hits = lookup("How are dirty pages persisted?")
        self.assertTrue(
            any(h["path"] == "p/worker.py" and h["start_line"] == 30 for h in hits)
        )
        hits = lookup("Where can a buffer flush pages?")
        self.assertTrue(
            any(
                h["path"] == "p/test_worker.py" and "textual call" in h["evidence"]
                for h in hits
            )
        )
        self.assertEqual(hits, lookup("Where can a buffer flush pages?"))

    def test_static_pair_follows_alias_and_reexport_at_revision(self):
        (self.repo / "p" / "__init__.py").write_text("from .worker import validate\n")
        worker = self.repo / "p" / "worker.py"
        worker.write_text(
            "def validate(packet):\n    if not packet:\n        raise ValueError('missing checksum')\n"
        )
        test = self.repo / "p" / "test_worker.py"
        test.write_text(
            "from p import validate as verify\n\ndef test_packet_checksum():\n    verify(packet={})\n"
        )
        sha = self.commit()
        self.index(sha)

        def search(sha, scope="p"):
            return retrieve_context(
                self.config,
                "demo",
                sha,
                "Where does packet validation check the missing checksum?",
                scope=scope,
            )["matches"]

        first, second = search(sha)[:2]
        self.assertEqual(
            [first["path"], second["path"]], ["p/test_worker.py", "p/worker.py"]
        )
        self.assertEqual(first["static_test_call"], second["static_test_call"])
        self.assertEqual(second["static_test_call"]["definition_line"], 1)
        self.assertEqual(second["static_test_call"]["call_line"], 4)
        test.write_text(
            test.read_text().replace(
                "test_packet_checksum()", "test_packet_checksum(verify)"
            )
        )
        later = self.commit()
        self.index(later)
        self.assertFalse(any("static_test_call" in h for h in search(later)))
        self.assertEqual(search(sha)[1], second)

    def test_pair_neither_crosses_scope_nor_follows_a_rebound_target(self):
        test = self.repo / "p" / "test_worker.py"
        test.write_text(
            "from pp.other import validate\n\ndef test_packet_checksum():\n    validate(packet={})\n"
        )
        (self.repo / "pp" / "other.py").write_text(
            "def validate(packet):\n    raise ValueError('missing checksum')\n"
        )
        sha = self.commit()
        self.index(sha)
        q = "Which test checks the missing packet checksum?"

        def paired(rev, scope=""):
            return any(
                "static_test_call" in h
                for h in retrieve_context(self.config, "demo", rev, q, scope)["matches"]
            )

        self.assertTrue(paired(sha))
        self.assertFalse(paired(sha, "p"))
        other = self.repo / "pp" / "other.py"
        other.write_text(other.read_text() + "validate = replacement\n")
        rev = self.commit()
        self.index(rev)
        self.assertFalse(paired(rev))

    def test_conversion_requires_executable_evidence_in_the_requested_direction(self):
        worker = self.repo / "p" / "worker.py"
        worker.write_text(
            'def handle(value):\n    """Convert bars to kelvins."""\n    return kelvin_to_bar(value)\n'
        )
        sha = self.commit()
        self.index(sha)
        q = "Where does the adapter convert bar to kelvins?"

        def search(rev, question):
            return retrieve_context(self.config, "demo", rev, question, "p")

        for question in [
            q,
            "Where does bar get automatically converted to kelvins instead of rejected?",
        ]:
            r = search(sha, question)
            self.assertEqual((r["matches"], r["status"]), ([], "insufficient_evidence"))
        worker.write_text(
            worker.read_text().replace(
                "return kelvin_to_bar(value)", "return convert(value, 'bar', 'kelvin')"
            )
        )
        rev = self.commit()
        self.index(rev)
        self.assertEqual(search(rev, q)["matches"][0]["start_line"], 3)
        self.assertEqual(search(sha, q)["matches"], [])

    def test_automatic_action_requires_a_matching_code_call(self):
        path = self.repo / "p" / "worker.py"
        path.write_text(
            "def process(mask):\n    raise ValueError('cannot repair masks')\n"
        )
        sha = self.commit()
        self.index(sha)
        query = "Where does the worker silently repair masks?"

        def search(rev):
            return retrieve_context(self.config, "demo", rev, query, "p")

        self.assertEqual(search(sha)["status"], "insufficient_evidence")
        path.write_text("def process(mask):\n    return repair_mask(mask)\n")
        sha = self.commit()
        self.index(sha)
        self.assertEqual(search(sha)["matches"][0]["start_line"], 2)

    def test_raising_handler_anchors_failure_even_without_an_error_message(self):
        import ast
        from nexa_code.pairing import expected_errors, implementation_anchor

        code = (
            "def dispatch():\n"
            "    try:\n"
            "        submit_packet(packet, timeout=30)\n"
            "    except LookupError:\n"
            "        record_missing_packet()\n"
            "        raise\n"
            "    except (OSError, TimeoutError):\n"
            "        set_failed()\n"
            "        raise\n"
        )
        test = ast.parse(
            "def test_packet():\n    with pytest.raises((TimeoutError, RuntimeError)):\n        dispatch()"
        ).body[0]
        call = test.body[0].body[0].value
        resolved = (
            Path("worker.py"),
            "blob",
            code.splitlines(),
            ast.parse(code).body[0],
        )
        row, _ = implementation_anchor(
            resolved, {"packet", "submit"}, {"packet"}, expected_errors(test, call)
        )
        self.assertIn(row[4], range(7, 10))

    def test_common_term_fallback_and_scope_before_limit(self):
        for i in range(55):
            (self.repo / "pp" / f"distractor_{i}.py").write_text(
                f"packet = 'worker protocol {i}'\n"
            )
        (self.repo / "p" / "needle.py").write_text("packet = 'worker'\n")
        sha = self.commit()
        self.index(sha)
        for scope in ["", "p"]:
            hits = retrieve_context(
                self.config, "demo", sha, "worker packet zebra", scope, limit=100
            )["matches"]
            self.assertTrue(any(h["path"] == "p/needle.py" for h in hits))
            if scope:
                self.assertTrue(all(h["path"].startswith("p/") for h in hits))

    def test_scoped_postings_preserve_rank_after_incremental_update(self):
        from nexa_code.retrieval import ranked_candidates, snapshot

        (self.repo / "p-old").mkdir()
        (self.repo / "p-old" / "other.py").write_text("needle = 'needle'\n")
        (self.repo / "p" / "first.py").write_text("needle = 'first'\n")
        (self.repo / "p" / "second.py").write_text("needle = 'old'\n")
        (self.repo / "zz_noise.txt").write_text("needle\n" * 1024)
        base = self.commit()
        self.index(base)
        (self.repo / "p" / "second.py").write_text("needle = 'new'\n")
        sha = self.commit()
        self.assertEqual(self.index(sha)["update_mode"], "incremental")
        for revision in (base, sha):
            with snapshot(self.config, "demo", revision, "", 100) as (db, params, _):
                all_hits = ranked_candidates(db, params, '"needle"', 200, "text", with_rank=True)
            with snapshot(self.config, "demo", revision, "p", 100) as (db, params, _):
                scoped = ranked_candidates(db, params, '"needle"', 100, "text", with_rank=True)
            self.assertEqual(scoped, [hit for hit in all_hits if hit[0].startswith(b"p/")])
            self.assertEqual({hit[0] for hit in scoped}, {b"p/first.py", b"p/second.py"})
            self.assertEqual(any("'new'" in hit[6] for hit in scoped), revision == sha)

    def test_scoped_missing_action_skips_ranking_and_preserves_abstention(self):
        self.index(self.first)
        question = "Where does Broker automatically wrap a packet?"
        with patch("nexa_code.retrieval.ranked_candidates", side_effect=AssertionError("unexpected FTS")):
            result = read_evidence(self.config, "demo", self.first, question, scope="p")
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["excerpts"], [])

    def test_file_effect_follows_same_literal_and_directory(self):
        (self.repo / "p" / "writer.py").write_text(
            "from pathlib import Path\nimport json\n"
            "def save_report(root):\n    root = Path(root)\n"
            "    with (root / 'report.json').open('w') as out:\n"
            "        json.dump({}, out)\n"
        )
        tests = self.repo / "tests"
        tests.mkdir()
        test = tests / "test_writer.py"
        test.write_text("from p.writer import save_report\ndef test_saves_report(tmp_path):\n"
                        "    save_report(tmp_path)\n    assert (tmp_path / 'report.json').is_file()\n")
        q = "Where does saving create the report and which test checks the report file exists?"
        sha = self.commit()
        self.index(sha)
        result = read_evidence(self.config, "demo", sha, q)
        self.assertIn("filename used", result["reason"])
        self.assertEqual([(r["path"], r["anchor_line"]) for r in result["excerpts"]],
                         [("tests/test_writer.py", 4), ("p/writer.py", 5)])
        test.write_text(test.read_text().replace("save_report(tmp_path)", "save_report(tmp_path / 'other')"))
        sha = self.commit()
        self.index(sha)
        result = read_evidence(self.config, "demo", sha, q)
        self.assertNotIn("filename used", result["reason"])

    def test_shortlist_uses_the_same_inflected_terms_as_full_text_search(self):
        from nexa_code.retrieval import selective_match, snapshot

        (self.repo / "p" / "noise.txt").write_text("records\n" * 280)
        sha = self.commit()
        self.index(sha)
        with snapshot(self.config, "demo", sha, "", 8) as (db, _, _):
            for spelling in ("record", "recording", "recorded"):
                words = [spelling, "beacon", "lighthouse"]
                expression = " OR ".join(f'"{word}"' for word in words)
                self.assertEqual(
                    selective_match(db, words, expression), '"beacon" OR "lighthouse"'
                )
            common = ["records", "recording", "recorded"]
            expression = " OR ".join(f'"{word}"' for word in common)
            self.assertEqual(selective_match(db, common, expression), expression)

    def test_moderately_common_stem_retains_the_query_word(self):
        import sqlite3
        from contextlib import closing
        from nexa_code.index import TOKENIZER
        from nexa_code.retrieval import selective_match

        with closing(sqlite3.connect(":memory:")) as db:
            db.execute(
                f"CREATE VIRTUAL TABLE ranked USING fts5(body, tokenize='{TOKENIZER}')"
            )
            db.executemany(
                "INSERT INTO ranked VALUES (?)",
                [("validated",)] * 10 + [("other",)] * 90,
            )
            for spelling in ("validation", "valid"):
                words = [spelling, "score", "best"]
                original = " OR ".join(f'"{word}"' for word in words)
                expected = original if spelling == "validation" else '"score" OR "best"'
                self.assertEqual(selective_match(db, words, original), expected)

    def test_failure_question_pairs_the_raising_call_and_handler(self):
        code = (
            "def publish(draft=False):\n"
            "    try:\n" + "        pass\n" * 20 + "        decode_frame()\n"
            "    except ValueError:\n"
            "        if draft:\n"
            "            skip_frame()\n"
            "            return\n"
            "        raise\n"
        )
        code += "    pass\n" * 20
        code += "    return 'malformed frame draft validation and terminal status'\n"
        (self.repo / "p" / "worker.py").write_text(code)
        (self.repo / "p" / "test_worker.py").write_text(
            "import pytest\nfrom .worker import publish\n\n"
            "def test_draft_frame_failure():\n"
            "    publish(draft=True)\n"
            "    with pytest.raises(ValueError):\n"
            "        publish()\n"
        )
        sha = self.commit()
        self.index(sha)
        matches = retrieve_context(
            self.config,
            "demo",
            sha,
            "Where does a malformed draft frame fail validation before the terminal status is published?",
            scope="p",
        )["matches"]
        self.assertEqual(
            [m["path"] for m in matches[:2]], ["p/test_worker.py", "p/worker.py"]
        )
        self.assertEqual(matches[0]["static_test_call"]["call_line"], 7)
        self.assertLessEqual(matches[1]["start_line"], 28)
        self.assertGreaterEqual(matches[1]["end_line"], 24)

    def test_rank_cursor_preserves_path_order_across_tied_cutoff(self):
        from nexa_code.retrieval import ranked_candidates, snapshot

        # Rows added on a later snapshot have later FTS rowids but earlier paths.
        (self.repo / "q").mkdir()
        for name in ("y", "z"):
            (self.repo / "q" / f"{name}.txt").write_text("identical marker")
        self.index(self.commit())
        (self.repo / "q" / "a.txt").write_text("identical marker")
        sha = self.commit()
        self.index(sha)
        with snapshot(self.config, "demo", sha, "q", 1) as (db, params, _):
            rows = ranked_candidates(db, params, '"marker"', 1)
        self.assertEqual(rows[0][0], b"q/a.txt")

    def test_read_evidence_pins_pair_and_preserves_unresolved_scope(self):
        worker = self.repo / "pp/worker.py"
        worker.write_text("def validate(packet):\n    raise ValueError('missing checksum')\n")
        (self.repo / "p/test_worker.py").write_text(
            "from pp.worker import validate as verify\n\ndef test_packet_checksum():\n    verify(packet={})\n"
        )
        sha = self.commit()
        self.index(sha)
        worker.unlink()
        self.commit()
        q = "Which test checks the missing packet checksum?"
        paired = read_evidence(self.config, "demo", sha, q)
        self.assertEqual(paired["status"], "static_pair")
        self.assertEqual(paired["link"]["expression"], "verify")
        self.assertEqual([h["role"] for h in paired["excerpts"]], ["test", "implementation"])
        for h in paired["excerpts"]:
            ref = f"{sha}:{h['path']}"
            self.assertEqual(h["blob"], self.git("rev-parse", ref))
            raw = subprocess.check_output(["git", "show", ref], cwd=self.repo)
            lines = raw.splitlines(keepends=True)[h["start_line"]-1:h["end_line"]]
            self.assertEqual(h["text"].encode(h["encoding"]), b"".join(lines))
        scoped = read_evidence(self.config, "demo", sha, q, "p")
        self.assertEqual(scoped["status"], "unlinked_candidates")
        self.assertIsNone(scoped["link"])
        self.assertTrue(all(h["path"].startswith("p/") for h in scoped["excerpts"]))
        absent = read_evidence(self.config, "demo", sha, "Where does the worker silently fax packets?")
        self.assertEqual((absent["status"], absent["excerpts"]), ("insufficient_evidence", []))
        with self.assertRaisesRegex(ValueError, "No index"):
            read_evidence(self.config, "demo", self.git("rev-parse", "HEAD"), q)
        self.assertFalse(self.config.db_path.exists())

    def make_forwarding_fixture(self):
        guard = self.repo / "pp/rules.py"
        guard.write_text(
            "def validate(record, limit):\n"
            "    if record == 'closed':\n"
            "        raise ValueError('closed ledger')\n"
            "    if limit < 1:\n"
            "        raise ValueError('quota exhausted')\n"
            "    return record\n"
        )
        wrapper = self.repo / "p/worker.py"
        wrapper.write_text(
            "from pp.rules import validate as check\n"
            "def submit(record, limit):\n"
            "    receipt = check(record, limit)\n"
            "    return receipt\n"
        )
        (self.repo / "p/test_worker.py").write_text(
            "import pytest\nfrom p.worker import submit\n"
            "def test_ledger_errors():\n"
            "    with pytest.raises(ValueError, match='closed'):\n"
            "        submit('closed', 2)\n"
            "    with pytest.raises(ValueError, match='quota'):\n"
            "        submit('open', 0)\n"
        )
        sha = self.commit()
        self.index(sha)
        return guard, wrapper, sha

    def test_one_hop_pairs_specific_guard_and_assertion_at_the_requested_sha(self):
        guard, wrapper, sha = self.make_forwarding_fixture()
        guard.unlink()
        self.commit()
        for q, test_line, guard_line in [
            ("Which ledger check raises the closed ledger error?", 5, 3),
            ("Where is an exhausted quota rejected and tested?", 7, 5),
        ]:
            r = read_evidence(self.config, "demo", sha, q)
            link = r["link"]
            self.assertEqual(link["call_line"], test_line)
            hop = link["forwarded_guard"]
            self.assertEqual((hop["path"], hop["guard_line"]), ("pp/rules.py", guard_line))
            self.assertEqual(hop["wrapper_blob"], self.git("rev-parse", sha+":p/worker.py"))
            self.assertEqual((link["target_path"], hop["wrapper_call_line"]), ("p/worker.py", 3))
            self.assertEqual([(h["path"], h["anchor_line"]) for h in r["excerpts"]],
                             [("p/test_worker.py", test_line), ("pp/rules.py", guard_line)])
            direct = retrieve_context(self.config, "demo", sha, q)
            self.assertTrue(all("forwarded_guard" not in (h.get("static_test_call") or {}) for h in direct["matches"]))
            scoped = read_evidence(self.config, "demo", sha, q, "p")
            self.assertNotIn("forwarded_guard", scoped["link"] or {})
            self.assertTrue(all(h["path"].startswith("p/") for h in scoped["excerpts"]))

    def test_one_hop_requires_a_readable_verified_intermediate_blob(self):
        from contextlib import contextmanager
        from nexa_code.repository import Revision
        _, _, sha = self.make_forwarding_fixture()
        original_reader = Revision.reader

        @contextmanager
        def corrupt_wrapper(revision):
            with original_reader(revision) as read:
                def altered(entry):
                    if entry.path == "p/worker.py":
                        return b"changed intermediate content"
                    return read(entry)
                yield altered

        with patch.object(Revision, "reader", corrupt_wrapper):
            with self.assertRaisesRegex(ValueError, "Invalid Git source blob"):
                read_evidence(self.config, "demo", sha, "Where is an exhausted quota rejected and tested?")

    def test_one_hop_stops_at_ambiguity_generators_and_second_wrappers(self):
        guard, wrapper, _ = self.make_forwarding_fixture()
        body = guard.read_text()
        for code in [
            body.replace("    return record", "    if record:\n        raise ValueError('quota exhausted')\n    return record"),
            body + "    yield record\n",
            "from pp.deeper import validate as deeper\ndef validate(record, limit):\n    return deeper(record, limit)\n",
        ]:
            guard.write_text(code)
            (self.repo / "pp/deeper.py").write_text(body)
            sha = self.commit()
            self.index(sha)
            r = read_evidence(self.config, "demo", sha, "Where is exhausted quota rejected and tested?")
            self.assertNotIn("forwarded_guard", r["link"] or {})
        guard.write_text(body)
        wrapper.write_text("from pp.rules import validate as check\ndef submit(record, limit, check=None):\n    return check(record, limit)\n")
        sha = self.commit()
        self.index(sha)
        r = read_evidence(self.config, "demo", sha, "Where is exhausted quota rejected and tested?")
        self.assertNotIn("forwarded_guard", r["link"] or {})

    def test_assertion_guard_anchors_survive_worktree_change(self):
        owner = self.repo / "pp/checks.py"
        owner.write_text(
            "def inspect_packet(key):\n"
            "    try:\n        check_key(key)\n"
            "    except ValueError as exc:\n        return [str(exc)]\n"
            "def check_key(key):\n    if key:\n        raise ValueError(f'repeated packet key {key}')\n"
        )
        (self.repo / "p/test_worker.py").write_text(
            "from pp.checks import inspect_packet\n"
            "def test_repeated_packet_key():\n"
            "    messages = inspect_packet('demo')\n"
            "    assert any('repeated packet key' in item for item in messages)\n"
        )
        sha = self.commit()
        self.index(sha)
        owner.unlink()
        q = "Where is a repeated packet key reported and tested?"
        result = read_evidence(self.config, "demo", sha, q)
        self.assertIsNone(result["link"])
        self.assertEqual(result["assertion_match"]["candidate_route"], ["inspect_packet", "check_key"])
        self.assertEqual([(h["path"],h["anchor_line"]) for h in result["excerpts"]],
                         [("p/test_worker.py",4),("pp/checks.py",8)])
        scoped = read_evidence(self.config,"demo",sha,q,"p")
        self.assertNotIn("assertion_match",scoped)
        self.assertTrue(all(h["path"].startswith("p/") for h in scoped["excerpts"]))

    def test_read_evidence_budget_counts_encoded_whole_lines(self):
        (self.repo / "long").mkdir()
        (self.repo / "long/marker.txt").write_text("budgetmarker " + "é" * 3000 + "\n")
        sha = self.commit()
        self.index(sha)
        for cap, expected in [(1024, "budget_exceeded"), (32768, "unlinked_candidates")]:
            result = read_evidence(self.config, "demo", sha, "budgetmarker", "long", cap)
            self.assertEqual(result["status"], expected)
            self.assertLessEqual(len(json.dumps(result, separators=(",", ":")).encode()), cap)
            if cap == 1024:
                self.assertEqual(result["excerpts"], [])
            else:
                self.assertEqual(result["excerpts"][0]["text"], (self.repo / "long/marker.txt").read_text())
        for invalid in [True, 0, 65537]:
            with self.assertRaisesRegex(ValueError, "max_bytes"):
                read_evidence(self.config, "demo", sha, "budgetmarker", max_bytes=invalid)

    def test_read_evidence_fails_closed_on_ineligible_or_wrong_blob(self):
        self.index(self.first)
        query = "worker Broker release"
        response = retrieve_context(self.config, "demo", self.first, query, scope="p")
        for path, oid in [("p/worker.py", "0"*40), (".env.local", self.git("rev-parse", self.first+":.env.local"))]:
            response["matches"] = [dict(path=path, blob=oid, start_line=1, end_line=1)]
            with patch("nexa_code.evidence.rank_revision", return_value=response):
                with self.assertRaisesRegex(ValueError, "Git tree entry disagree"):
                    read_evidence(self.config, "demo", self.first, query)

    def test_legacy_and_new_server_contracts(self):
        self.index(self.first)
        for identity in ("lab-memory", "Nexa_Code"):
            server = McpServer(self.config, identity=identity)
            self.addCleanup(server.store.close)
            self.assertEqual(
                server.handle({"method": "initialize"})["result"]["serverInfo"]["name"],
                identity,
            )
            names = {
                t["name"]
                for t in server.handle({"method": "tools/list"})["result"]["tools"]
            }
            self.assertTrue(
                {
                    "search_code",
                    "search_knowledge",
                    "read_code",
                    "find_symbol",
                    "read_evidence",
                    "retrieve_context",
                }
                <= names
            )
            for tool, kwargs in [
                ("read_code", {"path": "p/worker.py"}),
                ("read_evidence", {"question": "release"}),
                ("find_symbol", {"name": "release"}),
                ("retrieve_context", {"query": "release"}),
            ]:
                result = server.handle(
                    {
                        "method": "tools/call",
                        "params": {
                            "name": tool,
                            "arguments": {"repo": "demo", "sha": self.first, **kwargs},
                        },
                    }
                )
                self.assertEqual(
                    result["result"]["structuredContent"]["sha"], self.first
                )

    def test_factory_method_diagnostic_at_pinned_revision(self):
        api = self.repo / "p" / "api.py"
        api.write_text(
            "class Reader:\n    def verify(self):\n        self.check()\n"
            "    def check(self):\n        raise ValueError('invalid envelope-size')\n"
            "def build() -> Reader:\n    return Reader()\n"
        )
        test_path = self.repo / "p" / "test_packets.py"
        original = (
            "import pytest\nfrom p.api import build\n"
            "def test_invalid_envelope_size():\n"
            "    with pytest.raises(ValueError, match='envelope-size'):\n"
            "        build().verify()\n"
        )
        test_path.write_text(original)
        sha = self.commit()
        self.index(sha)
        q = "Where is invalid envelope size rejected and which test verifies the envelope?"
        response = read_evidence(self.config, "demo", sha, q)
        trace = response["assertion_match"]
        self.assertEqual(trace["candidate_route"], ["Reader.verify", "Reader.check"])
        self.assertEqual((trace["assertion_line"], trace["guard_line"]), (5, 5))
        self.assertIsNone(response["link"])
        for replace, new in [
            ("ValueError", "KeyError"),
            ("def test_invalid_envelope_size():", "def test_invalid_envelope_size(build):"),
            ("build().verify()", "build().unrelated()"),
        ]:
            test_path.write_text(original.replace(replace, new))
            other = self.commit()
            self.index(other)
            result = read_evidence(self.config, "demo", other, q)
            self.assertNotIn("assertion_match", result)
        self.assertEqual(read_evidence(self.config, "demo", sha, q), response)

    def test_key_evidence_follows_the_called_receiver_only(self):
        api = self.repo / "p" / "api.py"
        text = ("class Emitter:\n    def flush(self):\n        self.manifest = self.publish()\n"
                "    def publish(self):\n        return {'packet_ids': [1]}\n"
                "    def unrelated(self):\n        return {'packet_ids': [2]}\n")
        api.write_text(text)
        test_path = self.repo / "p" / "test_packets.py"
        test_path.write_text(
            "from p.api import Emitter\n"
            "def make():\n    return Emitter()\n"
            "def test_packet_manifest_records():\n    writer = make()\n    writer.flush()\n"
            "    assert writer.manifest['packet_ids'] == [1]\n"
        )
        sha = self.commit()
        self.index(sha)
        q = "Where are packet IDs written to the manifest and which assertion compares the rows?"
        result = read_evidence(self.config, "demo", sha, q)
        trace = result["assertion_match"]
        self.assertEqual((trace["kind"], trace["key"], trace["guard_line"]), ("dictionary_key", "packet_ids", 5))
        self.assertIsNone(result["link"])
        api.write_text(text.replace("self.manifest = self.publish()", "self.manifest = {}"))
        other = self.commit()
        self.index(other)
        self.assertNotIn("assertion_match", read_evidence(self.config, "demo", other, q))

    def test_literal_branch_ignores_uncalled_nested_function(self):
        from nexa_code.pairing import Sources
        from nexa_code.receivers import branch_result
        from nexa_code.retrieval import snapshot
        (self.repo / "p" / "score.py").write_text(
            "def score(mode):\n"
            "    def never_called():\n        if mode == 'scaled_total':\n            return sum([99])\n"
            "    if mode == 'scaled_total':\n        return sum([2])\n    return 0\n"
        )
        (self.repo / "p" / "test_score.py").write_text(
            "from p.score import score\ndef test_scaled_total():\n    assert score('scaled_total') == 2\n"
        )
        sha = self.commit()
        self.index(sha)
        edge = dict(test_path="p/test_score.py", target_path="p/score.py", definition_line=1,
                    definition_end=7, call_line=3, expression="score")
        pair = ((), (b"p/score.py", "", "text", "score", 1, 1, ""), edge)
        with snapshot(self.config, "demo", sha, "", 2) as (db, params, _):
            chosen = branch_result(Sources(db, params), pair, {"scaled", "total"})
        self.assertEqual(chosen[1][4:6], (6, 6))

    def test_named_method_uses_the_assertion_after_the_matching_call(self):
        from nexa_code.pairing import Sources
        from nexa_code.receivers import named_method_pair
        from nexa_code.retrieval import snapshot
        (self.repo / "p" / "queue.py").write_text(
            "class Queue:\n    def drain(self):\n        self.job_id = None\n"
        )
        path = self.repo / "p" / "test_queue.py"
        path.write_text(
            "from p.queue import Queue\ndef test_drain_queue():\n    queue = Queue()\n"
            "    queue.drain()\n    assert queue is not None\n"
            "    queue.drain()\n    assert queue.job_id is None\n"
        )
        def select():
            sha = self.commit()
            self.index(sha)
            with snapshot(self.config, "demo", sha, "", 2) as (db, params, _):
                return named_method_pair(Sources(db, params), [(b"p/test_queue.py",)], {"drain", "queue"}, {"id"})
        self.assertEqual(select()[2]["call_line"], 6)
        path.write_text(path.read_text().replace("assert queue is not None", "assert queue.job_id is None"))
        self.assertIsNone(select())

    def test_test_name_alone_cannot_promote_an_unrelated_diagnostic(self):
        from nexa_code.pairing import Sources
        from nexa_code.receivers import receiver_assertion
        from nexa_code.retrieval import snapshot
        (self.repo / "p" / "ledger.py").write_text(
            "class Ledger:\n    def transition(self):\n        raise ValueError('regression')\n"
        )
        (self.repo / "p" / "test_managed.py").write_text(
            "from p.ledger import Ledger\nimport pytest\n"
            "def test_managed_software_snapshot():\n    ledger = Ledger()\n"
            "    with pytest.raises(ValueError, match='regression'):\n        ledger.transition()\n"
        )
        sha = self.commit()
        self.index(sha)
        with snapshot(self.config, "demo", sha, "", 2) as (db, params, _):
            rows = [(b"p/test_managed.py", "", "text", "", 4)]
            result = receiver_assertion(Sources(db, params), rows, {"managed", "software", "digest"})
            self.assertIsNone(result)

    def test_normal_path_question_does_not_promote_a_nearby_raising_test(self):
        from unittest.mock import patch
        (self.repo / "p" / "export.py").write_text(
            "class Export:\n    def write_packets(self, payload):\n"
            "        if not payload:\n            raise ValueError('packet payload missing')\n"
            "        return {'packet': payload}\n"
        )
        (self.repo / "p" / "test_export.py").write_text(
            "import pytest\nfrom p.export import Export\n"
            "def test_empty_packet_payload():\n    store = Export()\n"
            "    with pytest.raises(ValueError, match='packet payload missing'):\n        store.write_packets(None)\n"
            "def test_written_packets():\n    store = Export()\n    assert store.write_packets('data') == {'packet': 'data'}\n"
        )
        sha = self.commit()
        self.index(sha)
        with patch("nexa_code.retrieval.receiver_assertion", side_effect=AssertionError("unexpected error search")):
            result = read_evidence(self.config, "demo", sha, "Where does the export write packet payloads?")
        self.assertNotIn("assertion_match", result)
        self.assertTrue(result["excerpts"])

    def test_tuple_fixture_through_matched_lazy_export_at_pinned_revision(self):
        package = self.repo / "p" / "__init__.py"
        package.write_text(
            "from typing import TYPE_CHECKING\nfrom importlib import import_module\n"
            "if TYPE_CHECKING:\n    from p.device import Worker\n"
            "def __getattr__(name):\n    if name == 'Worker':\n"
            "        cls = import_module('p.device').Worker\n        globals()[name] = cls\n        return cls\n"
            "    raise AttributeError(name)\n"
        )
        (self.repo / "p" / "device.py").write_text(
            "class Worker:\n    def operate(self):\n        self.remaining_packets = 0\n"
        )
        test_path = self.repo / "p" / "test_window.py"
        original = (
            "from p import Worker\ndef factory():\n    worker = Worker()\n"
            "    def unrelated():\n        return object()\n    return 'unused', worker\n"
            "def test_remaining_packets():\n    _, owner = factory()\n    owner.operate()\n"
            "    assert owner.remaining_packets == 0\n"
        )
        test_path.write_text(original)
        sha = self.commit()
        self.index(sha)
        q = "Where does the remaining packet counter get cleared and which test checks remaining packets?"
        def read(rev):
            return read_evidence(self.config, "demo", rev, q)
        result = read(sha)
        trace = result["assertion_match"]
        self.assertEqual(trace["kind"], "fixture_method")
        self.assertEqual([h["path"] for h in result["excerpts"]], ["p/test_window.py", "p/device.py"])
        self.assertEqual((trace["call_line"], trace["assertion_line"], trace["guard_line"]), (9, 10, 3))
        self.assertIsNone(result["link"])
        for changed in (
            original.replace("_, owner = factory()", "owner, _ = factory()"),
            original.replace("return 'unused', worker", "if flag:\n        return None\n    return 'unused', worker"),
            original.replace("owner.operate()", "owner.operate = replacement\n    owner.operate()"),
        ):
            test_path.write_text(changed)
            other = self.commit()
            self.index(other)
            self.assertNotIn("assertion_match", read(other))
        self.assertEqual(read(sha), result)

    def test_lazy_export_requires_consistent_literal_and_unshadowed_loader(self):
        import ast
        from pathlib import PurePosixPath
        from nexa_code.receivers import lazy_target
        source = (
            "from typing import TYPE_CHECKING\nfrom importlib import import_module\n"
            "if TYPE_CHECKING:\n    from impl import Worker\n"
            "def __getattr__(name):\n    if name == 'Worker':\n"
            "        return import_module('impl').Worker\n"
        )
        def resolve(txt):
            return lazy_target(ast.parse(txt), PurePosixPath("public/__init__.py"), "Worker")
        self.assertEqual(resolve(source), "impl.Worker")
        for altered in (
            source.replace("import_module('impl')", "import_module('other')"),
            source.replace("import_module('impl')", "import_module(name)"),
            source.replace("from impl import", "from unrelated import"),
            source.replace("    if name", "    import_module = alternate\n    if name"),
            source.replace("    if name", "    if configured:\n        return replacement\n    if name"),
            source.replace("if TYPE_CHECKING:", "if enabled:"),
        ):
            self.assertIsNone(resolve(altered))

    def test_diagnostic_in_another_subsystem_needs_named_receiver_and_branch_to_displace_it(self):
        from nexa_code.fixture_calls import fixture_pair
        from nexa_code.pairing import Sources
        from nexa_code.retrieval import snapshot

        test_path = self.repo / "p" / "test_packets.py"
        test_path.write_text(
            "from p.device import PacketTrainer\n"
            "def factory():\n    return PacketTrainer(), 0\n"
            "def test_oom_pending_packets():\n    trainer, _ = factory()\n    trainer.run()\n"
            "    assert trainer.pending_packets == 0\n"
        )
        impl = self.repo / "p" / "device.py"
        impl.write_text(
            "class PacketTrainer:\n    def run(self):\n        if self._handle_oom():\n"
            "            self.pending_packets = 0\n"
        )
        unrelated = (b"other/admission.py", "", "text", "select", 10, 10, "raise ValueError('out of memory')")
        q = "After an out-of-memory error, where does the trainer clear its pending packets?"
        def choose(question, competing):
            sha = self.commit()
            self.index(sha)
            with snapshot(self.config, "demo", sha, "", 2) as (db, params, _):
                return fixture_pair(Sources(db, params), [(b"p/test_packets.py",)], question, (competing, competing, {}))
        self.assertEqual(choose(q, unrelated)[2]["target_path"], "p/device.py")
        # The named owner already appears in the competing pair.
        with snapshot(self.config, "demo", self.git("rev-parse", "HEAD"), "", 2) as (db, params, _):
            related = (*unrelated[:6], "PacketTrainer raised out of memory")
            self.assertIsNone(fixture_pair(Sources(db, params), [(b"p/test_packets.py",)], q, (related, related, {})))
        impl.write_text(impl.read_text().replace("_handle_oom", "_accepted"))
        self.assertIsNone(choose(q, unrelated))
