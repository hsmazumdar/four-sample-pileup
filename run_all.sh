#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
echo "Installing Python requirements and running the reproduction pipeline..."
if command -v python3 >/dev/null 2>&1; then
  PY=python3
else
  PY=python
fi
"$PY" -m pip install -r requirements.txt
"$PY" run_all.py