#!/usr/bin/env bash
# Local Ubuntu/POSIX installation. Does not publish, open ports, or install services.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."

if [[ -n "${TERMUX_VERSION:-}" || "${PREFIX:-}" == /data/data/com.termux/* ]]; then
  exec bash ./install_termux_v1.sh "$@"
fi

skip_init=0
case "${1:-}" in
  "") ;;
  --skip-init) skip_init=1 ;;
  *) printf 'Usage: bash scripts/install_v1.sh [--skip-init]\n' >&2; exit 2 ;;
esac

install_python="${PYTHON:-python3}"
"$install_python" -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10 or newer is required"'
if [[ ! -x .venv/bin/python ]]; then
  "$install_python" -m venv .venv
fi
if [[ ! -x .venv2/bin/python ]]; then
  "$install_python" -m venv .venv2
fi
.venv/bin/python -m pip install -r requirements.txt
.venv2/bin/python -m pip install -r requirements-processing.txt
.venv/bin/python -c 'import flask, sqlalchemy, PIL, waitress; print("Web and queue dependencies are ready.")'
.venv2/bin/python -c 'import PIL; print("Legacy image-processing environment is ready.")'

if [[ "$skip_init" == 0 ]]; then
  .venv/bin/python -m modelmanager init
fi
if [[ "$skip_init" == 1 ]]; then exit 0; fi
printf '\nInstalled. Start with: bash start_v1.sh\n'
printf 'Open the address printed by the running web server.\n'
printf 'The existing ImageSpider data directory is preserved.\n'
