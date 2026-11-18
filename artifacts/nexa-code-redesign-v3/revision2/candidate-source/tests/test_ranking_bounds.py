"""Compare the optimized candidate selection with the exhaustive FTS ranking."""

import sqlite3
import unittest
from unittest.mock import patch

from nexa_code import retrieval
from nexa_code.index import SCHEMA


class RankingBoundsTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        self.params = (1, b"", b"")

    def insert(self, path, body, *, snapshot=1):
        path_bytes = path.encode()
        variant = self.db.execute(
            "INSERT INTO variants(path,key,oid,module) VALUES (?,?,?,?)", (path_bytes, path, "oid", "owner")
        ).lastrowid
        span = self.db.execute(
            "INSERT INTO spans(key,kind,name,start,end,doc,body) VALUES (?,'definition','f',1,2,'',?)",
            (path, body),
        ).lastrowid
        self.db.execute("INSERT INTO members VALUES (?,?)", (snapshot, variant))
        self.db.execute("INSERT INTO ranked VALUES (?,?,?,?,?,?)", (path, "f", "", body, variant, span))

    def test_definition_bound_preserves_cutoff_and_falls_back(self):
        for i in range(850):
            self.insert(f"p/{i}.py", "def shared_suffix():")
        rare = [f"rare{i}" for i in range(40)]
        for i, term in enumerate(rare):
            self.insert(f"p/target{i}.py", f"def {term}():")
        terms = ["shared", *rare]
        phrases = [f'"{k} {t}"' for t in terms for k in ("def", "class")]
        full = "body : (" + " OR ".join(phrases) + ")"
        for label in ("disjoint", "overlap", "too_few"):
            if label == "overlap":
                self.insert("p/mixed.py", '''def shared_suffix(): return "class rare1"''')
            if label == "too_few":
                self.db.execute(
                    "DELETE FROM members WHERE variant IN (SELECT id FROM variants WHERE path>=? AND path<?)",
                    (b"p/target", b"p/target~"),
                )
            expected = retrieval.ranked_candidates(self.db, self.params, full, 32, "definition")
            with patch.object(retrieval, "ranked_candidates", wraps=retrieval.ranked_candidates) as rank:
                got = retrieval.ranked_definitions(
                    self.db,
                    self.params,
                    terms,
                    self.db.execute("SELECT count(*) FROM ranked_docsize").fetchone()[0],
                    {"shared"},
                )
            self.assertEqual(got, expected, label)
            self.assertEqual(any(c.args[2] == full for c in rank.call_args_list), label != "disjoint", label)

    def test_score_bound_falls_back_when_dominant_phrase_can_win(self):
        for i in range(520):
            self.insert(f"p/{i}.py", "def hot_prefix():" if i % 2 == 0 else "def cold_name():")
        terms = ["hot", "cold"]
        full = 'body : ("def hot" OR "class hot" OR "def cold" OR "class cold")'
        with patch.object(retrieval, "ranked_candidates", wraps=retrieval.ranked_candidates) as rank:
            got = retrieval.ranked_definitions(self.db, self.params, terms, 520, {"hot"})
        self.assertTrue(any(c.args[2] == full for c in rank.call_args_list))
        self.assertEqual(got, retrieval.ranked_candidates(self.db, self.params, full, 32, "definition"))

    def test_unsampled_cluster_uses_exhaustive_ranking(self):
        for i in range(1024):
            body = "def frequent_suffix():" if i < 300 else "def marker():"
            self.insert(f"p/{i}.py", body)
        terms = ["frequent", "marker"]
        full = 'body : ("def frequent" OR "class frequent" OR "def marker" OR "class marker")'
        with patch.object(retrieval, "strong_definitions", wraps=retrieval.strong_definitions) as prune:
            actual = retrieval.ranked_definitions(self.db, self.params, terms, 1024, {"frequent"})
        prune.assert_not_called()
        self.assertEqual(actual, retrieval.ranked_candidates(self.db, self.params, full, 32, "definition"))

    def test_scoped_range_is_only_a_hint(self):
        paths = [
            "x/mod-a/b/f.py",
            "outside/mod/a/b.py",
            "x/mod-a/b/revision.py",
            "x/mod-a/b2/f.py",
            "x/mod-a/b/g.py",
            "δ/!+@/f.py",
        ]
        for i, path in enumerate(paths):
            self.insert(path, "def marker():", snapshot=2 if i == 2 else 1)
        for scope in ("x/mod-a/b/", "δ/!+@/", "missing/"):
            params = (1, scope.encode(), scope.encode())
            actual = retrieval.ranked_candidates(self.db, params, '"marker"', 2)
            reference = self.db.execute(
                """SELECT v.path FROM ranked JOIN variants v ON v.id=ranked.variant
                JOIN members m ON m.variant=v.id JOIN spans s ON s.id=ranked.span
                WHERE m.snapshot=? AND substr(v.path,1,length(?))=? AND ranked MATCH ?
                ORDER BY bm25(ranked,2,6,2,1), v.path, s.start, s.id LIMIT 2""",
                (*params, '"marker"'),
            ).fetchall()
            self.assertEqual([r[0] for r in actual], [r[0] for r in reference])
