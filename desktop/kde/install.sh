#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ "$(id -u)" = 0 ]; then
    echo "Run as your regular Plasma user." >&2
    exit 1
fi
/usr/bin/python3 -c 'import dbus, requests, secretstorage, gi; from keyring.backends.SecretService import Keyring'
command -v kpackagetool6 >/dev/null
command -v systemctl >/dev/null
dir="$HOME/.local/lib/atlas-capture"
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
install -d -m 700 "$dir"
install -d "$units"
install -m 600 helper/*.py "$dir/"
install -m 644 atlas-capture.service "$units/"
if [ -d "${XDG_DATA_HOME:-$HOME/.local/share}/plasma/plasmoids/org.atlas.capture" ]; then
    kpackagetool6 -t Plasma/Applet -u "$PWD/plasmoid"
else
    kpackagetool6 -t Plasma/Applet -i "$PWD/plasmoid"
fi
systemctl --user daemon-reload
systemctl --user enable atlas-capture.service
systemctl --user restart atlas-capture.service
echo "Next, follow README.md to sign in and add Atlas to your panel or desktop."
