#!/bin/sh
# Settings .env mein hain. ./run.sh chalao: purana server band hoga, naya shuru hoga.
# Page: http://localhost:2027   Admin: http://localhost:2027/admin
cd "$(dirname "$0")" || exit 1
PORT="${PORT:-2027}"
pkill -f "uvicorn app:app --env-file .env .*--port $PORT\$" && sleep 1
if [ -t 1 ] && command -v xdg-open >/dev/null; then (sleep 3; xdg-open "http://localhost:$PORT") >/dev/null 2>&1 & fi
exec .venv/bin/python -m uvicorn app:app --env-file .env --host "${HOST:-127.0.0.1}" --port "$PORT"
