import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from experimental import scale
from experimental.fixture_storage import GIB, check_fixture_space


class FixtureStorage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict(
            os.environ, NEXA_BENCHMARK_LIMIT_GIB="6", NEXA_BENCHMARK_FREE_GIB="10"
        )
        env.start()
        self.addCleanup(env.stop)

    def launch_trial(self):
        run = Path(__file__).resolve().parents[1] / "run"
        return subprocess.run(
            [run, "-m", "experimental.trial", "prepare", self.root],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_low_space_refuses_both_before_writes(self):
        with patch.dict(os.environ, NEXA_BENCHMARK_FREE_GIB="10000000"):
            with self.assertRaisesRegex(OSError, "free space"):
                scale.run(self.root)
            result = self.launch_trial()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Insufficient free space", result.stderr)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_never_adopts_existing_or_linked_index(self):
        prior = self.root / "saved"
        prior.write_text("evidence")
        (self.root / "trial.sqlite").symlink_to(prior)
        result = self.launch_trial()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already exists", result.stderr)
        self.assertEqual(prior.read_text(), "evidence")

    def test_active_limit_keeps_existing_results(self):
        root = self.root / "active"
        root.mkdir()
        evidence = root / "report"
        evidence.write_text("evidence")
        with (
            patch("experimental.fixture_storage.ACTIVE", root),
            patch("experimental.fixture_storage.shutil.disk_usage") as usage,
        ):
            usage.return_value.free = 30 * GIB
            check_fixture_space(root, "index.sqlite")
            with patch.dict(os.environ, NEXA_BENCHMARK_LIMIT_GIB="1"):
                with self.assertRaisesRegex(OSError, "budget"):
                    check_fixture_space(root, "index.sqlite")
        self.assertEqual(evidence.read_text(), "evidence")

    def test_historical_output_and_alias_are_blocked(self):
        history = self.root / ".local-benchmark-runs"
        history.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(history)
        for root in (history, alias):
            with self.assertRaisesRegex(ValueError, "Historical"):
                scale.run(root)
        self.assertEqual(list(history.iterdir()), [])

    def test_env_index_rejected_before_command(self):
        command = Path(__file__).resolve().parents[1] / "run"
        old = self.root / ".local-benchmark-runs" / "index.sqlite"
        for key in ("NEXA_CODE_INDEX_PATH", "NEXA_CODE_PREPARED_RANK_DB"):
            result = subprocess.run(
                [command, "-c", "print('started')"],
                text=True,
                capture_output=True,
                env={**os.environ, key: str(old)},
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Historical", result.stderr)
            self.assertEqual(result.stdout, "")

    @unittest.skipUnless(sys.platform == "darwin", "Darwin file provider policy")
    def test_exec_and_child_cannot_materialize_files(self):
        command = Path(__file__).resolve().parents[1] / "run"
        probe = "import ctypes; print(ctypes.CDLL(None).getiopolicy_np(3,0),flush=True)"
        result = subprocess.check_output(
            [
                command,
                "-c",
                probe
                + f"; import subprocess,sys;subprocess.run([sys.executable,'-c',{probe!r}],check=True)",
            ],
            text=True,
        )
        self.assertEqual(result.splitlines(), ["1", "1"])

    def test_default_trial_refuses_without_creating_a_run(self):
        command = Path(__file__).resolve().parents[1] / "run"
        result = subprocess.run(
            [command, "-m", "experimental.trial", "prepare"],
            text=True,
            capture_output=True,
            env={
                **os.environ,
                "HOME": str(self.root),
                "NEXA_BENCHMARK_FREE_GIB": "10000000",
            },
        )
        self.assertIn("Insufficient free space", result.stderr)
        active = self.root / ".local/share/nexa-code/benchmarks/active"
        self.assertEqual(list(active.iterdir()), [])
        self.assertEqual(active.stat().st_mode & 0o777, 0o700)

    def test_redirected_active_storage_rejected(self):
        from experimental.local_storage import active_root

        redirected = self.root / "indirect"
        redirected.symlink_to(self.root)
        with patch("experimental.local_storage.ACTIVE", redirected / "active"):
            with self.assertRaisesRegex(ValueError, "redirected"):
                active_root()
        self.assertFalse((self.root / "active").exists())

    def test_launcher_preserves_release_path_for_verifier(self):
        command = Path(__file__).resolve().parents[1] / "run"
        output = subprocess.check_output(
            [command, "-c", "import os; print(os.environ['base'])"],
            env={**os.environ, "base": str(self.root)},
            text=True,
        )
        self.assertEqual(output.strip(), str(self.root))
