#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
PID_FILE="$HOME/.imagespider/imagespider-start.pid"
if [[ ! -s "$PID_FILE" ]]; then echo "No ImageSpider boot supervisor PID file found."; exit 0; fi
PID="$(cat "$PID_FILE" 2>/dev/null || true)"
if [[ "$PID" =~ ^[0-9]+$ ]] && kill -0 "$PID" 2>/dev/null; then
  kill -TERM "$PID"
  for _ in {1..15}; do kill -0 "$PID" 2>/dev/null || break; sleep 1; done
  if kill -0 "$PID" 2>/dev/null; then echo "Supervisor did not exit; leaving it running." >&2; exit 1; fi
fi
rm -f "$PID_FILE"
echo "ImageSpider stop signal sent."
