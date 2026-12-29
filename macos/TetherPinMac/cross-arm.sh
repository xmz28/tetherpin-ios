#!/usr/bin/env bash
# Prepare an arm64 CPython runtime and wheels matching an Intel uv environment.
set -euo pipefail
: "${TP_ARM_ROOT:?Set TP_ARM_ROOT to an empty temporary directory}"
: "${PYTHON:?Set PYTHON to the uv virtual environment python}"
[[ $(uname -m) == x86_64 ]]
mkdir -p "$TP_ARM_ROOT"
version=$("$PYTHON" -c 'import platform; print(platform.python_version())')
uv python install --no-bin -i "$TP_ARM_ROOT" "cpython-$version-macos-aarch64-none"
uv pip freeze --python "$PYTHON" > "$TP_ARM_ROOT/constraints.txt"
uv pip install --python "$PYTHON" --python-platform aarch64-apple-darwin \
    --target "$TP_ARM_ROOT/site-packages" -r "$TP_ARM_ROOT/constraints.txt"
