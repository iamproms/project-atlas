#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/../../.."
work=$(mktemp -d)
export DATABASE_URL="sqlite+aiosqlite:///$work/api.db" OWNER_EMAIL=plasma@example.com
export SECRET_KEY=$(openssl rand -hex 32) OWNER_SETUP_KEY=$(openssl rand -hex 32)
cd backend
python -m alembic upgrade head >"$work/log" 2>&1
uvicorn app.main:app --host 127.0.0.1 --port 8017 >>"$work/log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
sleep 3
kill -0 "$pid"
cd ../desktop/kde
PYTHONPATH=helper /usr/bin/python3 tests/roundtrip.py
