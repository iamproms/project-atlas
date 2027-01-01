#!/usr/bin/env bash
# Install only the debug build and forward the local Atlas test server.
set -eu
cd "$(dirname "$0")"
adb="${ANDROID_HOME:-$PWD/.tools/sdk}/platform-tools/adb"
if [[ ! -x "$adb" ]]; then adb=$(command -v adb); fi
apk=app/build/outputs/apk/debug/app-debug.apk
test -f "$apk" || { echo 'Build the debug APK first.' >&2; exit 1; }
curl --fail --silent --show-error --max-time 4 http://127.0.0.1:8097/health >/dev/null || {
    echo 'Start the local Atlas preview on port 8097 first.' >&2
    exit 1
}
"$adb" get-state >/dev/null
"$adb" install -r "$apk"
"$adb" reverse tcp:8097 tcp:8097
"$adb" shell am start -n org.atlas.capture.debug/org.atlas.capture.MainActivity
