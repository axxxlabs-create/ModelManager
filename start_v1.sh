#!/usr/bin/env bash
# Starts only this project's web process and the new queue worker.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
  printf 'Missing .venv. Run the installer first.\n' >&2
  exit 1
fi

export PYTHONUNBUFFERED=1
service_pids=()
runtime_dir=''
cleanup() {
  trap - INT TERM EXIT
  if (( ${#service_pids[@]} )); then
    kill -TERM "${service_pids[@]}" 2>/dev/null || true
    for service_pid in "${service_pids[@]}"; do
      wait "$service_pid" 2>/dev/null || true
    done
  fi
  if [[ -n "$runtime_dir" ]]; then
    rm -rf -- "$runtime_dir"
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Python honors Termux's temporary-directory configuration; mode is private.
runtime_dir="$(.venv/bin/python -c 'import tempfile; print(tempfile.mkdtemp(prefix="modelmanager-start-"))')"
ready_file="$runtime_dir/web-ready.json"
# The CLI reads .env; environment and explicit --host/--port take precedence.
.venv/bin/python -m modelmanager serve "$@" --ready-file "$ready_file" &
web_pid=$!
service_pids+=("$web_pid")

# A health request alone could reach an unrelated service on an occupied port.
# Only our child can create this fresh marker after binding and app initialization.
deadline=$((SECONDS + 60))
while [[ ! -f "$ready_file" ]]; do
  if ! kill -0 "$web_pid" 2>/dev/null; then
    set +e
    wait "$web_pid"
    service_status=$?
    set -e
    printf 'Web server did not start; worker was not started.\n' >&2
    (( service_status != 0 )) || service_status=1
    exit "$service_status"
  fi
  if (( SECONDS >= deadline )); then
    printf 'Web startup timed out after 60 seconds; worker was not started.\n' >&2
    exit 1
  fi
  sleep 0.1
done
if ! kill -0 "$web_pid" 2>/dev/null; then
  printf 'Web server stopped during startup; worker was not started.\n' >&2
  exit 1
fi
.venv/bin/python -m modelmanager worker &
worker_pid=$!
service_pids+=("$worker_pid")
set +e
wait -n "${service_pids[@]}"
service_status=$?
# File uploads go straight to the web server. Keep them working if Android
# terminates the separate background worker. Never restart it in a crash loop.
if kill -0 "$web_pid" 2>/dev/null && ! kill -0 "$worker_pid" 2>/dev/null; then
  service_pids=("$web_pid")
  printf 'Queue worker stopped (exit %s). Web uploads are still available.\n' "$service_status" >&2
  printf 'After uploads finish, press Ctrl+C and run this launcher again to resume queued jobs.\n' >&2
  wait "$web_pid"
  service_status=$?
fi
printf 'Model Manager web server stopped (exit %s).\n' "$service_status" >&2
set -e
exit "$service_status"
