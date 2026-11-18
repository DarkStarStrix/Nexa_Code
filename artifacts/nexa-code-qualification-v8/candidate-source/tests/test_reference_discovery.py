"""A named result/error is not necessarily the implementation being requested."""
import unittest
import test_source_search as fixture


class ReferenceDiscoveryTests(unittest.TestCase):
    setUp = fixture.SourceSearchTests.setUp
    git = fixture.SourceSearchTests.git
    snapshot = fixture.SourceSearchTests.snapshot
    query = fixture.SourceSearchTests.query

    def test_exception_subject_discovers_executable_caller(self):
        self.snapshot({"queue.py": """import asyncio
class QueueError(Exception):
    def __init__(self, cause):
        self.cause = cause
        super().__init__(str(cause))

async def execute_queued(operation):
    try:
        return await operation()
    except asyncio.CancelledError:
        raise
    except Exception as cause:
        raise QueueError(cause)
"""})
        result = self.query("How does queued work handle QueueError?")
        self.assertEqual(result["status"], "source_evidence")
        self.assertEqual(result["excerpts"][0]["symbol"], "execute_queued")
        self.assertIn("except asyncio.CancelledError", result["excerpts"][0]["text"])
        self.assertFalse(result["runtime_verified"])
        self.assertFalse(result["test_relationship_verified"])
        self.assertIsNone(result["link"])


    def test_alias_reference_is_discovered_but_exact_definition_stays_exact(self):
        self.snapshot({"errors.py": "class QueueError(Exception):\n    pass\n",
                       "worker.py": """from errors import QueueError as Failure

def execute_queued(operation):
    try:
        return operation()
    except Exception as cause:
        raise Failure(cause)
"""})
        result = self.query("How does queued work handle QueueError?")
        self.assertEqual(result["excerpts"][0]["symbol"], "execute_queued")
        result = self.query("Where is QueueError defined?")
        self.assertEqual(result["status"], "definition")
        self.assertEqual(len(result["excerpts"]), 1)
        self.assertTrue(result["excerpts"][0]["symbol"].endswith("QueueError"))
        self.assertNotIn("execute_queued", result["excerpts"][0]["text"])

    def test_nonreferences_and_shadowing_cannot_manufacture_call_identity(self):
        self.snapshot({"errors.py": "class QueueError(Exception):\n    pass\n",
                       "worker.py": """from errors import QueueError as Failure

def queued_documentation():
    \"\"\"QueueError is discussed here.\"\"\"
    return 1

def queued_assignment():
    QueueError = 10
    return QueueError

def queued_shadow(QueueError):
    return QueueError()

def queued_alias_shadow(Failure):
    return Failure()
"""})
        result = self.query("How does queued work handle QueueError?")
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["excerpts"], [])

    def test_rebound_module_import_is_not_a_unique_reference(self):
        self.snapshot({"errors.py": "class QueueError(Exception):\n    pass\n",
                       "worker.py": """from errors import QueueError as Failure
Failure = external

def execute_queued(operation):
    try:
        return operation()
    except Exception as cause:
        raise Failure(cause)
"""})
        result = self.query("How does queued work handle QueueError?")
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["excerpts"], [])

    def test_closure_replacement_and_late_import_are_not_resolved(self):
        variants = {
            "closure": """from errors import QueueError

def queued_outer(QueueError):
    def execute_queued():
        raise QueueError()
    return execute_queued
""",
            "attribute_replacement": """import errors
errors.QueueError = external

def execute_queued():
    raise errors.QueueError()
""",
            "late_import": """def execute_queued():
    raise Failure()
    from errors import QueueError as Failure
""",
        }
        for name, body in variants.items():
            with self.subTest(name=name):
                self.snapshot({"errors.py": "class QueueError(Exception):\n    pass\n", "worker.py": body})
                result = self.query("How does queued work handle QueueError?")
                self.assertEqual(result["status"], "insufficient_evidence")
                self.assertEqual(result["excerpts"], [])


if __name__ == "__main__":
    unittest.main()
