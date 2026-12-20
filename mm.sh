#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
export PATH="$PWD/.venv/bin:$PATH"
py="$PWD/.venv/bin/python"
if [[ ! -x "$py" ]]; then echo 'Run bash full_setup.sh first.' >&2; exit 1; fi
action="${1:-menu}"
if (( $# )); then shift; fi
case "$action" in
  start)
    if (( $# > 0 )) && [[ "$1" != --auto-port ]]; then echo 'Use bash mm.sh start [--auto-port]. Change port in the menu.' >&2; exit 2; fi
    (( $# <= 1 )) || exit 2
    export MM_HOST=127.0.0.1 MM_TRUST_PROXY=0 MM_COOKIE_SECURE=0
    exec bash start_v1.sh --host 127.0.0.1 "$@" ;;
  integrations) exec "$py" mm_setup.py providers "$@" ;;
  share) exec "$py" mm_share.py "$@" ;;
  menu|check|providers|compare|legacy-worker|configure|snapshot) exec "$py" mm_setup.py "$action" "$@" ;;
  boot) exec "$py" mm_boot.py "$@" ;;
  faces)
    if [[ "${1:-}" == doctor ]]; then
      exec "$py" mm_setup.py face-doctor
    fi
    if [[ "${1:-}" == test ]]; then
      exec "$py" scripts/face_selftest.py
    fi
    if [[ "${1:-}" == setup ]]; then
      shift
      exec "$py" mm_setup.py face-setup "$@"
    fi
    exec "$py" mm_faces.py "$@" ;;
  init|create-admin|reset-password|backup|seed-demo|import-legacy|schema|tiktok|worker|robots|--version) exec "$py" -m modelmanager "$action" "$@" ;;
  *) echo "Use menu, start [--auto-port], check, providers, integrations, share, compare, faces, legacy-worker, boot, snapshot, robots [status|ignore|respect], init, create-admin, reset-password, backup, seed-demo, import-legacy, tiktok, schema or worker." >&2
     echo "For import options use bash mm.sh integrations." >&2
     exit 2 ;;
esac
