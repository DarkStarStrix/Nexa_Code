"""Project eligibility is pinned, explicit and independent of ranking."""

import unittest

from nexa_code.repository import Revision
from experimental.navigator.context import ContextNavigator
from experimental.navigator.context_index import prepare
from experimental.tests import test_connect, test_context


class Collection(unittest.TestCase):
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo
    invoke = test_context.Context.invoke

    def setUp(self):
        test_connect.Connected.setUp(self)
        self.registry = "projects/registry.toml"
        self.spec = """
[projects.alpha]
documentation_root="docs/projects/a"
lifecycle="active"
[projects.alphabet]
documentation_root="docs/projects/b"
lifecycle="incubating"
"""
        self.docs = {
            "docs/projects/a/a.md": "# Lease renewal rules\nAlpha reservation.",
            "docs/projects/b/b.md": "# Lease renewal rules\nBeta reservation.",
            "docs/common.md": "# Lease renewal rules\nShared reservation.",
            "docs/report.md": "# Lease renewal rules\nPast reservation.",
            "docs/old.md": "# Lease renewal rules\n- **Status**: Superseded\nPast reservation.",
            "docs/durable-queue-inspection.md": "# Inspect the selected queue\n\nUse the approved reader.",
        }
        self.server = ContextNavigator(self.base, self.cfg)
        self.update(self.spec)
        self.pin = dict(
            repo="demo",
            workspace=str(self.root),
            topic="lease renewal rules",
            limit=4,
            budget=4096,
        )

    def update(self, spec):
        self.setup_repo(**self.docs, **{self.registry: spec})
        self.rev = Revision(self.cfg, "demo", self.sha)
        prepare(
            self.base,
            self.rev,
            self.docs,
            registry=self.registry,
            history={"docs/report.md": "report"},
        )

    def rows(self, **kwargs):
        return self.invoke("recall", self.pin | kwargs)["recall"]

    def test_explicit_project_only(self):
        shared = {"docs/common.md"}
        for project, folder in (("alpha", "a"), ("alphabet", "b")):
            self.assertEqual(
                {r["path"] for r in self.rows(project=project)},
                shared | {f"docs/projects/{folder}/{folder}.md"},
            )
        self.assertEqual({r["path"] for r in self.rows()}, shared)
        self.assertFalse(self.rows(project="alpha", scope="docs/projects/b"))
        self.invoke("recall", self.pin | dict(project="alph"), fail=True)
        self.assertEqual(
            {r["status"] for r in self.rows(history=True)},
            {"unknown", "report", "superseded"},
        )

    def test_pinned_lifecycle(self):
        first = self.sha
        self.update(self.spec.replace('"active"', '"retired"'))
        args = dict(project="alpha", scope="docs/projects/a")
        self.assertFalse(self.rows(**args))
        self.assertEqual(self.rows(**args, history=True)[0]["status"], "retired")
        self.assertEqual(self.rows(**args, sha=first)[0]["quote"], "Alpha reservation.")

    def test_invalid_policy(self):
        with self.assertRaises(ValueError):
            prepare(self.base, self.rev, self.docs)
        for bad in (
            self.spec.replace('lifecycle="active"', ""),
            self.spec.replace("projects/b", "projects/a"),
        ):
            with self.assertRaises(ValueError):
                self.update(bad)

    def test_slug_is_only_a_lead(self):
        row = self.rows(topic="durable queue inspection")[0]
        self.assertEqual(row["quote"], "Use the approved reader.")
