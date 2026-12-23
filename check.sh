#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "== ruff =="
ruff check .

echo "== pytest =="
# Excluded: tests that need internet, a GPU, or a long time:
#   pytest -m internet | pytest -m gpu | pytest -m slow
pytest -q -m "not internet and not gpu and not slow"
