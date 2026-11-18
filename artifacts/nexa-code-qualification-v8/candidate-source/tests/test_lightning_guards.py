import ast
from textwrap import dedent
from unittest import TestCase

from nexa_code.audit_candidates import checksum_guard, stop_guard
from nexa_code.line_limit import matching_guard, repeated_bytes


def definition(code):
    return ast.parse(dedent(code)).body[0]


class LightningGuardTests(TestCase):
    def test_line_limit_must_match_literal_fixture_size(self):
        source = """\
            def parse(response):
                while line := response.readline(1024 * 1024):
                    size += len(line)
                    if size > 2**24 or len(line) >= 1024 * 1024:
                        raise ValueError("stream size limit")
        """
        size = repeated_bytes(ast.parse("b'x' * 1024 * 1024", mode="eval").body)
        self.assertEqual(size, 1048576)
        self.assertEqual(matching_guard(definition(source), size, "size limit"), 5)
        self.assertIsNone(matching_guard(definition(source), size - 1, "size limit"))
        self.assertIsNone(matching_guard(definition(source.replace(">=", ">")), size, "size limit"))

    def test_checksum_requires_a_check_and_nonzero_branch(self):
        source = """\
            def upload():
                for operation, options in (("copy", []), ("check", [])):
                    result = _run(["rclone", operation, *options])
                    if result.returncode != 0:
                        raise RuntimeError(f"failed: {result.stderr.strip()}")
        """
        self.assertEqual(checksum_guard(definition(source)), 5)
        self.assertIsNone(checksum_guard(definition(source.replace('"check"', '"copy"'))))
        self.assertIsNone(checksum_guard(definition(source.replace("!= 0", "== 0"))))

    def test_stop_error_must_skip_release(self):
        source = """\
            def cancel(self):
                for current in attempts:
                    try:
                        stopped = stopper(current.run_id)
                        if getattr(stopped, "state", None) not in {LifecycleState.CANCELLED, LifecycleState.COMPLETED}:
                            raise RuntimeError("stop did not confirm workload cessation")
                    except Exception:
                        continue
                    self._release_allocation()
        """
        self.assertEqual(stop_guard(definition(source)), 6)
        self.assertIsNone(stop_guard(definition(source.replace("continue", "pass"))))
        self.assertIsNone(stop_guard(definition(dedent(source).replace("continue", "self._release_allocation()\n            continue"))))
