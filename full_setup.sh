#!/usr/bin/env bash
set -euo pipefail
umask 077
root="$(cd "$(dirname "$0")" && pwd -P)"
case "$root" in /storage/*|/sdcard/*) echo "Extract the ZIP into Termux private HOME." >&2; exit 1;; esac
args=()
start=1
while (( $# )); do
  case "$1" in
    --from) [[ $# -ge 2 ]] || { echo 'Use --from followed by your old project directory.' >&2; exit 2; }
            if [[ ! -d "$2" ]]; then
              printf 'Previous project folder does not exist: %s\n' "$2" >&2
              printf 'Run bash "%s/full_setup.sh" --no-start without --from to choose your existing configuration.\n' "$root" >&2
              exit 2
            fi
            args+=(--from "$(cd "$2" && pwd -P)"); shift 2 ;;
    --defaults) args+=(--defaults); shift ;;
    --no-start) start=0; shift ;;
    --help|-h) echo 'Usage: bash full_setup.sh [--from OLD_PROJECT | --defaults] [--no-start]'; exit 0 ;;
    *) echo "Unrecognized argument. Use --help." >&2; exit 2 ;;
  esac
done
cd "$root"
for item in .venv .venv2 .env; do
  if [[ -L "$item" ]]; then echo "Refusing linked $item in this installation. Use a fresh folder." >&2; exit 1; fi
done
echo "Model Manager 1.15.0 · Checking source files"
sha256sum -c --quiet SHA256SUMS.txt
if command -v pkg >/dev/null 2>&1; then
  bash install_termux_v1.sh --skip-init
else
  bash scripts/install_v1.sh --skip-init
fi
export PATH="$PWD/.venv/bin:$PATH"
.venv/bin/python mm_setup.py prepare "${args[@]}"
if [[ "$start" == 1 ]]; then
  exec bash mm.sh menu
fi
echo 'Setup finished. Run bash mm.sh menu or bash mm.sh start.'
