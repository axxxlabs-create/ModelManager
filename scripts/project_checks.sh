#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
checks_python="${PYTHON:-.venv/bin/python}"
[[ -x "$checks_python" ]] || checks_python=python3
"$checks_python" -m compileall -q app modelmanager scripts tests tests_v1
if "$checks_python" -c 'import pytest' >/dev/null 2>&1; then
  "$checks_python" -m pytest -q tests tests_v1
else
  printf 'SKIP tests: install requirements-dev.txt first.\n'
fi
if command -v node >/dev/null 2>&1; then
  for script in modelmanager/static/*.js app/static/*.js; do node --check "$script"; done
else
  printf 'SKIP JavaScript syntax: Node is unavailable.\n'
fi
for script in ./*.sh scripts/*.sh; do bash -n "$script"; done
printf 'Available project checks completed. Browser smoke is a separate explicit command.\n'
