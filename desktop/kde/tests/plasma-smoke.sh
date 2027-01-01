#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
export HOME=$(mktemp -d)
export XDG_DATA_HOME=$HOME/data XDG_CONFIG_HOME=$HOME/config XDG_RUNTIME_DIR=$HOME/run XDG_CACHE_HOME=$HOME/cache QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
mkdir -m700 "$XDG_RUNTIME_DIR"
unset WAYLAND_DISPLAY DISPLAY
bash build.sh
kpackagetool6 -t Plasma/Applet -i "$PWD/dist/org.atlas.capture.plasmoid"
# Probe only the copy in this temporary profile. No production logging.
qml=$XDG_DATA_HOME/plasma/plasmoids/org.atlas.capture/contents/ui/main.qml
/usr/bin/python3 - "$qml" <<'PYTEST'
from pathlib import Path
import sys
path = Path(sys.argv[1])
source = path.read_text().replace("root.view = result", """root.view = result
            console.warn("ATLAS_REPLY", result.items.length, result.count, result.completed)
            if (result.completed === 1 && result.count === 1) root.expense = true""")
source = source.replace("Controls.CheckBox {", """Controls.CheckBox {
                            Component.onCompleted: {
                                console.warn("ATLAS_CHECKBOX")
                                if (!checked && modelData.revision === 0) Qt.callLater(() => click())
                            }""")
source = source.replace('text: "Save " + form.kind', '''text: "Save " + form.kind
                            Component.onCompleted: Qt.callLater(() => {
                                amount.text = "1500.05"
                                category.selected = ""
                                customCategory.text = "Books"
                                click()
                            })''')
path.write_text(source)
PYTEST
PYTHONPATH=helper /usr/bin/python3 - <<'PY'
from atlas import Store, PATH, ROOT
ROOT.mkdir(exist_ok=True, parents=True)
store = Store(PATH)
with store.db:
    store.save("accounts", [{"id":"cash","name":"Cash"}])
store.merge(store.day(), [dict(schedule=dict(item_id="abc", name="Walk", section="morning", due=None),
                             state="unrecorded", revision=0)], {})
store.purchase("1.29", "Lunch", "Food", "cash")
PY
export QT_FORCE_STDERR_LOGGING=1 QT_LOGGING_TO_CONSOLE=1 QT_QPA_PLATFORMTHEME=generic
export QT_LOGGING_RULES='qml.debug=true;qt.qml.*.warning=true'
dbus-run-session -- bash -ec '
/usr/bin/python3 helper/atlas.py &
pid=$!
trap "kill $pid" EXIT
sleep 1
timeout 6 plasmawindowed org.atlas.capture > "$HOME/log" 2>&1 || test "$?" -eq 124
' 2>"$HOME/bus-log"
cat "$HOME/log"
grep -q "ATLAS_REPLY 1 2 1" "$HOME/log"
grep -q "ATLAS_CHECKBOX" "$HOME/log"
if grep -E 'ReferenceError|TypeError|SyntaxError|Cannot assign|is not a type' "$HOME/log"; then exit 1; fi
