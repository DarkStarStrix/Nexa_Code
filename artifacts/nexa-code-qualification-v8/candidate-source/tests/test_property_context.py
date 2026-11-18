"""Source context must include an unambiguous computed-property dependency."""
import unittest
import test_source_search as fixture


class PropertyContextTests(unittest.TestCase):
    setUp = fixture.SourceSearchTests.setUp
    git = fixture.SourceSearchTests.git
    snapshot = fixture.SourceSearchTests.snapshot
    query = fixture.SourceSearchTests.query

    def test_computed_property_retains_its_local_getter_dependency(self):
        self.snapshot({"lots.py": """class LotStats:
    @property
    def approved_fraction(self):
        return self.approved / self.total if self.total else 0.0

    @property
    def excluded_fraction(self):
        return 1.0 - self.approved_fraction

    @property
    def unrelated_count(self):
        return self.unrelated
"""})
        result = self.query("Show LotStats.excluded_fraction.")
        self.assertEqual(result["status"], "source_evidence")
        names = {h["symbol"] for h in result["excerpts"]}
        self.assertIn("LotStats.excluded_fraction", names)
        self.assertIn("LotStats.approved_fraction", names)
        self.assertNotIn("LotStats.unrelated_count", names)
        self.assertFalse(result["runtime_verified"])
        self.assertFalse(result["test_relationship_verified"])
        self.assertFalse(result["coverage_complete"])


    def test_ambiguous_or_nonlocal_receiver_does_not_add_a_getter(self):
        root = """class Gauge:
    @property
    def base_fraction(self):
        return self.active / self.total if self.total else 0.0

    @property
    def other_fraction(self):
        return 1.0 - self.base_fraction
"""
        variants = {
            "shadowed_decorator": "def property(fn):\n    return fn\n" + root,
            "wildcard_import": "from unknown import *\n" + root,
            "rebound_receiver": root.replace("return 1.0 - self.base_fraction", "self = external\n        return 1.0 - self.base_fraction"),
            "plain_method": root.replace("    @property\n    def other_fraction", "    def other_fraction"),
            "rebound_getter": root + "    base_fraction = external\n",
        }
        for name, body in variants.items():
            with self.subTest(name=name):
                self.snapshot({"gauge.py": body})
                result = self.query("Show Gauge.other_fraction.")
                self.assertNotIn("Gauge.base_fraction", {h["symbol"] for h in result["excerpts"]})

    def test_builtin_alias_and_one_hop_bound(self):
        self.snapshot({"ratio.py": """from builtins import property as computed
class Ratios:
    @computed
    def total_fraction(self):
        return self.total / self.population

    @computed
    def accepted_fraction(self):
        return self.total_fraction - self.rejected

    @computed
    def remainder_fraction(self):
        return 1.0 - self.accepted_fraction
"""})
        result = self.query("Show Ratios.remainder_fraction.")
        names = {h["symbol"] for h in result["excerpts"]}
        self.assertEqual(names, {"Ratios.remainder_fraction", "Ratios.accepted_fraction"})
        dependent = next(h for h in result["excerpts"] if h["symbol"] == "Ratios.accepted_fraction")
        self.assertEqual(dependent["relationship_hint"], "same_class_property_reference; runtime dispatch unverified")
        self.assertIsNone(result["link"])


if __name__ == "__main__":
    unittest.main()
