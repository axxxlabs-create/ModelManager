#!/usr/bin/env bash
# Run inside native Termux, with the project under Termux home, not shared storage.
set -euo pipefail
umask 077
cd "$(dirname "$0")"

skip_init=0
case "${1:-}" in
  "") ;;
  --skip-init) skip_init=1 ;;
  *) printf 'Usage: bash install_termux_v1.sh [--skip-init]\n' >&2; exit 2 ;;
esac
if ! command -v pkg >/dev/null 2>&1; then
  printf 'Run this installer inside Termux. On Ubuntu use bash scripts/install_v1.sh.\n' >&2
  exit 1
fi
case "$PWD" in
  /storage/*|/sdcard/*)
    printf 'Extract the project under Termux home; Android shared storage cannot host a virtual environment.\n' >&2
    exit 1
    ;;
esac
pkg update -y
pkg install -y python python-pip python-ensurepip-wheels python-pillow python-greenlet clang make pkg-config ffmpeg
if [[ ! -x .venv/bin/python ]]; then
  python -m venv --system-site-packages .venv
fi
if [[ ! -x .venv2/bin/python ]]; then
  python -m venv --system-site-packages .venv2
fi
# Termux supplies Pillow as a native package. Never upgrade its patched pip here.
DISABLE_SQLALCHEMY_CEXT=1 .venv/bin/python -m pip install -r requirements-termux.txt
.venv/bin/python -c 'import flask, sqlalchemy, PIL, waitress; print("Termux web and queue dependencies are ready.")'
.venv2/bin/python -c 'import PIL; print("Termux image-processing environment is ready.")'
if [[ "$skip_init" == 0 ]]; then
  .venv/bin/python -m modelmanager init
fi
if [[ "$skip_init" == 1 ]]; then exit 0; fi
printf '\nInstalled. Start with: bash start_v1.sh\n'
printf 'Open the address printed by the running web server.\n'
printf 'Optional shared-media access: termux-setup-storage\n'
