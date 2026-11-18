import unittest
from pathlib import PurePosixPath

from nexa_code.observed_candidates import selected_inputs
from nexa_code.mutation_candidates import mutation_candidates
from nexa_code.obligations import unsupported_action
from nexa_code.pairing import tokens
from test_candidate_selection import SourceFiles


class InputEvidenceTests(unittest.TestCase):
    def test_metadata_key_points_to_input_read_and_rejects_ambiguous_reads(self):
        test = (
            "from metrics import report\ndef test_force_metrics():\n"
            '    result = report({})\n    assert result["source"]["cosine"] == "stable_force_cosine"'
        )
        for extra, count in [
            ("", 1),
            ('    another = row.get("stable_force_cosine")\n', 0),
        ]:
            impl = (
                'def report(row):\n    value = row.get("stable_force_cosine", row.get("force_cosine"))\n'
                + extra
                + '    return {"source": {"cosine": "stable_force_cosine"}}'
            )
            files = SourceFiles({"test_metrics.py": test, "metrics.py": impl})
            path = PurePosixPath("test_metrics.py")
            source = files.load(path)
            pairs = list(
                selected_inputs(
                    files,
                    path,
                    source,
                    source[2].body[1],
                    tokens("Which stable force cosine is selected?"),
                )
            )
            self.assertEqual(len(pairs), count)
            if pairs:
                self.assertEqual((pairs[0][0][4], pairs[0][1][4]), (4, 2))

    def test_bytes_mutation_can_reach_a_called_local_helper(self):
        text = (
            "import pytest\nfrom restore import adopt\ndef test_campaign_restore():\n"
            '    path.write_bytes(b"tampered")\n    with pytest.raises(ValueError):\n        adopt(path)'
        )
        impl = (
            "def verify(path):\n    if path.hash != expected:\n"
            '        raise ValueError("campaign source data identity mismatch")\n'
            "def adopt(path):\n    verify(path)"
        )
        row = (b"test_restore.py", "test", "text", "test_campaign_restore", 4, 6, text)
        for invoked in (True, False):
            files = SourceFiles(
                {
                    "test_restore.py": text,
                    "restore.py": impl
                    if invoked
                    else impl.replace("    verify(path)", "    return path"),
                }
            )
            pair = mutation_candidates(
                files,
                [row],
                "Which campaign source data identity check rejects tampered input?",
                '"tampered"',
                lambda q: [row],
            )
            self.assertEqual(bool(pair), invoked)
            if pair:
                self.assertEqual((pair[0][4], pair[1][4]), (4, 3))

    def test_unknown_replacement_and_destination_are_not_supported_by_subject_overlap(
        self,
    ):
        source = 'def read():\n    return dataset.load("unknown")'
        row = (b"reader.py", "blob", "text", "read", 1, 2, source)
        files = SourceFiles({"reader.py": source})
        for query in [
            "Where does this accept a voiceprint instead of checking a digest?",
            "Where does this send an unknown dataset to a remote repair service?",
        ]:
            self.assertIsNotNone(unsupported_action(files, [row], query))
        present = (
            *row[:6],
            "def read():\n    return remote_repair_service.send(dataset)",
        )
        self.assertIsNone(
            unsupported_action(
                files, [present], "Where does it send data to a remote repair service?"
            )
        )

    def test_latest_write_is_selected_and_literal_beats_topic_only(self):
        repeated = (
            "import pytest\nfrom restore import adopt\ndef test_campaign_restore():\n"
            '    path.write_bytes(b"original")\n    path.write_bytes(b"tampered")\n'
            "    with pytest.raises(ValueError):\n        adopt(path)"
        )
        impl = (
            "def adopt(path):\n    if path.hash != expected:\n"
            '        raise ValueError("campaign source data identity mismatch")'
        )
        files = SourceFiles({"test_restore.py": repeated, "restore.py": impl})
        row = (
            b"test_restore.py",
            "test",
            "text",
            "test_campaign_restore",
            4,
            7,
            repeated,
        )
        pair = mutation_candidates(
            files,
            [row],
            "Which campaign source data identity check rejects changed input bytes?",
            '"campaign"',
            lambda q: [row],
        )
        self.assertIsNotNone(pair)
        self.assertEqual(pair[0][4], 5)
        text = (
            "import pytest\nfrom store import load\ndef test_evidence_artifact():\n"
            '    path.write_text("{}")\n    (root / "unexpected").touch()\n'
            "    with pytest.raises(ValueError):\n        load(path)"
        )
        impl = 'def load(path):\n    raise ValueError("unexpected evidence artifact contents")'
        files = SourceFiles({"test_store.py": text, "store.py": impl})
        row = (b"test_store.py", "test", "text", "test_evidence_artifact", 4, 7, text)
        pair = mutation_candidates(
            files,
            [row],
            "Which evidence artifact check rejects an unexpected file?",
            '"evidence"',
            lambda q: [row],
        )
        self.assertIsNotNone(pair)
        self.assertEqual(pair[0][4], 5)
