#!/usr/bin/env bash
set -eu
work=$(mktemp -d)
echo "Disposable test database and logs at $work"
export DATABASE_URL="sqlite+aiosqlite:///$work/test.db" SECRET_KEY=$(openssl rand -hex 32) OWNER_SETUP_KEY=$(openssl rand -hex 32) OWNER_EMAIL=atlas@example.com WEB_ORIGINS=http://127.0.0.1:5176
export VITE_API_URL=http://127.0.0.1:8013
cd "$(dirname "$0")/../.."
cd backend
python -m alembic upgrade head >"$work/log" 2>&1
uvicorn app.main:app --port 8013 --loop uvloop >>"$work/log" 2>&1 &
api=$!
cd ../frontend
node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5176 --strictPort >>"$work/log" 2>&1 &
web=$!
trap 'kill "$api" "$web" 2>/dev/null || true' EXIT
sleep 3
kill -0 "$api" "$web" || { tail -18 "$work/log"; exit 1; }
node tests/browser.cjs || { tail -18 "$work/log"; exit 1; }
