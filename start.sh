#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if [ ! -x .venv/bin/python ]; then
  "$PY" -m venv .venv || { echo "Could not create Python venv. Install python3-venv."; exit 1; }
fi
if [ ! -f .venv/.ready ]; then
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt || {
    echo "Could not install Python packages."
    exit 1
  }
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements-optional.txt >/dev/null 2>&1 || true
  touch .venv/.ready
fi
exec .venv/bin/python server_pc.py "$@"
