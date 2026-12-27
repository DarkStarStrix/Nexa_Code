"""Regression checks for the compact first page against a pinned Git index."""

import unittest

from experimental.tests import test_connect


class Discovery(unittest.TestCase):
    setUp = test_connect.Connected.setUp
    git = test_connect.Connected.git
    setup_repo = test_connect.Connected.setup_repo

    def test_helper_beyond_lexical_page_is_scoped_and_alternatives_resume(self):
        self.setup_repo(
            **{
                "east/core.py": "def submit(x):\n    return x + 1\n",
                "west/core.py": "def submit(x):\n    return x - 1\n",
                "east/queue.py": "from east.core import submit\n"
                "def enqueue_pending_batch(x):\n    return submit(x)\n"
                "def enqueue_pending_job(x):\n    return submit(x)\n"
                + "".join(f"def pending_{i}(): return {i}\n" for i in range(12)),
            }
        )
        query = dict(question="How does enqueue handle a pending batch?", limit=8)
        start = dict(repo="demo", workspace=str(self.root), scope="east")
        lexical = self.server.call("discover", start | query)
        self.assertEqual(len(lexical["items"]), 8)
        self.assertTrue(all(row["path"] == "east/queue.py" for row in lexical["items"]))
        query["compact"] = True
        first = self.server.call("discover", start | query)
        self.assertLess(len(first["items"]), 8)
        self.assertIn("east/core.py", [row[0] for row in first["items"]])
        args = query | dict(session=first["session"], offset=first["next_offset"])
        second = self.server.call("discover", args)
        self.assertEqual(second, self.server.call("discover", args))
        rows = first["items"] + second["items"]
        self.assertEqual(len(rows), len({row[1] for row in rows}))
        self.assertTrue(all(row[0].startswith("east/") for row in rows))
        self.assertTrue(
            {row["name"] for row in lexical["items"]} <= {row[4] for row in rows}
        )
        named = self.server.call(
            "discover", start | query | dict(symbols=["east.queue.pending_9"])
        )
        self.assertEqual(named["items"][0][4], "east.queue.pending_9")
        self.assertEqual(len(named["items"]), 8)

    def test_neighbor_search_cannot_cross_scope_or_replace_test_only_flow(self):
        self.setup_repo(
            **{
                "west/core.py": "def accept(x): return x\n",
                "east/retry.py": "from west.core import accept\n"
                "def retry_first_timeout(x): return accept(x)\n"
                + "".join(f"def retry_{i}(): return {i}\n" for i in range(10)),
                "east/tests/test_retry.py": "from east.retry import retry_first_timeout\n"
                + "".join(
                    f"def test_pause_deadline_{i}(): assert retry_first_timeout({i})\n"
                    for i in range(10)
                ),
            }
        )
        args = dict(
            repo="demo", workspace=str(self.root), scope="east", compact=True, limit=8
        )
        response = self.server.call(
            "discover", args | dict(question="How does retry handle the first timeout?")
        )
        self.assertTrue(response["items"])
        self.assertTrue(all(row[0].startswith("east/") for row in response["items"]))
        tests = self.server.call(
            "discover", args | dict(question="Which test checks the pause deadline?")
        )
        self.assertTrue(tests["items"])
        self.assertTrue(
            all(row[0] == "east/tests/test_retry.py" for row in tests["items"])
        )

    def test_short_catalog_can_still_fill_from_text(self):
        self.setup_repo("def pause(): return 1\n", **{"notes.md": "pause deadline\n"})
        d = self.server.call(
            "discover",
            dict(
                repo="demo",
                workspace=str(self.root),
                question="pause deadline",
                compact=True,
                limit=8,
            ),
        )
        self.assertEqual({row[0] for row in d["items"]}, {"app.py", "notes.md"})

    def test_linked_setup_does_not_displace_first_lexical_implementation(self):
        self.setup_repo(
            **{
                "app/engine.py": "def bootstrap(): return 1\ndef timeout(): return 0\n",
                "tests/test_queue.py": "from app.engine import bootstrap\n"
                "def test_queue_retry_timeout(): assert bootstrap()\n"
                "def test_queue_retry_timeout_again(): assert bootstrap()\n"
                + "".join(f"def test_retry_{i}(): return {i}\n" for i in range(5)),
            }
        )
        d = self.server.call(
            "discover",
            dict(
                repo="demo",
                workspace=str(self.root),
                question="Which test covers queue retry timeout?",
                compact=True,
                limit=8,
            ),
        )
        names = [row[4] for row in d["items"]]
        self.assertEqual(
            names[:2], ["test_queue_retry_timeout", "test_queue_retry_timeout_again"]
        )
        self.assertLess(names.index("timeout"), names.index("bootstrap"))
