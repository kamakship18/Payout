#!/usr/bin/env bash
# Kill processes started by start-dev-stack.sh (reads .logs/*.pid).

set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
for f in django celery-worker celery-beat vite; do
  pidfile="$ROOT/.logs/${f}.pid"
  if [[ -f "$pidfile" ]]; then
    pid="$(cat "$pidfile")"
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" && echo "Stopped $f (PID $pid)"
    else
      echo "Stale PID file $pidfile (process already gone)"
    fi
    rm -f "$pidfile"
  fi
done
