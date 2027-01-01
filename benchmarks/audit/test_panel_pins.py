"""Fresh evaluation pins never replace replay inputs."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from benchmarks.audit.panel_pins import panel_profile, projection, remap


class PanelPins(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.git("init", "--template=", "-q")
        (self.root / "a.py").write_text("def f():\n    start()\n    finish()\n")
        self.old = self.commit()
        (self.root / "a.py").write_text(
            "start()\ndef f():\n    start()\n    raise Error\n"
        )
        self.head = self.commit()
        for name in ("i1", "i2", "c1", "c2"):
            (self.root / name).touch()
        self.history = dict(
            git="git",
            repos={
                "r": dict(
                    root=str(self.root),
                    sha=self.old,
                    index=str(self.root / "i1"),
                    catalog=str(self.root / "c1"),
                )
            },
        )
        self.row = dict(
            previous=self.old,
            sha=self.head,
            index=str(self.root / "i2"),
            catalog=str(self.root / "c2"),
        )
        self.manifest = self.root / "fresh.json"

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.root, *args]).strip().decode()

    def commit(self):
        self.git("add", "a.py")
        self.git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.org",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "--no-verify",
            "-qm",
            "fixture",
        )
        return self.git("rev-parse", "HEAD")

    def load(self, **changes):
        raw = json.dumps({"r": self.row | changes}).encode()
        self.manifest.write_bytes(raw)
        return panel_profile(self.history, self.manifest, sha256(raw).hexdigest())

    def test_shift_repetition_removal_and_dirty_files(self):
        before = deepcopy(self.history)
        panel = self.load()
        (self.root / "a.py").write_text("finish()\n")
        rows = projection(self.history, panel, "r", ["a.py"])
        self.assertEqual(
            remap(rows, {("a.py", 2), ("b.py", 1)}),
            {("a.py", 1), ("a.py", 3), ("b.py", 1)},
        )
        self.assertEqual(remap(rows, {("a.py", 3)}), set())
        self.assertEqual(self.history, before)
        self.assertEqual(projection(before, self.history, "r", ["a.py"]), {})
        with self.assertRaises(ValueError):
            remap(rows, {("a.py", 500)})

    def test_anchors_and_history_cannot_be_replaced(self):
        for change in (
            dict(root="/tmp"),
            dict(sha="HEAD"),
            dict(sha=self.old),
            dict(previous=self.head),
            dict(index=self.history["repos"]["r"]["index"]),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.load(**change)
        self.load()
        with self.assertRaises(ValueError):
            panel_profile(self.history, self.manifest, "0" * 64)

    def test_blob_is_not_a_revision(self):
        with self.assertRaises(ValueError):
            self.load(sha=self.git("rev-parse", "HEAD:a.py"))
