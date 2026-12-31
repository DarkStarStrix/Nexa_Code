"""Small pinned Git fixtures, independent of registration and prepared context."""

from contextlib import contextmanager
import unittest
from unittest.mock import patch

from experimental.contract_search import Revision, lookup, needs_contract
from experimental.tests import test_connect


class Contracts(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    git = test_connect.Connected.git

    def commit(self, files):
        for name, content in files.items():
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(content.encode() if isinstance(content, str) else content)
        self.git("add", ".")
        self.git("commit", "-m", "fixture")
        return self.git("rev-parse", "HEAD").decode().strip()

    def find(self, question, sha, **opts):
        return lookup(question, git="git", root=self.root, sha=sha, **opts)

    def test_condition_outweighs_overview(self):
        question = "What rule applies to parcel callbacks between booking and dispatch?"
        row = "| Callback after booking but before dispatch | Hold until departure |"
        pin = self.commit(
            {
                "ARCHITECTURE.md": "Parcel callbacks span booking and dispatch.",
                "docs/process.md": "# Parcel processing\n\n| Stage | Action |\n|---|---|\n"
                + row,
            }
        )
        self.assertTrue(needs_contract(question))
        self.assertFalse(needs_contract("Where is dispatch implemented?"))
        self.assertEqual(
            self.find(question, pin, limit=1), [["docs/process.md", 5, 5, row]]
        )
        self.assertFalse(
            self.find("What does the contract require for warehouse lamps?", pin)
        )

    def test_pinned_unicode_scope_and_exact_wrapped_lines(self):
        question = "What is the documented café quota?"
        path = "pkg/docs/café.md"
        body = "The CAFÉ quota must stay\r\nbelow 10 µs.  "
        old = self.commit(
            {
                path: "# Rules\r\n" + body + "\r\n",
                "pkg2/README.md": "Café quota must be zero.",
            }
        )
        new = self.commit({path: "Café quota must be positive."})
        (self.root / path).write_text("Café quota must be negative.")
        self.assertEqual(
            self.find(question, old, scope="pkg"), [[path, 2, 3, body + "\r"]]
        )
        self.assertEqual(
            self.find(question, new, scope="pkg"),
            [[path, 1, 1, "Café quota must be positive."]],
        )
        self.assertFalse(self.find(question, new, scope="missing"))
        for scope in ("../pkg", "/pkg", "pkg//docs", ".git", "pkg/.."):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                self.find(question, old, scope=scope)
        for pin in (
            "HEAD",
            "f" * 40,
            self.git("rev-parse", old + "^{tree}").decode().strip(),
        ):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                self.find(question, pin)

    def test_unapproved_paths_never_reach_reader(self):
        docs = self.root / "docs"
        docs.mkdir()
        (docs / "redirect.md").symlink_to("../private.md")
        pin = self.commit(
            {
                **{
                    p: "Parcel quota must be zero."
                    for p in (
                        "private.md",
                        "docs/private/foo.md",
                        "docs/private.md",
                        "docs/answer_keys.md",
                        "docs/answer-key.md",
                        "docs/private-notes.md",
                        "docs/archives/foo.md",
                        "benchmarks/docs/foo.md",
                        "docs/.hidden/foo.md",
                        "docs/projects/log.md",
                        "artifacts/README.md",
                        "docs/key.txt",
                        "docs/history/README.md",
                    )
                },
                "docs/old.md": "Status: deprecated\n\nParcel quota must be zero.",
                "docs/binary.md": b"Parcel quota\0must be zero.",
                "docs/large.md": "Parcel quota " * 22000,
            }
        )
        original = Revision.reader
        seen = []

        @contextmanager
        def observe(rev):
            with original(rev) as read:

                def track(entry):
                    seen.append(entry.path)
                    return read(entry)

                yield track

        with patch.object(Revision, "reader", observe):
            self.assertFalse(self.find("What is the parcel quota?", pin))
        self.assertCountEqual(seen, ["docs/old.md", "docs/binary.md"])

    def test_already_open_overview_cannot_crowd_out_exception(self):
        overview = (
            "Parcel returns after pickup go to the sorting depot before delivery."
        )
        rule = "| Parcel after pickup | Only rebook before the next delivery |"
        pin = self.commit(
            {
                "docs/guide.md": overview,
                "docs/rules.md": "| Event | Effect |\n|---|---|\n" + rule,
            }
        )
        self.assertEqual(
            self.find(
                "What is the documented rule after parcel pickup before delivery?",
                pin,
                limit=1,
                visible={("docs/guide.md", 1)},
            ),
            [["docs/rules.md", 3, 3, rule]],
        )
