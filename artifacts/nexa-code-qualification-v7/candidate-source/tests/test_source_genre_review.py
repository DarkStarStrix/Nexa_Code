"""Independent source-genre and request-routing regressions; no eval corpus."""

import unittest

from nexa_code.query_intent import intent
import test_source_search


class SourceGenreIndependentReview(unittest.TestCase):
    setUp = test_source_search.SourceSearchTests.setUp
    git = test_source_search.SourceSearchTests.git
    snapshot = test_source_search.SourceSearchTests.snapshot
    query = test_source_search.SourceSearchTests.query

    def test_declaration_cannot_replace_actual_serialization_or_persistence(self):
        self.snapshot({"badge.py": "class Badge:\n    token: str\n    state='ready'\n"})
        for question in (
            "How does Badge serialize its fields?",
            "How does Badge persist its field values?",
        ):
            with self.subTest(question=question):
                self.assertEqual(self.query(question)["excerpts"], [])

    def test_containment_relation_does_not_hide_a_second_executable_action(self):
        self.snapshot(
            {
                "payload.py": "class PayloadType:\n    uri: str\n    record='payload'\n    stores='uri'\n    fields='uri'\n"
            }
        )
        declaration = self.query("Which `PayloadType` record stores uri?")
        self.assertEqual(
            [h["symbol"] for h in declaration["excerpts"]], ["PayloadType"]
        )
        for question in (
            "Which `PayloadType` record stores uri by serializing fields?",
            "Which `PayloadType` record stores uri by writing fields?",
            "Which `PayloadType` record stores uri and how are fields serialized?",
        ):
            with self.subTest(question=question):
                self.assertEqual(self.query(question)["excerpts"], [])

    def test_nested_child_declarations_do_not_belong_to_explicit_parent(self):
        self.snapshot(
            {
                "outer.py": "class Outer:\n    class Child:\n        token: str\n        state='ready'\n"
            }
        )
        self.assertEqual(self.query("Show the fields of `Outer`.")["excerpts"], [])
        nested = self.query("Show the fields of `Outer.Child`.")
        self.assertEqual([h["symbol"] for h in nested["excerpts"]], ["Outer.Child"])

    def test_plain_function_named_property_is_not_a_public_property(self):
        self.snapshot(
            {
                "lamp.py": "def property(fn):\n    return fn\nclass Lamp:\n    @property\n    def state(self):\n        return self._state\n"
            }
        )
        self.assertEqual(
            self.query("Show the public state property of the lamp.")["excerpts"], []
        )

    def test_class_local_property_decorator_is_not_the_builtin_descriptor(self):
        self.snapshot(
            {
                "lamp.py": "class Lamp:\n    def property(fn):\n        return fn\n    @property\n    def state(self):\n        return self._state\n"
            }
        )
        self.assertEqual(
            self.query("Show the public state property of the lamp.")["excerpts"], []
        )

    def test_negative_property_word_does_not_change_explicit_method_genre(self):
        self.snapshot(
            {
                "lamp.py": "class Lamp:\n    @property\n    def state(self):\n        return self._state\n    def update_state(self,value):\n        self._state=value\n"
            }
        )
        result = self.query("Show `Lamp.update_state` rather than its property.")
        self.assertEqual(
            [h["symbol"] for h in result["excerpts"]], ["Lamp.update_state"]
        )
        self.assertFalse(result["test_relationship_verified"])


class ArgumentIntentIndependentReview(unittest.TestCase):
    def test_parameter_navigation_is_not_an_evidentiary_argument(self):
        for question in (
            "Show the default argument for `parse_payload`.",
            "Which keyword argument for `parse_payload` supplies the filename?",
            "Show the positional argument for `parse_payload`.",
        ):
            with self.subTest(question=question):
                self.assertEqual(intent(question), "source")

    def test_behavioral_evidence_argument_retains_its_proof_obligation(self):
        for question in (
            "Give an argument that parse_payload preserves input order.",
            "Give evidence for parse_payload preserving input order.",
            "Find a source/test argument that an encoder preserves input order.",
            "Give a formal argument that the encoder preserves input order, including its default argument.",
        ):
            with self.subTest(question=question):
                self.assertEqual(intent(question), "proof")


if __name__ == "__main__":
    unittest.main()
