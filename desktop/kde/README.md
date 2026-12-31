# Atlas for Plasma 6

This preview includes a desktop and panel widget, a user service and a local
SQLite queue. It needs a reachable Atlas 2.0 API for first sign-in. Configure
routines and a payment account in the web app before first sync.

## Install on Fedora

Use Plasma 6 with the workspace D-Bus QML module, kpackagetool6, systemd user
services, Python 3, python3-dbus, python3-gobject, python3-requests,
python3-keyring and python3-secretstorage. An unlocked Secret Service provider
such as KDE Wallet is required. Atlas does not fall back to plaintext tokens.

Run these commands as your desktop user from the extracted atlas-kde directory.
Replace the example host with your own API origin. Never enter a password on
the command line.

```sh
bash install.sh
/usr/bin/python3 ~/.local/lib/atlas-capture/atlas.py login https://your-atlas-api.example
systemctl --user restart atlas-capture.service
```

The installer copies the helper, installs the plasmoid and enables the
companion for graphical logins. The separate .plasmoid file alone contains
only the UI. Use **Add Widgets** in Plasma edit mode and search for Atlas.
Place it on the desktop or in a panel. Select Sync after the first login.
Only use HTTP with a loopback development server.

## Everyday use

Check a routine to complete it. Uncheck to return it to unrecorded.
Select **+ Expense**, enter a positive decimal naira amount, edit the category
or account as needed and save. A blank description uses the category. Hide
conceals details on that widget until shown again or reloaded. It is a display
preference for this session, not an access control.

The companion caches today's and tomorrow's schedules and today's spending.
A dash means no complete spending snapshot for the day. Local saves are
pending until acknowledged. The service syncs after edits, on opening the
panel, on manual request and every 15 minutes while running. Connection
failures retry with increasing delays. A conflict shows both states.
**Keep server** discards the conflicting device edits for that occurrence.
**Use device** retries the latest local state against the displayed revision.
A rejected purchase stays in the queue for retry after correcting the server
issue. There is no local purchase editor in this preview.

The queue is bound to one server and owner. For expired credentials repeat
the login command for that same account. Do not delete the cache to fix login.
The local database, including pending purchases, lives under
`$XDG_DATA_HOME/atlas-capture` or `~/.local/share/atlas-capture`. Local data
is protected by user permissions, not independently encrypted. Protect the
desktop account and disk. Other programs on the same session bus can interact
with the helper. Unsynced changes cannot be recovered from the server.

## Remove or sign out

Sync first and verify that no changes remain pending. Remove all Atlas
widgets from the desktop and panel before stopping the companion.

```sh
systemctl --user disable --now atlas-capture.service
/usr/bin/python3 ~/.local/lib/atlas-capture/atlas.py logout
kpackagetool6 -t Plasma/Applet -r org.atlas.capture
```

Logout refuses to discard pending writes. If blocked, restart the service,
resolve the queue and try again. If the API cannot revoke a session, the
helper reports this and still removes the local Secret Service credential.
Check the Atlas Plasma entry in the wallet if the wallet was locked.
Remove the helper folder and the atlas-capture.service file in your systemd
user directory, then run `systemctl --user daemon-reload`. Local history is
retained separately. Delete it only after confirming the server copy.

## From source

Run `bash build.sh` in desktop/kde for the distribution archive and plasmoid.
Run `PYTHONPATH=helper /usr/bin/python3 -m unittest discover -s tests` for
SQLite tests. With backend dependencies activated, run `bash tests/roundtrip.sh`
for a local API test using port 8017, temporary SQLite and a mock wallet.
Run `bash tests/plasma-smoke.sh` with plasmawindowed installed for the
offscreen check in a separate temporary home and D-Bus session.
Live wallet unlock, Wayland panel placement and real-device timing still need
manual verification before rollout.
