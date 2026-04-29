#!/usr/bin/env bash
# Start Django, Celery worker, Celery beat, and Vite in the background (logs under .logs/).
# Postgres + Redis must already be running (e.g. brew services).
# Stop with: ./scripts/stop-dev-stack.sh

set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
mkdir -p .logs

if [[ ! -x "$ROOT/venv/bin/python" ]]; then
  echo "Missing venv — run: python3 -m venv venv && ./venv/bin/pip install -r requirements.txt"
  exit 1
fi

export BANK_SIMULATION_SUCCESS="${BANK_SIMULATION_SUCCESS:-true}"

"$ROOT/venv/bin/python" manage.py runserver 0.0.0.0:8000 >>"$ROOT/.logs/django.log" 2>&1 &
echo $! >"$ROOT/.logs/django.pid"
echo "Django PID $(cat "$ROOT/.logs/django.pid") → http://127.0.0.1:8000/ (log: .logs/django.log)"

"$ROOT/venv/bin/celery" -A config worker -l info >>"$ROOT/.logs/celery-worker.log" 2>&1 &
echo $! >"$ROOT/.logs/celery-worker.pid"
echo "Celery worker PID $(cat "$ROOT/.logs/celery-worker.pid") (log: .logs/celery-worker.log)"

"$ROOT/venv/bin/celery" -A config beat -l info >>"$ROOT/.logs/celery-beat.log" 2>&1 &
echo $! >"$ROOT/.logs/celery-beat.pid"
echo "Celery beat PID $(cat "$ROOT/.logs/celery-beat.pid") (log: .logs/celery-beat.log)"

(cd "$ROOT/frontend" && npm run dev -- --host 127.0.0.1 --port 5173 >>"$ROOT/.logs/vite.log" 2>&1) &
echo $! >"$ROOT/.logs/vite.pid"
echo "Vite PID $(cat "$ROOT/.logs/vite.pid") → http://127.0.0.1:5173/ (log: .logs/vite.log)"

echo ""
echo "Started. Tail logs: tail -f .logs/*.log"
echo "Stop: ./scripts/stop-dev-stack.sh"
