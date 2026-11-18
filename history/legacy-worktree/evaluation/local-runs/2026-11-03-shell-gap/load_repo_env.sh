#!/usr/bin/env bash

load_repo_env() {
  local repo_root="${1:-$(pwd)}"
  local env_file="${ENV_FILE:-$repo_root/.env}"
  local python_bin="${PYTHON_BIN:-python3}"

  if [[ ! -f "$env_file" ]]; then
    return 0
  fi

  if [[ "$python_bin" != */* ]] && command -v "$python_bin" >/dev/null 2>&1; then
    python_bin="$(command -v "$python_bin")"
  fi
  if [[ ! -x "$python_bin" ]] && command -v python3 >/dev/null 2>&1; then
    python_bin="$(command -v python3)"
  fi

  eval "$("$python_bin" - "$env_file" <<'PY'
from __future__ import annotations

import pathlib
import re
import shlex
import sys

path = pathlib.Path(sys.argv[1])
valid_key = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
raw_values: dict[str, str] = {}

for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
    line = raw_line.strip()
    if not line or line.startswith("#"):
        continue
    if line.startswith("export "):
        line = line[len("export ") :].strip()
    if "=" not in line:
        continue
    key, value = line.split("=", 1)
    key = key.strip()
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        value = value[1:-1]
    raw_values[key] = value
    if valid_key.match(key):
        print(f"export {key}={shlex.quote(value)}")

aliases = {
    "AWS_ACCESS_KEY_ID": ("WASABI_ACCESS_KEY_ID", "WASABI_ACCESS_KEY", "aws_access_key", "Wasabi_access_key"),
    "AWS_SECRET_ACCESS_KEY": ("WASABI_SECRET_ACCESS_KEY", "WASABI_SECRET_KEY", "secret_access_key", "Wasabi_secret-key"),
    "AWS_REGION": ("WASABI_REGION", "region", "AWS_DEFAULT_REGION"),
    "AWS_DEFAULT_REGION": ("WASABI_REGION", "region", "AWS_REGION"),
    "WASABI_REGION": ("AWS_REGION", "AWS_DEFAULT_REGION", "region"),
    "WASABI_ACCESS_KEY_ID": ("AWS_ACCESS_KEY_ID", "WASABI_ACCESS_KEY", "aws_access_key", "Wasabi_access_key"),
    "WASABI_SECRET_ACCESS_KEY": ("AWS_SECRET_ACCESS_KEY", "WASABI_SECRET_KEY", "secret_access_key", "Wasabi_secret-key"),
}

exports = {key: value for key, value in raw_values.items() if valid_key.match(key)}
for target_key, source_keys in aliases.items():
    if target_key in exports:
        continue
    value = next((raw_values.get(source_key) for source_key in source_keys if raw_values.get(source_key) is not None), None)
    if value is not None:
        exports[target_key] = value

for key, value in exports.items():
    print(f"export {key}={shlex.quote(value)}")
PY
)"
}
