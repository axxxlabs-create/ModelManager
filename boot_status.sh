#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
PID_FILE="$HOME/.imagespider/imagespider-start.pid"
if [[ -s "$PID_FILE" ]]; then
  PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ "$PID" =~ ^[0-9]+$ ]] && kill -0 "$PID" 2>/dev/null; then echo "Supervisor: running (PID $PID)"; else echo "Supervisor: stale PID file"; fi
else echo "Supervisor: not running"; fi
pgrep -af 'app\.main|app\.upscale_worker' || true
echo "Log: $HOME/.imagespider/logs/boot.log"
