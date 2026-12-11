#!/usr/bin/env bash
set -eu
python bot.py worker &
worker=$!
gunicorn --bind "0.0.0.0:${PORT:-3000}" --workers 1 --threads 4 bot:app &
web=$!
stop() {
    kill "$worker" "$web" 2>/dev/null || true
    wait "$worker" "$web" 2>/dev/null || true
}
trap stop EXIT
trap 'exit 0' TERM INT
wait -n "$worker" "$web"
