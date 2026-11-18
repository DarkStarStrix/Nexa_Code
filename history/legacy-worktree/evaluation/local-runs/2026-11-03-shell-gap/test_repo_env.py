from __future__ import annotations

import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).parents[2]
ENV_SCRIPT = ROOT / "scripts/infra/load_repo_env.sh"


def test_load_repo_env_does_not_overwrite_canonical_credentials(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "WASABI_ACCESS_KEY_ID=canonical-key",
                "WASABI_ACCESS_KEY=legacy-key",
                "WASABI_SECRET_ACCESS_KEY=canonical-secret",
                "WASABI_SECRET_KEY=legacy-secret",
                "WASABI_REGION=us-east-2",
            ]
        ),
        encoding="utf-8",
    )
    command = f"source {ENV_SCRIPT} && load_repo_env {tmp_path} && env"
    result = subprocess.run(
        ["bash", "-c", command],
        env={**os.environ, "ENV_FILE": str(env_file)},
        capture_output=True,
        text=True,
        check=True,
    )
    values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    assert values["WASABI_ACCESS_KEY_ID"] == "canonical-key"
    assert values["WASABI_SECRET_ACCESS_KEY"] == "canonical-secret"
    assert values["AWS_ACCESS_KEY_ID"] == "canonical-key"
    assert values["AWS_SECRET_ACCESS_KEY"] == "canonical-secret"
    assert values["AWS_REGION"] == "us-east-2"


def test_load_repo_env_preserves_legacy_aliases_and_region(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(["Wasabi_access_key=legacy-key", "Wasabi_secret-key=legacy-secret", "region=us-west-1"]),
        encoding="utf-8",
    )
    command = f"source {ENV_SCRIPT} && load_repo_env {tmp_path} && env"
    result = subprocess.run(
        ["bash", "-c", command],
        env={**os.environ, "ENV_FILE": str(env_file)},
        capture_output=True,
        text=True,
        check=True,
    )
    values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    assert values["WASABI_ACCESS_KEY_ID"] == "legacy-key"
    assert values["WASABI_SECRET_ACCESS_KEY"] == "legacy-secret"
    assert values["WASABI_REGION"] == "us-west-1"
