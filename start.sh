#!/usr/bin/env sh
set -eu

PROJECT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$PROJECT_DIR"

echo ""
echo " Personal RAG - Personal Document Assistant"
echo " =========================================="
echo ""

PYTHON_CMD=${PYTHON_CMD:-python3}
"$PYTHON_CMD" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' || {
  echo "Python 3.10 or newer is required."
  exit 1
}

if [ ! -x ".venv/bin/python" ]; then
  echo "[1/3] Creating local Python environment..."
  "$PYTHON_CMD" -m venv .venv
else
  echo "[1/3] Local Python environment is ready."
fi

echo "[2/3] Checking project dependencies..."
.venv/bin/python -m pip install --disable-pip-version-check -e .

echo "[3/3] Starting Personal RAG..."
echo "The browser will open automatically. Press Ctrl+C to stop."
.venv/bin/python launcher.py
