import unittest

from nexa_code.obligations import unsupported_action
from test_candidate_selection import SourceFiles


class ActionObligationTests(unittest.TestCase):
    def row(self, source):
        return (b"worker.py", "blob", "text", "run", 1, len(source.splitlines()), source)

    def test_queue_requires_the_requested_object_in_returned_evidence(self):
        wrong = "def run():\n    queue(ValidationJob())"
        right = "def run():\n    queue(PrintJob())"
        question = "Where does validation queue a print job when handles alias?"
        self.assertIsNotNone(unsupported_action(SourceFiles({}), [self.row(wrong)], question))
        self.assertIsNone(unsupported_action(SourceFiles({}), [self.row(right)], question))

    def test_skip_is_counterevidence_only_for_positive_traversal_request(self):
        source = "def run(paths):\n    for path in paths:\n        if path.is_symlink():\n            continue\n        publish(path)"
        rows = [self.row(source)]
        files = SourceFiles({"worker.py": source})
        self.assertIsNotNone(unsupported_action(files, rows, "Which test proves it follows symlinks?"))
        self.assertIsNone(unsupported_action(files, rows, "Which test proves it does not follow symlinks?"))
        self.assertIsNone(unsupported_action(files, rows, "Where does it reject symlinks?"))

    def test_conjunction_does_not_prove_all_symlinks_are_skipped(self):
        source = "def run(paths):\n    for path in paths:\n        if path.is_symlink() and path.private:\n            continue"
        files = SourceFiles({"worker.py": source})
        self.assertIsNone(unsupported_action(files, [self.row(source)], "Where does it follow symlinks?"))
