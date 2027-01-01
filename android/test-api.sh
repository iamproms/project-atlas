#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
export ATLAS_ANDROID_TEST_KEY=$(openssl rand -hex 32)
cd ../backend
export DATABASE_URL="sqlite+aiosqlite:///$work/api.db" OWNER_EMAIL=atlas-android@example.com
export SECRET_KEY=$(openssl rand -hex 32) OWNER_SETUP_KEY="$ATLAS_ANDROID_TEST_KEY" ATLAS_TIMEZONE=Africa/Lagos
python -m alembic upgrade head >"$work/log" 2>&1
uvicorn app.main:app --host 127.0.0.1 --port 8027 >>"$work/log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
sleep 3
kill -0 "$pid"
cd ../android
unset SECRET_KEY OWNER_SETUP_KEY
if [[ -x .tools/gradle-8.11.1/bin/gradle ]]; then
    source .tools/env
    gradle --offline :app:assembleDebug :app:testDebugUnitTest
else
    ./gradlew :app:assembleDebug :app:testDebugUnitTest
fi
grep -q 'tests="1" skipped="0" failures="0" errors="0"' app/build/test-results/testDebugUnitTest/TEST-org.atlas.capture.ApiIntegrationTest.xml
