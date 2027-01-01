#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source .tools/env
umask 077
keys="$HOME/.local/share/atlas-android-signing"
tools="$ANDROID_HOME/build-tools/35.0.0"
input=app/build/outputs/apk/release/app-release-unsigned.apk
output=app/build/outputs/apk/release/atlas.apk
test -s "$input" || { echo "Build :app:assembleRelease first."; exit 1; }
if [[ ! -d "$keys" ]]; then
    mkdir -m 700 "$keys"
    openssl rand -hex 32 > "$keys/password"
    keytool -genkeypair -alias atlas -keyalg RSA -keysize 3072 -validity 12000 \
      -keystore "$keys/atlas.p12" -storetype PKCS12 -storepass:file "$keys/password" -dname "CN=Atlas"
fi
"$tools/apksigner" sign --ks "$keys/atlas.p12" --ks-pass "file:$keys/password" --out "$output" "$input"
"$tools/apksigner" verify --verbose "$output"
"$tools/aapt" dump badging "$output" | grep '^package:'
